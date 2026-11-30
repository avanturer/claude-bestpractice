"""The literals a text holds, each with the name it is set under, read by the grammar of the
file it is written to.

The credential scan (`redact.find`) judges a VALUE, and only a literal can be a credential worth
rotating: a name, a call, an attribute read, a comment or an `${VAR}` that a shell fills in at run
time holds none. Which characters are a literal is the file's own grammar to say, so it is asked:
`tokenize` for Python, the C family's string and comment syntax for JavaScript, TypeScript, Go,
Java, Ruby and their kin, JSON's for `.json`, the dotenv and properties line for `.env` and
`.properties`, `shlex` for a shell script, and a line grammar of `key: value` and block scalars
for YAML, which has no parser in the standard library. Text of no known grammar (a note, a query,
what a shell command writes) is read as `name = value` and `name: value` pairs.

A shell's `${NAME:-default}` is read as the shell reads it wherever a value is: the default is a
literal and `${NAME}` alone is not (`substituted`).
"""

from __future__ import annotations

import ast
import dataclasses
import io
import itertools
import json
import re
import shlex
import tokenize
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Iterator


@dataclass(frozen=True)
class Literal:
    """A literal `value` set under `name`, written at `start` to `end` of the text read."""

    name: str
    value: str
    start: int
    # Where the value as written ends: its closing quote, or the end of its word or line.
    end: int
    # False where the grammar cannot tell a literal from code: a bare word after `name =` in
    # text of no known grammar is a password in a pasted `.env` and a variable in quoted code.
    certain: bool = True
    # The value an environment lookup falls back to where the variable is unset: a shell's
    # `${NAME:-word}`, `os.environ.get("NAME", "word")`, `process.env.NAME ?? "word"`.
    env_default: bool = False
    # False where no grammar was known to read it by: text of no known grammar, a note, what a
    # shell command writes. Whether a value there is a literal at all is a guess (`certain`).
    known: bool = True


@dataclass(frozen=True)
class _Tok:
    kind: str  # "str", "id", "op" or "end" (where a statement ends)
    text: str
    start: int
    end: int
    value: str = ""


def read(text: str, path: str | None = None) -> list[Literal]:
    """Every literal `text` sets under a name, read by the grammar of `path` (text's own when
    there is none)."""
    if not text:
        return []
    grammar = grammar_of(path)
    if grammar == "text":
        grammar = _by_its_first_line(text)
    return [*_READERS[grammar](text, 0), *_defaults(text)]


# A file's grammar by its name, as editors and the tools themselves pick it.
_BY_SUFFIX = {
    **dict.fromkeys((".py", ".pyi", ".pyw"), "python"),
    **dict.fromkeys((".json", ".jsonc", ".json5", ".ipynb"), "json"),
    **dict.fromkeys((".properties", ".ini", ".cfg"), "lines"),
    **dict.fromkeys((".yml", ".yaml"), "yaml"),
    **dict.fromkeys((".sh", ".bash", ".zsh", ".ksh", ".envrc"), "shell"),
    **dict.fromkeys((".md", ".markdown", ".mdx"), "markdown"),
    **dict.fromkeys((".rb", ".php", ".toml", ".tf", ".tfvars", ".hcl"), "hash"),
    **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".vue", ".svelte"),
                    "js"),
    **dict.fromkeys((".go", ".java", ".kt", ".kts", ".scala", ".groovy", ".gradle", ".cs", ".swift",
                     ".rs", ".dart", ".c", ".h", ".cc", ".cpp", ".hpp", ".m", ".mm"), "c"),
}
# What a Markdown fence's info string names, by the same grammars.
_BY_FENCE = {
    **dict.fromkeys(("python", "py", "python3", "pycon"), "python"),
    **dict.fromkeys(("json", "jsonc", "json5"), "json"),
    **dict.fromkeys(("dotenv", "env", "properties", "ini", "cfg"), "lines"),
    **dict.fromkeys(("yaml", "yml"), "yaml"),
    **dict.fromkeys(("sh", "bash", "shell", "zsh", "console", "shell-session"), "shell"),
    **dict.fromkeys(("ruby", "rb", "php", "toml", "hcl", "terraform"), "hash"),
    **dict.fromkeys(("js", "javascript", "jsx", "ts", "typescript", "tsx", "vue", "svelte"), "js"),
    **dict.fromkeys(("go", "java", "kotlin", "kt", "scala", "groovy", "gradle", "csharp", "cs", "swift",
                     "rust", "rs", "dart", "c", "cpp", "c++"), "c"),
}


def grammar_of(path: str | None) -> str:
    """The grammar a file is written in, by its name: "text" for none known."""
    if not path:
        return "text"
    name = PurePosixPath(str(path).replace("\\", "/")).name.lower()
    if name == ".env" or name.startswith(".env.") or name.endswith(".env"):
        return "lines"
    if name.startswith("dockerfile") or name.endswith(".dockerfile"):
        return "shell"
    if _COMPOSE.match(name):
        return "compose"
    return _BY_SUFFIX.get(PurePosixPath(name).suffix, "text")


# An interpreter a script names on its first line, `#!/usr/bin/env python3`, for a file whose
# name says nothing (`plugin/bin/pre-tool`).
_SHEBANG = re.compile(r"^#![^\n]*?\b(?:(?P<python>python[0-9.]*)|(?P<shell>(?:ba|z|k|da)?sh)|(?P<js>node|deno|bun))\b")


def _by_its_first_line(text: str) -> str:
    found = _SHEBANG.match(text)
    return found.lastgroup if found else "text"


# Compose's own file names: `compose.yaml`, `docker-compose.override.yml`.
_COMPOSE = re.compile(r"^(?:docker-)?compose(?:[.-][\w.-]*)?\.ya?ml$")


# --- a value as a shell fills it in -------------------------------------------------------------

# `$NAME`, `${…}`, `$(…)` and a backquoted command: filled in when the line runs.
_FILLED = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*|[0-9#?@*!$-])|\$\{|\$\(|`")
# Inside `${…}`: a name and an operator whose word the shell uses as the value. `:?` and `?`
# print their word as an error, `:+` and `+` use it only when the variable is SET (still a
# literal written down), and `:` alone is Spring's and Quarkus's default, `${DB_PASSWORD:pw}`.
_EXPANSION = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*(?P<op>:-|:=|:\+|:\?|:|-|=|\+|\?)(?P<word>.*)$", re.S)


def substituted(value: str) -> str:
    """The characters of `value` that are written down rather than filled in when it is used:
    `${NAME}` and `$NAME` gone, `${NAME:-word}`'s word kept, `$(…)` gone."""
    if "$" not in value and "`" not in value:
        return value
    out: list[str] = []
    at = 0
    for found in _FILLED.finditer(value):
        if found.start() < at:
            continue
        out.append(value[at:found.start()])
        opened = found.group()
        if opened in ("${", "$("):
            close = _closing(value, found.end(), "{" if opened == "${" else "(")
            if close == len(value):
                # Never closed, it is no substitution: the shell refuses the line, and what is
                # written stays written.
                out.append(opened)
                at = found.end()
                continue
            inner = value[found.end():close]
            if opened == "${":
                parts = _EXPANSION.match(inner)
                if parts and not parts.group("op").endswith("?"):
                    out.append(substituted(parts.group("word")))
            at = close + 1
        elif opened == "`":
            close = value.find("`", found.end())
            at = len(value) if close < 0 else close + 1
        else:
            at = found.end()
    out.append(value[at:])
    return "".join(out)


# `${NAME:-word}`, `${NAME-word}`, `${NAME:=word}`, `${NAME=word}` and Spring's `${NAME:word}`: the
# value NAME has where nothing sets it, wherever the construct is written.
_DEFAULT = re.compile(r"\$\{(?P<name>[A-Za-z_][A-Za-z0-9_.]*)(?::-|:=|-|=|:(?![-=+?]))(?P<word>[^{}]*)\}")


def _defaults(text: str) -> Iterator[Literal]:
    """Each default a `${…}` writes down, as a literal set under the variable it is the value of:
    `pw="${DB_PASSWORD:-…}"` sets DB_PASSWORD's, whatever `pw` is called."""
    for found in _DEFAULT.finditer(text):
        yield Literal(found.group("name"), substituted(found.group("word")), found.start("word"),
                      found.end("word"), env_default=True)


def _written(name: str, raw: str, start: int, end: int, certain: bool = True) -> Literal:
    """A literal whose value is written `raw`, filled in as a shell fills it: one a `${NAME:-…}`
    default makes is what an environment lookup falls back to."""
    return Literal(name, substituted(raw), start, end, certain, env_default=bool(_DEFAULT.search(raw)))


def _closing(text: str, at: int, opener: str) -> int:
    """Where the bracket opened just before `at` closes, nesting counted; the end if never."""
    closer = "}" if opener == "{" else ")"
    depth = 1
    for index in range(at, len(text)):
        char = text[index]
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return index
    return len(text)


# --- Python, by tokenize ------------------------------------------------------------------------

_SKIPPED = {tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING,
            tokenize.ENDMARKER}
_FSTRING_START = getattr(tokenize, "FSTRING_START", None)
_FSTRING_MIDDLE = getattr(tokenize, "FSTRING_MIDDLE", None)
_FSTRING_END = getattr(tokenize, "FSTRING_END", None)


def _python(text: str, base: int) -> Iterator[Literal]:
    tokens = _python_tokens(text, base)
    yield from _pairs(tokens, quoted_keys_only=True)
    yield from _looked_up(tokens)


def _python_tokens(text: str, base: int) -> list[_Tok]:
    """`tokenize`'s tokens as `_Tok`s. A fragment it cannot read on (an `Edit`'s piece of a
    file, a bracket opened and never closed) is read on from the line after where it stopped."""
    lines = text.splitlines(keepends=True)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    out: list[_Tok] = []
    row = 0
    while row < len(lines):
        reached = _tokens_from(lines, row, starts, base, out)
        row = max(reached, row + 1) if reached < len(lines) else len(lines)
    return out


def _tokens_from(lines: list[str], row: int, starts: list[int], base: int, out: list[_Tok]) -> int:
    """Tokens from line `row` on into `out`; the line where reading stopped, or past the end."""
    feed = iter(lines[row:])
    fstring: list = []
    last = row
    try:
        for token in tokenize.generate_tokens(lambda: next(feed, "")):
            last = row + token.start[0] - 1
            if token.type in _SKIPPED:
                continue
            if fstring or token.type == _FSTRING_START:
                fstring.append(token)
                if token.type == _FSTRING_END and _fstring_closed(fstring):
                    out.append(_Tok("str", "f", _offset(fstring[0].start, row, starts, base),
                                    _offset(token.end, row, starts, base), _fstring_text(fstring)))
                    fstring = []
                continue
            out.append(_python_tok(token, _offset(token.start, row, starts, base),
                                   _offset(token.end, row, starts, base)))
    except (tokenize.TokenError, SyntaxError):
        at = base + starts[min(last, len(lines) - 1)]
        out.append(_Tok("end", "", at, at))
        return last + 1
    return len(lines)


def _offset(where: tuple[int, int], row: int, starts: list[int], base: int) -> int:
    """A (line, column) of `tokenize`'s, read from line `row` on, as an offset of the text."""
    line = min(row + where[0] - 1, len(starts) - 1)
    return base + starts[line] + where[1]


def _fstring_closed(tokens: list) -> bool:
    depth = sum(1 if t.type == _FSTRING_START else -1 if t.type == _FSTRING_END else 0 for t in tokens)
    return depth == 0


def _fstring_text(tokens: list) -> str:
    """The characters of an f-string written down: its middles at its own depth."""
    depth, braces, text = 0, 0, []
    for token in tokens:
        if token.type == _FSTRING_START:
            depth += 1
        elif token.type == _FSTRING_END:
            depth -= 1
        elif token.type == tokenize.OP and token.string in "{}":
            braces += 1 if token.string == "{" else -1
        elif token.type == _FSTRING_MIDDLE and depth == 1 and braces == 0:
            text.append(token.string)
    return "".join(text)


def _python_tok(token: tokenize.TokenInfo, at: int, end: int) -> _Tok:
    if token.type == tokenize.STRING:
        return _Tok("str", token.string, at, end, _python_string(token.string))
    if token.type == tokenize.NAME:
        return _Tok("id", token.string, at, end)
    if token.type == tokenize.NEWLINE:
        return _Tok("end", "", at, end)
    return _Tok("op", token.string, at, end)


_PREFIX = re.compile(r"^[A-Za-z]*")


def _python_string(token: str) -> str:
    """A string token's value; an f-string's written characters, its fields taken out."""
    prefix = _PREFIX.match(token).group().lower()
    if "f" in prefix or "t" in prefix:
        body = token[len(prefix):]
        quote = 3 if body[:3] in ('"""', "'''") else 1
        return _without_fields(body[quote:-quote])
    try:
        value = ast.literal_eval(token)
    except (ValueError, SyntaxError):
        return token[len(prefix):].strip("\"'")
    return value.decode("latin-1") if isinstance(value, bytes) else str(value)


def _without_fields(body: str) -> str:
    """An f-string body before 3.12 tokenised it: `{{` and `}}` kept as braces, fields out."""
    out, at = [], 0
    while at < len(body):
        char = body[at]
        if char in "{}" and body[at + 1:at + 2] == char:
            out.append(char)
            at += 2
        elif char == "{":
            at = _closing(body, at + 1, "{") + 1
        else:
            out.append(char)
            at += 1
    return "".join(out)


# --- the C family, by its string and comment syntax --------------------------------------------

_C_TOKEN = re.compile(
    r"""(?P<space>\s+)"""
    r"""|(?P<line>//[^\n]*)"""
    r"""|(?P<block>/\*.*?(?:\*/|\Z))"""
    r"""|(?P<hash>\#[^\n]*)"""
    r'''|(?P<triple>"""(?:\\.|(?!""").)*(?:"""|\Z))'''
    r"""|(?P<double>"(?:\\.|[^"\\\n])*(?:"|$))"""
    r"""|(?P<single>'(?:\\.|[^'\\\n])*(?:'|$))"""
    r"""|(?P<back>`(?:\\.|[^`\\])*(?:`|\Z))"""
    r"""|(?P<id>[A-Za-z_$@][\w$]*)"""
    r"""|(?P<num>\d[\w.]*)"""
    r"""|(?P<op>===|!==|==|!=|=>|:=|\?\.|\?\?|\|\||&&|::|->|.)""",
    re.S | re.M,
)
# A JavaScript regular expression, which a `/` opens where an operand may start: after an
# operator or a bracket, never after a name, a number or a closing bracket.
_JS_REGEX = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
_ESCAPE = re.compile(r"\\(.)", re.S)
_ESCAPED = {"n": "\n", "t": "\t", "r": "\r", "0": "\0"}
_INTERPOLATED = re.compile(r"#\{[^}\n]*\}")


def _c_tokens(text: str, base: int, family: str) -> list[_Tok]:
    out: list[_Tok] = []
    at = 0
    while at < len(text):
        if text[at] == "/" and family == "js" and _operand_may_start(out):
            regex = _JS_REGEX.match(text, at)
            if regex:
                out.append(_Tok("op", "regex", base + at, base + regex.end()))
                at = regex.end()
                continue
        found = _C_TOKEN.match(text, at)
        kind = found.lastgroup
        if kind == "hash" and family != "hash":
            found, kind = re.compile(r"\#").match(text, at), "op"
        at = found.end()
        if kind in ("space", "line", "block", "hash"):
            continue
        out.append(_c_tok(kind, found.group(), base + found.start(), family))
    return out


def _operand_may_start(out: list[_Tok]) -> bool:
    return not out or (out[-1].kind == "op" and out[-1].text not in (")", "]", "}", "regex"))


def _c_tok(kind: str, text: str, at: int, family: str) -> _Tok:
    if kind in ("double", "single", "back", "triple"):
        quote = 3 if kind == "triple" else 1
        body = text[quote:-quote] if len(text) >= 2 * quote and text[-1] == text[0] else text[quote:]
        return _Tok("str", text, at, at + len(text), _c_string(body, kind, family))
    return _Tok("id" if kind == "id" else "op", text, at, at + len(text))


def _c_string(body: str, kind: str, family: str) -> str:
    if family == "json" and kind == "double":
        return _json_string(body)
    value = _ESCAPE.sub(lambda m: _ESCAPED.get(m.group(1), m.group(1)), body)
    if kind != "single":
        value = _INTERPOLATED.sub("", value)
    return substituted(value)


def _json_string(body: str) -> str:
    """A JSON string's value as `json` reads it; one it cannot (a fragment cut mid-escape) as the
    C family's."""
    try:
        return json.loads('"' + body + '"')
    except ValueError:
        return _c_string(body, "double", "c")


def _c_family(family: str):
    return lambda text, base: _pairs_and_lookups(_c_tokens(text, base, family))


def _pairs_and_lookups(tokens: list[_Tok]) -> Iterator[Literal]:
    yield from _pairs(tokens)
    yield from _looked_up(tokens)


# --- pairs of a name and a literal, over the tokens of either ----------------------------------

# What sets, passes or compares a value under a name.
_SETS = frozenset({"=", ":", ":=", "=>", "==", "===", "!=", "!=="})
# What a type annotation between a name and its `=` is made of: `password: Optional[str] =`.
_TYPE_PARTS = frozenset({".", "<", ">", "[", "]", "?", "&", "*", "|", ","})


def _pairs(tokens: list[_Tok], quoted_keys_only: bool = False) -> Iterator[Literal]:
    """Each literal set under a name: a string (adjacent ones joined, as the compiler joins
    them) right after an operator in `_SETS` that has a name before it."""
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.kind != "str" or index == 0:
            index += 1
            continue
        joined, after = _joined(tokens, index)
        sets = tokens[index - 1]
        if sets.kind == "op" and sets.text in _SETS:
            name = _name_before(tokens, index - 1, quoted_keys_only)
            if name:
                yield Literal(name, joined, token.start, tokens[after - 1].end)
        index = after


# A name that is the environment's: `env`, `ENV`, `environ`, `getenv`, `environment`.
_ENVIRONMENT = re.compile(r"(?i)^(?:get)?env(?:iron(?:ment)?)?$")


def _looked_up(tokens: list[_Tok]) -> Iterator[Literal]:
    """The default an environment lookup falls back to, as a literal set under the variable:
    `os.environ.get("NAME", "word")`, `getenv("NAME", "word")`, `process.env.NAME ?? "word"`
    (or `||`, or `env["NAME"]`)."""
    for index, token in enumerate(tokens):
        if token.kind == "str" and index >= 4:
            name = _second_argument_of_a_lookup(tokens, index) or _fallback_of_a_lookup(tokens, index)
            if name:
                yield Literal(name, token.value, token.start, token.end, env_default=True)


def _second_argument_of_a_lookup(tokens: list[_Tok], index: int) -> str:
    opened, key, comma = tokens[index - 3], tokens[index - 2], tokens[index - 1]
    if opened.text != "(" or key.kind != "str" or comma.text != ",":
        return ""
    at = index - 4
    while at >= 0 and (tokens[at].kind == "id" or tokens[at].text == "."):
        if tokens[at].kind == "id" and _ENVIRONMENT.match(tokens[at].text):
            return key.value
        at -= 1
    return ""


def _fallback_of_a_lookup(tokens: list[_Tok], index: int) -> str:
    if tokens[index - 1].text not in ("??", "||"):
        return ""
    last = tokens[index - 2]
    if last.kind == "id" and tokens[index - 3].text == "." and _ENVIRONMENT.match(tokens[index - 4].text):
        return last.text
    if last.text == "]" and index >= 5 and tokens[index - 3].kind == "str" and tokens[index - 4].text == "[" \
            and _ENVIRONMENT.match(tokens[index - 5].text):
        return tokens[index - 3].value
    return ""


def _joined(tokens: list[_Tok], index: int) -> tuple[str, int]:
    parts = []
    while index < len(tokens) and tokens[index].kind == "str":
        parts.append(tokens[index].value)
        index += 1
    return "".join(parts), index


def _name_before(tokens: list[_Tok], at: int, quoted_keys_only: bool) -> str:
    """The name the operator at `at` sets: the name or key before it, past a type annotation
    (`password: str =`), out of a subscript (`env["API_KEY"] =`), or Go's `var name Type =`."""
    sets, before = tokens[at].text, at - 1
    if before < 0:
        return ""
    prior = tokens[before]
    if prior.kind == "str":
        return prior.value
    if prior.kind == "op" and prior.text == "]":
        return _subscript_key(tokens, before)
    if prior.kind != "id" or (sets == ":" and quoted_keys_only):
        return ""
    return _declared_name(tokens, before) if sets == "=" else prior.text


def _declared_name(tokens: list[_Tok], before: int) -> str:
    """The name an `=` assigns, the name token at `before` being the last before it."""
    annotated = _annotated_name(tokens, before)
    if annotated:
        return annotated
    if before >= 2 and tokens[before - 1].kind == "id" and tokens[before - 2].text in ("var", "const"):
        return tokens[before - 1].text
    return tokens[before].text


def _subscript_key(tokens: list[_Tok], close: int) -> str:
    for index in range(close - 1, max(close - 8, -1), -1):
        if tokens[index].kind == "str":
            return tokens[index].value
        if tokens[index].text == "[":
            break
    return ""


def _annotated_name(tokens: list[_Tok], at: int) -> str:
    for index in range(at - 1, max(at - 12, 0), -1):
        token = tokens[index]
        if token.kind == "op" and token.text == ":":
            prior = tokens[index - 1]
            return prior.text if prior.kind == "id" else ""
        if token.kind not in ("id",) and not (token.kind == "op" and token.text in _TYPE_PARTS):
            return ""
    return ""


# --- dotenv, properties and INI lines -----------------------------------------------------------

_LINE_PAIR = re.compile(
    r"^[ \t]*(?:export[ \t]+)?(?P<name>[A-Za-z_][\w.\-]*)[ \t]*[=:][ \t]*(?P<value>.*)$", re.M)


def _lines(text: str, base: int) -> Iterator[Literal]:
    """`NAME=value` and `name: value`, a value quoted (to its closing quote, over lines as
    dotenv allows) or bare (to an unquoted ` #` or the end of the line)."""
    for found in _LINE_PAIR.finditer(text):
        value, start, end = _line_value(text, found.start("value"), found.end("value"))
        expands = text[found.start("value"):found.start("value") + 1] != "'"
        yield Literal(found.group("name"), value, base + start, base + end,
                      env_default=expands and bool(_DEFAULT.search(text[start:end])))


def _line_value(text: str, start: int, end: int) -> tuple[str, int, int]:
    """A line's value, where it starts and where it ends."""
    quote = text[start:start + 1]
    if quote in ("'", '"'):
        close = text.find(quote, start + 1)
        while quote == '"' and close > 0 and text[close - 1] == "\\":
            close = text.find(quote, close + 1)
        close = close if close >= 0 else end
        body = text[start + 1:close]
        return (body if quote == "'" else substituted(_ESCAPE.sub(r"\1", body))), start + 1, close
    bare = re.split(r"[ \t]+[#;]", text[start:end], maxsplit=1)[0].strip()
    return substituted(bare), start, start + len(bare)


# --- YAML, by a line grammar --------------------------------------------------------------------

_YAML_ENTRY = re.compile(
    r"^(?P<indent>[ \t]*)(?P<dash>(?:-[ \t]+)*)"
    r"(?:(?P<key>\"(?:\\.|[^\"\\])*\"|'(?:''|[^'])*'|[^\s#'\"\-?:,\[\]{}][^:#\n]*?|[\-?:][^\s:#\n][^:#\n]*?)"
    r"[ \t]*:(?:[ \t]+|$))?(?P<rest>.*)$")
# Where the text may be no YAML, a key is one word: `function f(password: Uint8Array)` is code.
_NOT_A_WORD = re.compile(r"[\s()]")
_BLOCK = re.compile(r"^[|>][+\-0-9]*[ \t]*(?:#.*)?$")
_PROPERTY = re.compile(r"^(?:(?:![^\s]*|&[^\s]+)[ \t]+)*")


def _yaml(text: str, base: int, compose: bool = False, plain_in_doubt: bool = False) -> Iterator[Literal]:
    """`key: value` entries: a value on its line (plain, quoted, after a tag or an anchor), a
    block scalar (`|` or `>`) on the lines more indented than its key, and a plain scalar
    started on the next line, where that line is no entry of its own. In a compose file, an
    item `- NAME=value` sets NAME, as compose reads its `environment` list. `plain_in_doubt`:
    the text may be no YAML, and an unquoted value may then be code (`token: someVariable`)."""
    sheet = _Sheet.of(text, base)
    row = 0
    while row < len(sheet.lines):
        found, row = _yaml_entry(sheet, row, compose, plain_in_doubt)
        if found is not None:
            yield found


@dataclass(frozen=True)
class _Sheet:
    """A text's lines, and the offset each starts at in the text read."""

    lines: list[str]
    starts: list[int]

    @classmethod
    def of(cls, text: str, base: int) -> "_Sheet":
        lines = text.split("\n")
        starts = [base]
        for line in lines:
            starts.append(starts[-1] + len(line) + 1)
        return cls(lines, starts)


def _yaml_entry(sheet: _Sheet, row: int, compose: bool, plain_in_doubt: bool) -> tuple[Literal | None, int]:
    """The literal the entry on line `row` sets, if any, and the line after the entry."""
    entry = _YAML_ENTRY.match(sheet.lines[row])
    key = entry.group("key") if entry else None
    if key is None:
        return (_compose_item(sheet, row, entry) if entry and compose else None), row + 1
    if plain_in_doubt and _NOT_A_WORD.search(key):
        return None, row + 1
    rest = _PROPERTY.sub("", entry.group("rest"), count=1)
    value, after = _yaml_value(sheet.lines, row, rest, len(entry.group("indent")) + len(entry.group("dash")))
    if value is None:
        return None, after
    quoted = rest.strip()[:1] in ("'", '"')
    return _written(_yaml_key(key), value, sheet.starts[row] + entry.start("rest"), sheet.starts[after] - 1,
                    certain=quoted or not plain_in_doubt), after


def _compose_item(sheet: _Sheet, row: int, entry: "re.Match") -> Literal | None:
    """An item `- NAME=value` of a compose list, as compose reads `environment`."""
    item = _yaml_scalar(entry.group("rest")) if entry.group("dash") else None
    if not item or "=" not in item:
        return None
    name, _, value = item.partition("=")
    return _written(name.strip(), value, sheet.starts[row] + entry.start("rest"), sheet.starts[row + 1] - 1)


def _yaml_key(key: str) -> str:
    return _yaml_scalar(key) or key


def _yaml_value(lines: list[str], row: int, rest: str, column: int) -> tuple[str | None, int]:
    """The value of the entry on line `row` and the line after it."""
    if _BLOCK.match(rest.strip()):
        body, after = _more_indented(lines, row, column)
        return "\n".join(line.strip() for line in body), after
    if rest.strip() and not rest.lstrip().startswith("#"):
        return _yaml_scalar(rest), row + 1
    following, after = _more_indented(lines, row, column)
    first = following[0].strip() if following else ""
    if not first or _YAML_ENTRY.match(first).group("key") is not None or first.startswith(("-", "#", "[", "{")):
        return None, row + 1
    return _yaml_scalar(" ".join(line.strip() for line in following)), after


def _more_indented(lines: list[str], row: int, column: int) -> tuple[list[str], int]:
    body, at = [], row + 1
    while at < len(lines) and (not lines[at].strip() or _indent(lines[at]) > column):
        body.append(lines[at])
        at += 1
    while body and not body[-1].strip():
        body.pop()
    return [line for line in body if line.strip()], row + 1 + len(body)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _yaml_scalar(rest: str) -> str | None:
    """A flow scalar's value: a quoted one unquoted, a plain one to its comment; None for an
    alias, a flow collection or nothing."""
    rest = rest.strip()
    if not rest or rest[0] in "*[{":
        return None
    if rest[0] == '"':
        close = re.match(r'"(?:\\.|[^"\\])*"', rest)
        body = close.group()[1:-1] if close else rest[1:]
        return _ESCAPE.sub(lambda m: _ESCAPED.get(m.group(1), m.group(1)), body)
    if rest[0] == "'":
        close = re.match(r"'(?:''|[^'])*'", rest)
        return (close.group()[1:-1] if close else rest[1:]).replace("''", "'")
    return re.split(r"[ \t]+#", rest, maxsplit=1)[0].strip()


# --- a shell script, by shlex -------------------------------------------------------------------

_ASSIGNMENT = re.compile(r"^-{0,2}(?P<name>[A-Za-z_][\w.\-]*)=(?P<value>.*)$", re.S)
_COMMENT = re.compile(r"""(?:'[^']*'|"(?:\\.|[^"\\])*"|\\.|[^\s'"\\#]|(?<=\S)#)+|(?P<comment>#.*)|(?P<open>['"])""")


def _shell(text: str, base: int) -> Iterator[Literal]:
    """Each word `NAME=value` (an assignment, an `export`'s, a `--flag=value`), as `shlex`
    splits a line into words. A quote left open joins the next line, as the shell reads it."""
    lines = text.split("\n")
    start, row = 0, 0
    while row < len(lines):
        logical, first = lines[row], start
        start += len(lines[row]) + 1
        row += 1
        words = _shell_words(logical)
        while words is None and row < len(lines):
            logical += "\n" + lines[row]
            start += len(lines[row]) + 1
            row += 1
            words = _shell_words(logical)
        for word in words or []:
            assigned = _ASSIGNMENT.match(word)
            if assigned:
                yield _written(assigned.group("name"), assigned.group("value"), base + first, base + start - 1)


def _shell_words(line: str) -> list[str] | None:
    """The words of a line, a comment taken off where bash starts one; None for a quote left
    open."""
    pieces = list(_COMMENT.finditer(line))
    if any(piece.group("open") for piece in pieces):
        return None
    code = " ".join(piece.group() for piece in pieces if not piece.group("comment"))
    lexer = shlex.shlex(code, posix=True, punctuation_chars=";&|()<>")
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        return list(lexer)
    except ValueError:
        return None


# --- Markdown, by its fences --------------------------------------------------------------------

_FENCE = re.compile(r"^(?P<fence>`{3,}|~{3,})[ \t]*(?P<info>[^\s`{]*)[^\n]*\n(?P<body>.*?)(?:^(?P=fence)[ \t]*$|\Z)",
                    re.M | re.S)


def _markdown(text: str, base: int) -> Iterator[Literal]:
    """A fenced block by the grammar its info string names, the prose around it as text."""
    at = 0
    for fence in _FENCE.finditer(text):
        yield from _text(text[at:fence.start()], base + at)
        grammar = _BY_FENCE.get(fence.group("info").lower(), "text")
        yield from _READERS[grammar](fence.group("body"), base + fence.start("body"))
        at = fence.end()
    yield from _text(text[at:], base + at)


# --- text of no known grammar -------------------------------------------------------------------

# `name = value` and `name: value`, the name a word that starts where a word can (after a
# space, a quote, a backtick or a bracket, or a flag's dashes) and the value quoted to its
# closing quote on the line, or bare to a space, a quote, a comma or a semicolon.
_TEXT_PAIR = re.compile(
    r"(?<![\w$.\-])(?<!\$\{)-{0,2}(?P<name>[A-Za-z_][\w.\-]*?)[\"']?(?P<sets>[ \t]*(?:=|:(?!//))[ \t]*)"
    r"(?:(?P<quote>[\"'`])(?P<quoted>[^\n]*?)(?P=quote)|(?P<bare>[^\s\"'`,;]+))")


def _text(text: str, base: int) -> Iterator[Literal]:
    """Text of no known grammar, read by each grammar it may be in: as pairs on a line, as YAML
    (a value on the line after its key) and as the C family's tokens (a quoted value on the line
    after its `=` or `:`). A quoted value is a literal in every language; a bare one is where a
    shell, a dotenv file or a properties file writes it, `NAME=value` with nothing around the
    `=`, and in doubt elsewhere: `token = session.user` and `secret: Uint8Array` are code."""
    for literal in itertools.chain(_pairs_on_a_line(text, base), _yaml(text, base, plain_in_doubt=True),
                                   _pairs(_c_tokens(text, base, "c"))):
        yield dataclasses.replace(literal, known=False)


def _pairs_on_a_line(text: str, base: int) -> Iterator[Literal]:
    for found in _TEXT_PAIR.finditer(text):
        group = "quoted" if found.group("quote") else "bare"
        yield _written(found.group("name"), found.group(group), base + found.start(group), base + found.end(group),
                       certain=group == "quoted" or found.group("sets") == "=")


_READERS = {
    "python": _python,
    "json": _c_family("json"),
    "js": _c_family("js"),
    "c": _c_family("c"),
    "hash": _c_family("hash"),
    "lines": _lines,
    "yaml": _yaml,
    "compose": lambda text, base: _yaml(text, base, compose=True),
    "shell": _shell,
    "markdown": _markdown,
    "text": _text,
}
