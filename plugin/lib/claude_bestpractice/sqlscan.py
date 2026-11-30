"""What a migration does to data, read by the grammar of the text it is written in (card 0042).

A regular expression over the text took `DROP` in a comment for a statement, missed
`ALTER TABLE public.users DROP email` and `DROP MATERIALIZED VIEW`, read a `WHERE` inside
`/* … */` as the statement's own, and split one Python literal written in two pieces. Here SQL
is read as Postgres lexes it: strings with `''` inside them, `E'…'` strings with backslash
escapes, `$tag$` bodies, `--` and nested `/* */` comments, quoted identifiers, statements
ended by a `;` token. The SQL inside code is read out of the code's own string literals:
Python's by Python's own parser, which joins what Python joins; another language's by a lexer of
its quotes and comments.

Three kinds of finding, each about one statement:

* `SCHEMA`: it loses a table, a view, a schema, a column, or what a column holds (DROP,
  TRUNCATE, a column's type changed, a rename), or calls the migration framework to;
* `ROWS`: a DELETE or an UPDATE with no WHERE of its own;
* `DATA`: it writes rows at all, which a merge only notes.

The write gate refuses `SCHEMA`; the merge gate holds `SCHEMA` and `ROWS` for the founder's
`+migration` and notes `DATA` (decision 0120). What a change adds is what the file finds after
it less what it found before (`added`): a fragment of a file cannot be lexed, since nothing
says whether its first line is inside a string.
"""

from __future__ import annotations

import ast
import itertools
import re
import textwrap
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath

SCHEMA = "loses schema"
ROWS = "writes rows with no WHERE"
DATA = "writes rows"


@dataclass(frozen=True)
class Finding:
    """One statement of a migration and what it does: `kind` is `SCHEMA`, `ROWS` or `DATA`,
    `what` names the operation, `statement` is the statement as its tokens spell it."""

    kind: str
    what: str
    statement: str


# Texts no migration tool runs: a README beside the migrations is prose about them.
PROSE_SUFFIXES = frozenset({".md", ".mdx", ".rst", ".txt", ".adoc"})


def findings(text: str, path: str) -> list[Finding]:
    """Every finding of the forward half of `text`, the migration at `path`."""
    name = PurePosixPath(path.replace("\\", "/")).name.lower()
    suffix = PurePosixPath(name).suffix
    if suffix in PROSE_SUFFIXES or name == "down.sql" or name.endswith(".down.sql"):
        return []
    if suffix == ".sql":
        return sql_findings(forward_sql(text))
    if suffix in (".py", ".pyi"):
        return _python_findings(text)
    return [found for literal in code_literals(text, suffix) for found in sql_findings(literal)]


def added(before: str, after: str, path: str) -> list[Finding]:
    """The findings `path` has as `after` and did not have as `before`, as many times as it
    has them more."""
    return list((Counter(findings(after, path)) - Counter(findings(before, path))).elements())


# ---------------------------------------------------------------------------------------------
# The forward half of an SQL file.

# The markers dbmate, goose and sql-migrate read, each on a line of its own: what follows a down
# marker is the rollback, up to the next up marker.
_SQL_MARKER = re.compile(r"(?i)^\s*--\s*(?:migrate:(up|down)|\+goose\s+(up|down)|\+migrate\s+(up|down))\b")


def forward_sql(text: str) -> str:
    """`text` without the rollback sections its tool's markers set apart."""
    kept, down = [], False
    for line in text.splitlines():
        marker = _SQL_MARKER.match(line)
        if marker:
            down = next(word for word in marker.groups() if word).lower() == "down"
        elif not down:
            kept.append(line)
    return "\n".join(kept)


# ---------------------------------------------------------------------------------------------
# SQL as Postgres lexes it.

Token = tuple  # (kind, text): "word", "name" (quoted identifier), "string", "body" ($…$), "punct"

_WORD = re.compile(r"\w[\w$]*")
_DOLLAR = re.compile(r"\$(?:[^\W\d]\w*)?\$")
_COMMENT_MARK = re.compile(r"/\*|\*/")
_QUOTED = {"'": "string", '"': "name", "`": "name"}


def sql_tokens(text: str) -> list[Token]:
    """The tokens of `text`, comments left out. What is never closed runs to the end."""
    found: list[Token] = []
    at = 0
    while at < len(text):
        at = _token_at(text, at, found)
    return found


def _token_at(text: str, at: int, found: list[Token]) -> int:
    """Read the token at `at` into `found`; where the next one may begin."""
    char = text[at]
    if char.isspace():
        return at + 1
    if text.startswith("--", at):
        newline = text.find("\n", at)
        return len(text) if newline < 0 else newline
    if text.startswith("/*", at):
        return _comment_end(text, at)
    if char in _QUOTED:
        end = _closing(text, at + 1, char, backslash=False)
        found.append((_QUOTED[char], text[at + 1:end - 1].replace(char * 2, char)))
        return end
    if char == "$" and _DOLLAR.match(text, at):
        return _dollar_body(text, _DOLLAR.match(text, at), found)
    return _word_at(text, at, found)


def _word_at(text: str, at: int, found: list[Token]) -> int:
    """Read the word, `E'…'` string or punctuation at `at` into `found`; where the next begins."""
    word = _WORD.match(text, at)
    if word is None:
        found.append(("punct", text[at]))
        return at + 1
    if word.group().upper() == "E" and text.startswith("'", word.end()):
        end = _closing(text, word.end() + 1, "'", backslash=True)
        found.append(("string", text[word.end() + 1:end - 1]))
        return end
    found.append(("word", word.group()))
    return word.end()


def _comment_end(text: str, at: int) -> int:
    """Where the `/* … */` comment at `at` ends; Postgres nests them."""
    depth = 0
    for mark in _COMMENT_MARK.finditer(text, at):
        depth += 1 if mark.group() == "/*" else -1
        if depth == 0:
            return mark.end()
    return len(text)


def _closing(text: str, at: int, quote: str, backslash: bool) -> int:
    """Just past the quote that closes a quoted token whose text begins at `at`: a doubled
    quote is one of its characters, and so is an escaped one where `backslash`."""
    while at < len(text):
        char = text[at]
        if backslash and char == "\\":
            at += 2
        elif char == quote and text.startswith(quote, at + 1):
            at += 2
        elif char == quote:
            return at + 1
        else:
            at += 1
    return len(text) + 1


def _dollar_body(text: str, opened: re.Match, found: list[Token]) -> int:
    """Read the `$tag$ … $tag$` body `opened` begins."""
    close = text.find(opened.group(), opened.end())
    end = len(text) if close < 0 else close
    found.append(("body", text[opened.end():end]))
    return end + len(opened.group()) if close >= 0 else end


def statements(tokens: list[Token]) -> list[list[Token]]:
    """`tokens` split at each `;`, empty statements left out."""
    out: list[list[Token]] = [[]]
    for token in tokens:
        if token == ("punct", ";"):
            out.append([])
        else:
            out[-1].append(token)
    return [statement for statement in out if statement]


# ---------------------------------------------------------------------------------------------
# What a statement does.


def sql_findings(text: str) -> list[Finding]:
    """The findings of the SQL `text`, and of the SQL it runs: the body of a `DO` block and
    the strings an `EXECUTE` is given."""
    # A stack of the statements still to read, not recursion: `DO $a$ DO $b$ … $b$ $a$` nests
    # with no quoting to pay for it, and 1,500 deep raised RecursionError in the gate (#437).
    out: list[Finding] = []
    stack = [iter(statements(sql_tokens(text)))]
    while stack:
        statement = next(stack[-1], None)
        if statement is None:
            stack.pop()
            continue
        spelled = " ".join(text for _, text in statement)
        out += [Finding(kind, what, spelled) for kind, what in _what_it_does(statement)]
        inner = _run_inside(statement)
        if inner:
            stack.append(itertools.chain.from_iterable(
                statements(sql_tokens(each)) for each in inner))
    return out


def _run_inside(statement: list[Token]) -> list[str]:
    """The SQL `statement` runs itself: an anonymous block's body, which runs now (a function's
    runs when it is called, which the migration does not do); what an `EXECUTE` is given."""
    words = [_keyword(token) for token in statement]
    inner = [text for kind, text in statement if kind == "body"] if words[0] == "DO" else []
    for at, word in enumerate(words):
        if word == "EXECUTE":
            inner.append(" ".join(text for kind, text in statement[at + 1:] if kind == "string"))
    return inner


def _keyword(token: Token) -> str:
    return token[1].upper() if token[0] == "word" else ""


def _what_it_does(statement: list[Token]) -> list[tuple[str, str]]:
    """Each (kind, what) `statement` does."""
    words = [_keyword(token) for token in statement]
    found: list[tuple[str, str]] = []
    for at, word in enumerate(words):
        if word == "DROP":
            found += _dropped(words, at)
        elif word == "TRUNCATE" and _names_a_table(statement, at + 1):
            found.append((SCHEMA, "TRUNCATE"))
        elif word == "ALTER" and words[at + 1:at + 2] == ["TABLE"]:
            found += [(SCHEMA, what) for what in _altered(statement, at + 2)]
        elif _writes_rows(statement, words, at):
            found += _row_write(statement, words, at)
    return list(dict.fromkeys(found))


# What a DROP loses whole, and the two words of one.
_DROPPED = frozenset({"TABLE", "VIEW", "SCHEMA", "DATABASE", "COLUMN"})


def _dropped(words: list[str], at: int) -> list[tuple[str, str]]:
    """`DROP TABLE`, `DROP VIEW`, `DROP MATERIALIZED VIEW`, `DROP SCHEMA`, `DROP DATABASE`,
    or `DROP COLUMN` of an `ALTER TABLE`, at `at`."""
    following = words[at + 1:at + 3]
    if following[:1] and following[0] in _DROPPED:
        return [(SCHEMA, f"DROP {following[0]}")]
    if following == ["MATERIALIZED", "VIEW"]:
        return [(SCHEMA, "DROP MATERIALIZED VIEW")]
    return []


def _names_a_table(statement: list[Token], at: int) -> bool:
    """Is the token at `at` where TRUNCATE the command names its table? In GRANT, REVOKE and
    CREATE TRIGGER the word names a privilege or an event and is followed by `ON`, `OR` or a
    comma, both reserved words that never name a table; as MySQL's function, by `(`."""
    if at >= len(statement):
        return False
    kind, text = statement[at]
    return kind == "name" or (kind == "word" and text.upper() not in ("ON", "OR"))


# ---------------------------------------------------------------------------------------------
# ALTER TABLE [IF EXISTS] [ONLY] name [*] action [, action …]

# What an action's DROP may drop that holds no data: a constraint, an index or a key.
_KEEPS_THE_DATA = frozenset({"CONSTRAINT", "INDEX", "KEY", "PRIMARY", "FOREIGN", "CHECK"})


def _altered(statement: list[Token], at: int) -> list[str]:
    """What the actions of the `ALTER TABLE` whose table name is at `at` lose."""
    at = _past(statement, at, ("IF", "EXISTS"))
    at = _past(statement, at, ("ONLY",))
    at = _past_name(statement, at)
    at = at + 1 if statement[at:at + 1] == [("punct", "*")] else at
    lost = []
    for action in _actions(statement[at:]):
        words = [_keyword(token) for token in action] + ["", ""]
        if words[0] == "DROP" and words[1] not in _KEEPS_THE_DATA:
            lost.append("DROP COLUMN")
        elif words[0] == "RENAME" and words[1] != "CONSTRAINT":
            lost.append("RENAME")
        elif words[0] == "ALTER" and _a_new_type(action):
            lost.append("ALTER COLUMN TYPE")
    return lost


def _past(statement: list[Token], at: int, words: tuple[str, ...]) -> int:
    """Past `words` where they stand at `at`."""
    spelled = [_keyword(token) for token in statement[at:at + len(words)]]
    return at + len(words) if spelled == list(words) else at


def _past_name(statement: list[Token], at: int) -> int:
    """Past the qualified name at `at`: `users`, `public.users`, `"s"."t"`."""
    at += 1
    while statement[at:at + 1] == [("punct", ".")] and at + 1 < len(statement):
        at += 2
    return at


def _actions(tokens: list[Token]) -> list[list[Token]]:
    """`tokens` split at each comma outside parentheses."""
    out: list[list[Token]] = [[]]
    depth = 0
    for token in tokens:
        depth += {("punct", "("): 1, ("punct", ")"): -1}.get(token, 0)
        if token == ("punct", ",") and depth == 0:
            out.append([])
        else:
            out[-1].append(token)
    return [action for action in out if action]


def _a_new_type(action: list[Token]) -> bool:
    """Does `ALTER [COLUMN] name …` give the column a type: `TYPE`, or `SET DATA TYPE`?"""
    at = _past(action, 1, ("COLUMN",))
    rest = [_keyword(token) for token in action[at + 1:at + 4]]
    return rest[:1] == ["TYPE"] or rest == ["SET", "DATA", "TYPE"]


# ---------------------------------------------------------------------------------------------
# Statements that write rows.


def _writes_rows(statement: list[Token], words: list[str], at: int) -> bool:
    """Does a statement that writes rows begin at `at`: `DELETE FROM`, `UPDATE … SET`,
    `INSERT INTO`, `MERGE INTO`, `COPY name`? Not the `ON DELETE` of a foreign key, the
    `DO UPDATE SET` of an upsert, a `FOR UPDATE` lock or a trigger's event."""
    word = words[at]
    if word in ("DELETE", "INSERT", "MERGE"):
        return words[at + 1:at + 2] == ["FROM" if word == "DELETE" else "INTO"]
    if word == "UPDATE":
        return _set_after_a_table(statement, at + 1)
    return word == "COPY" and at + 1 < len(statement) and statement[at + 1][0] in ("word", "name")


def _set_after_a_table(statement: list[Token], at: int) -> bool:
    """`[ONLY] name [*] [[AS] alias] SET` from `at`, as an UPDATE names what it sets."""
    at = _past(statement, at, ("ONLY",))
    if at >= len(statement) or statement[at][0] not in ("word", "name") or \
            _keyword(statement[at]) == "SET":
        return False
    at = _past_name(statement, at)
    at = at + 1 if statement[at:at + 1] == [("punct", "*")] else at
    at = _past(statement, at, ("AS",))
    if at < len(statement) and statement[at][0] in ("word", "name") and _keyword(statement[at]) != "SET":
        at += 1
    return _keyword(statement[at]) == "SET" if at < len(statement) else False


def _row_write(statement: list[Token], words: list[str], at: int) -> list[tuple[str, str]]:
    """A write of rows at `at`, and, for a DELETE or an UPDATE, whether it has no WHERE of its
    own: one at its own depth before the parenthesis that encloses it closes. A WHERE inside a
    subquery chooses the subquery's rows, not the ones written."""
    found = [(DATA, words[at])]
    if words[at] in ("DELETE", "UPDATE") and not _its_own_where(statement, at):
        found.append((ROWS, f"{words[at]} with no WHERE"))
    return found


def _its_own_where(statement: list[Token], at: int) -> bool:
    depth = 0
    for token in statement[at + 1:]:
        depth += {("punct", "("): 1, ("punct", ")"): -1}.get(token, 0)
        if depth < 0:
            return False
        if depth == 0 and _keyword(token) == "WHERE":
            return True
    return False


# ---------------------------------------------------------------------------------------------
# Python, read by its own parser.

# The framework calls that lose what the SQL above loses: Alembic's operations, called on `op`
# or a batch, and Django's migration operations.
_LOSING_CALLS = frozenset({"drop_table", "drop_column", "rename_table", "RemoveField",
                           "DeleteModel", "RenameField", "RenameModel"})
# Alembic's `alter_column` loses data where it changes the type or renames the column.
_LOSING_KEYWORDS = {"alter_column": frozenset({"type_", "new_column_name"})}
_ROW_CALLS = frozenset({"bulk_insert", "RunPython"})
# What a migration runs on the way back, not forward: Alembic's `downgrade()`, and the reverse
# Django's RunSQL and RunPython are given.
_ROLLBACK_FUNCTIONS = frozenset({"downgrade"})
_ROLLBACK_KEYWORDS = frozenset({"reverse_sql", "reverse_code"})
# What stands for an interpolated value inside an f-string or a %-formatted one: a word.
_A_VALUE = " _ "


def _python_findings(text: str) -> list[Finding]:
    """The findings of a Python migration's forward half: the calls it makes, and the SQL in its
    string literals. A module Python cannot parse runs nothing, and finds nothing. One too deep for
    this interpreter's parser (1,500 `+` in a row below Python 3.12) is valid Python all the same,
    and is read as other code is, by its quotes: never passed for having outrun the parser."""
    try:
        tree = ast.parse(textwrap.dedent(text))
    except (SyntaxError, ValueError):
        return []
    except (RecursionError, MemoryError):
        return [found for literal in code_literals(text, ".py") for found in sql_findings(literal)]
    out: list[Finding] = []
    stack: list[ast.AST] = [tree]
    while stack:
        node = stack.pop()
        if _rolls_back(node):
            continue
        literal = _string_of(node)
        if literal is not None:
            out += sql_findings(literal)
            continue
        out += _called(node)
        stack.extend(ast.iter_child_nodes(node))
    return out


def _rolls_back(node: ast.AST) -> bool:
    """Is `node` the way back, or a bare string that runs nothing (a docstring)?"""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return node.name in _ROLLBACK_FUNCTIONS
    if isinstance(node, ast.keyword):
        return node.arg in _ROLLBACK_KEYWORDS
    return isinstance(node, ast.Expr) and _string_of(node.value) is not None


def _string_of(node: ast.AST) -> str | None:
    """The text a string expression spells, its values as words; None for any other. `a + b`
    and `a % b` spell the left and the right, a value where the right is no string, and None
    where the left is none. Walked with a stack: 1,500 `+` in a row raised RecursionError in
    the gate (#437)."""
    stack: list[tuple[ast.AST, bool]] = [(node, False)]
    spelled: list[str | None] = []
    while stack:
        current, joined = stack.pop()
        if not _concatenation(current):
            spelled.append(_literal(current))
        elif not joined:
            stack.append((current, True))
            if isinstance(current.op, ast.Add):
                stack.append((current.right, False))
            stack.append((current.left, False))
        else:
            right = spelled.pop() if isinstance(current.op, ast.Add) else None
            left = spelled.pop()
            spelled.append(None if left is None else
                           left + (right if right is not None else _A_VALUE))
    return spelled[0]


def _concatenation(node: ast.AST) -> bool:
    return isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod))


def _literal(node: ast.AST) -> str | None:
    """A string constant, or an f-string with its values as words; None for any other."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(part.value if isinstance(part, ast.Constant) else _A_VALUE
                       for part in node.values)
    return None


def _called(node: ast.AST) -> list[Finding]:
    """What a call to a migration framework does."""
    if not isinstance(node, ast.Call):
        return []
    name = node.func.attr if isinstance(node.func, ast.Attribute) else \
        node.func.id if isinstance(node.func, ast.Name) else ""
    named = {keyword.arg for keyword in node.keywords}
    if name in _LOSING_CALLS or named & _LOSING_KEYWORDS.get(name, frozenset()):
        return [Finding(SCHEMA, name, _spelled(node, name))]
    return [Finding(DATA, name, _spelled(node, name))] if name in _ROW_CALLS else []


def _spelled(node: ast.Call, name: str) -> str:
    """A call as `ast.unparse` spells it, which recurses as deep as the call nests (#437): past
    what the stack holds, its name and `(…)`."""
    try:
        return ast.unparse(node)
    except RecursionError:
        return f"{name}(…)"


# ---------------------------------------------------------------------------------------------
# Other languages: their string literals, by their quotes and comments.

_SLASHED = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx", ".go", ".java", ".kt",
            ".kts", ".scala", ".groovy", ".cs", ".swift", ".rs", ".c", ".h", ".cc", ".cpp", ".dart")
_HASHED = (".rb", ".ex", ".exs", ".sh", ".bash", ".pl")
# What opens a comment in each language, by its extension; a lexer that knows none for one it
# does not know reads every quote of it as a literal.
_COMMENTS = {**{suffix: ("//", "/*") for suffix in _SLASHED},
             **{suffix: ("#",) for suffix in _HASHED}, ".php": ("//", "/*", "#")}
# Heredocs, where the language has them: Ruby's `<<~SQL`, `<<-SQL`, `<<SQL` and PHP's `<<<SQL`.
_HEREDOC = {".rb": re.compile(r"<<[~-]?(['\"]?)([A-Za-z_]\w*)\1"),
            ".php": re.compile(r"<<<[ \t]*(['\"]?)([A-Za-z_]\w*)\1")}
_LITERAL_START = re.compile(r'"""|\'\'\'|["\'`]')
# Between two pieces of one string: nothing, or the `+` that joins them.
_JOINED = re.compile(r"\s*\+?\s*")


def code_literals(text: str, suffix: str) -> list[str]:
    """The string literals of `text`, code in the language of `suffix`, pieces joined by `+`
    or written side by side read as one."""
    out: list[str] = []
    at, joined_at = 0, -1
    while at < len(text):
        at, literal = _literal_at(text, at, suffix)
        if literal is None:
            continue
        if joined_at >= 0 and _JOINED.fullmatch(text, joined_at, literal[0]):
            out[-1] += literal[1]
        else:
            out.append(literal[1])
        joined_at = at
    return out


def _literal_at(text: str, at: int, suffix: str) -> tuple[int, tuple[int, str] | None]:
    """Where the code goes on past what starts at `at`, and the literal there with its start."""
    for opener in _COMMENTS.get(suffix, ()):
        if text.startswith(opener, at):
            return _past_comment(text, at, opener), None
    heredoc = _HEREDOC[suffix].match(text, at) if suffix in _HEREDOC else None
    if heredoc:
        return _heredoc(text, heredoc)
    quote = _LITERAL_START.match(text, at)
    if quote is None:
        return at + 1, None
    end = _closing(text, quote.end(), quote.group(), backslash=True) if len(quote.group()) == 1 \
        else _triple_end(text, quote.end(), quote.group())
    return end, (at, text[quote.end():end - len(quote.group())])


def _past_comment(text: str, at: int, opener: str) -> int:
    closer = "*/" if opener == "/*" else "\n"
    end = text.find(closer, at + len(opener))
    return len(text) if end < 0 else end + len(closer)


def _triple_end(text: str, at: int, quote: str) -> int:
    end = text.find(quote, at)
    return len(text) + len(quote) if end < 0 else end + len(quote)


def _heredoc(text: str, opened: re.Match) -> tuple[int, tuple[int, str]]:
    """The document a heredoc opens: from the next line to the line that is its delimiter."""
    start = text.find("\n", opened.end())
    start = len(text) if start < 0 else start + 1
    close = re.compile(rf"^[ \t]*{re.escape(opened.group(2))}\b.*$", re.M).search(text, start)
    end = close.start() if close else len(text)
    return (close.end() if close else end), (opened.start(), text[start:end])
