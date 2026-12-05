"""What a shell line RUNS, rather than what it contains.

Gates that matched a regex against the whole command line were deciding on text. `echo`
of the merge invocation was refused as a merge; `grep` for it in documentation was refused
as a merge; a script whose JSON payload happened to contain it was refused, which is how
the tool for investigating the gate became blocked by the gate (#76).

Reading is not doing, and quoting is not doing. This splits the line into the commands it
would actually execute and hands back their argv, so a gate can ask "is this program, with
this subcommand" instead of "does this string occur anywhere".

Fails towards the old behaviour on purpose: an unparseable line returns nothing, and every
caller is written to fall back to the substring match there. A line crafted to break the
tokeniser must not become a line that walks past the gate.
"""

from __future__ import annotations

import functools
import re

# A redirection's operator, as a token of `segments`.
_REDIRECTION = re.compile(r"[<>&|]*[<>][<>&|]*-?")


class _Quoted(str):
    """A word with a quoted or escaped part, which is never an operator."""


class _Descriptor(str):
    """The number or `{name}` a redirection is written against, which no program receives."""

# Programs that run the rest of their words as the command (card 0045: the one wrapper list, where
# the state gate, the write rules and the git rules each kept their own and each was a wrapper
# short: `exec git push origin HEAD:main`, `setsid` and `ionice -c3` in front were no trunk push,
# `sudo git add -A` no staging of everything, `sudo git merge` no merge). Each with the options it
# takes a value with as a separate word, and how many words of its own come before the command
# (`timeout`'s duration, `chrt`'s priority, `taskset`'s mask). Any other option is one word.
_WRAPPERS: dict[str, tuple[frozenset[str], int]] = {
    "sudo": (frozenset({"-u", "-g", "-C", "-h", "-p", "-D", "-r", "-t", "-U", "-T", "--user",
                        "--group", "--host", "--prompt", "--chdir", "--role", "--type",
                        "--other-user", "--close-from", "--command-timeout"}), 0),
    "doas": (frozenset({"-u", "-C"}), 0),
    "env": (frozenset({"-u", "-C", "--unset", "--chdir"}), 0),
    "command": (frozenset(), 0),
    "builtin": (frozenset(), 0),
    "nohup": (frozenset(), 0),
    "noglob": (frozenset(), 0),
    "exec": (frozenset({"-a"}), 0),
    "time": (frozenset({"-f", "-o", "--format", "--output"}), 0),
    "timeout": (frozenset({"-s", "-k", "--signal", "--kill-after"}), 1),
    "nice": (frozenset({"-n", "--adjustment"}), 0),
    "ionice": (frozenset({"-c", "-n", "--class", "--classdata"}), 0),
    "setsid": (frozenset(), 0),
    "stdbuf": (frozenset({"-i", "-o", "-e", "--input", "--output", "--error"}), 0),
    "chrt": (frozenset(), 1),
    "taskset": (frozenset(), 1),
    "xargs": (frozenset({"-I", "-n", "-P", "-d", "-E", "-s", "-L", "-a", "--max-args",
                         "--max-procs", "--delimiter", "--arg-file", "--replace", "--max-lines",
                         "--max-chars", "--eof"}), 0),
}

# The wrappers that change what runs, not only how: `xargs` adds words read from its input,
# `sudo` and `doas` run it as somebody else with their credentials, `exec` replaces the shell that
# would have gone on. A gate that must read a command exactly as it runs (a merge, decision 0040)
# reads one behind these as one it cannot read; `unwrapped(argv, through_cover=False)` stops there.
_COVERS = frozenset({"xargs", "sudo", "doas", "exec"})

# `command -v gh` asks where gh is; it does not run it.
_LOOKUP_FLAGS = {"-v", "-V", "-p"}


def commands(line: str) -> list[list[str]]:
    """argv of every command in `line`, wrappers and env assignments stripped.

    Empty when the line cannot be tokenised, which the callers treat as "ask the old way".
    """
    return [stripped for stripped in (_unwrap(argv) for argv in segments(line)) if stripped]


# The reserved words bash reads where a command starts, which open a `{ }` group, an `if` or a loop:
# `commands` hands them on as the program, `['then', 'cd', T]`.
_OPENING_WORDS = frozenset({"{", "}", "!", "if", "then", "elif", "else", "fi", "while", "until",
                            "do", "done"})


def commands_in_any_shape(line: str, groups: bool = True) -> list[list[str]]:
    """argv of every command in `line` as `commands` has them, read also where `commands` takes a
    reserved word for the program (`{ }`, `if`, `for`, `while`), and with `groups` where it reads
    none: inside a subshell, a `case` branch, a function body. The reserved words in front are
    taken off. Empty for a line bash would reject, and without `groups` for one holding a
    subshell, a `case` or a function.

    For a reader that asks what a command was given: the head `gh pr create --head X` names is X
    in any shape (card 0124). Where a later command runs is read without `groups`: a `cd` inside
    `( )` moves nothing after it. Never for a reader that vouches (`segments`).
    """
    read = parse(line)
    if not read.complete or (not groups and not read.modelled):
        return []
    out: list[list[str]] = []
    for command in read.commands:
        tokens = list(command.tokens)
        while tokens and tokens[0] in _OPENING_WORDS and not isinstance(tokens[0], _Quoted):
            tokens.pop(0)
        argv = _unwrap(tokens) if tokens else []
        if argv:
            out.append(argv)
    return out


def segments(line: str) -> list[list[str]]:
    """Every command in `line` exactly as written — nothing stripped, nothing unwrapped.

    `commands` drops `FOO=bar` and `timeout 30` to find the program a gate should judge.
    That is the right direction for a REFUSAL and the wrong one for a vouch: stripping
    `GIT_PAGER='sh -c …'` off `git log` yields a read to approve and throws away the half
    that runs. A caller that vouches has to see the line whole and decline what it cannot
    account for, so it gets this instead.
    """
    # `not line` and not `not line.strip()`: whitespace-only tokenises to nothing and
    # falls out empty anyway, and this still answers for a None a caller should not pass.
    if not line:
        return []
    # Copies, so a caller that edits what it was handed cannot change what the next one reads.
    return [list(argv) for argv, _ in _linked(line)]


# Read ONCE per hook call (`parse` is cached): every gate asks its own question of the same line.
@functools.lru_cache(maxsize=8)
def _linked(line: str) -> tuple[tuple[tuple[str, ...], str], ...]:
    """Every command in `line` as written, with the operator that ends it, "" for none; nothing
    for a line bash would reject, or one holding what this hands on no argv for (`Line.modelled`):
    every caller then decides the old way."""
    read = parse(line)
    if not read.complete or not read.modelled:
        return ()
    return tuple((tuple(command.tokens), command.joint) for command in read.commands
                 if command.tokens)


def documents(line: str) -> list[str]:
    """The document of every heredoc `line` opens, as written, a substitution's among them."""
    return [found.body for found in parse(line).documents]


def heredocs(line: str) -> list[tuple[int, int, int, int]]:
    """Each heredoc of `line` where bash reads one: where its operator starts and its delimiter
    ends, and where its document starts and the line goes on after its delimiter."""
    return [(found.opened, found.closed, found.at, found.after) for found in parse(line).documents]


def comments(line: str) -> list[tuple[int, int]]:
    """Where each comment of `line` starts and ends, where bash reads one: not in quotes, a
    document or the middle of a word."""
    return list(parse(line).comments)


# ---------------------------------------------------------------------------------------------
# The one model of a shell line (card 0045).
#
# Every gate used to read the line its own way: `shlex` with marks put in for quotes and
# descriptors, a pattern for heredocs, another for substitutions, a third for "a shell word", a
# map from each word's unquoted text back to how it was typed. Each disagreed with bash somewhere,
# and every disagreement was a line a gate read one way and bash ran another (reviews of PR #429).
# This reads the line once, as bash's parser reads it, and hands every reader the same answer:
# for each simple command its words, each with the text bash's expansions start from and the
# argument quote removal leaves; its redirections with their targets; each heredoc's document,
# whether bash expands it, and where it stands; and the text of every command line bash runs
# inside it (a substitution, a process substitution) as a line of its own. Checked against bash
# on random lines by tests/test_parsers_agree_with_bash.py.


class Word:
    """One word of a command as bash's parser hands it on.

    `text` is what brace expansion starts from: as typed, each backslash-newline gone and each
    `$'…'` / `$"…"` as the plain quote bash's parser turns it into. `value` is the argument
    after quote removal, an expansion whose value is unknown here left as typed. `quoted`: some
    part was quoted or escaped. `expands`: it holds a parameter, a substitution or a tilde, so
    what the command receives is not known from the line. `nested`: the command lines its
    substitutions run."""

    __slots__ = ("text", "value", "quoted", "expands", "nested")

    def __init__(self, text: str, value: str, quoted: bool, expands: bool,
                 nested: tuple[str, ...]) -> None:
        self.text, self.value, self.quoted = text, value, quoted
        self.expands, self.nested = expands, nested

    def __repr__(self) -> str:
        return f"Word({self.text!r})"


class Document:
    """A heredoc: its operator and delimiter as typed, its text, whether bash expands it, and where
    the operator and the text stand in the line (`after`: where the line goes on)."""

    __slots__ = ("opener", "body", "expands", "opened", "closed", "at", "after")

    def __init__(self, opener: str, body: str, expands: bool, opened: int, closed: int, at: int,
                 after: int) -> None:
        self.opener, self.body, self.expands = opener, body, expands
        self.opened, self.closed, self.at, self.after = opened, closed, at, after

    def nested(self) -> list[str]:
        """The command lines bash runs inside this document, where it expands one."""
        return _expansions_in(self.body) if self.expands else []


class Redirection:
    """`2>&1`, `>out`, `<<'EOF'`: the descriptor written against it ("" for none), the operator,
    and its target word, a heredoc's delimiter included; a heredoc carries its `document`."""

    __slots__ = ("descriptor", "operator", "target", "document")

    def __init__(self, descriptor: str, operator: str, target: Word | None) -> None:
        self.descriptor, self.operator, self.target = descriptor, operator, target
        self.document: Document | None = None

    def writes(self) -> bool:
        """Does it write a file its target names? Not `2>&1` or `>&-`, which name a descriptor."""
        if self.target is None or ">" not in self.operator:
            return False
        if self.operator in (">&", "<&") and (self.target.value.isdigit() or self.target.value == "-"):
            return False
        return True


class Command:
    """A simple command: its words, its redirections, the operator after it ("" for none), its
    tokens as `segments` hands them on, redirections in place, and the subshells it runs in
    (`groups`): each `(` open around it, outermost first, by a number no other `(` of the line has."""

    __slots__ = ("words", "redirections", "joint", "tokens", "groups")

    def __init__(self) -> None:
        self.words: list[Word] = []
        self.redirections: list[Redirection] = []
        self.joint = ""
        self.tokens: list[str] = []
        self.groups: tuple[int, ...] = ()

    def argv(self) -> list[str]:
        """The arguments bash hands the program, quote removal done, before brace expansion."""
        return [word.value for word in self.words]

    def nested(self) -> list[str]:
        """The command lines bash runs inside this command's words, targets and documents."""
        out = [line for word in self.words for line in word.nested]
        for redirection in self.redirections:
            out += redirection.target.nested if redirection.target else ()
            out += redirection.document.nested() if redirection.document else ()
        return out


class Line:
    """A shell line read: its commands in order, the comments and documents where they stand, and
    whether bash would read it (`complete`) as this module models it (`modelled`)."""

    __slots__ = ("commands", "comments", "documents", "complete", "modelled")

    def __init__(self) -> None:
        self.commands: list[Command] = []
        self.comments: list[tuple[int, int]] = []
        self.documents: list[Document] = []
        self.complete = True
        # False where the line holds what `segments` hands on no argv for: a subshell, a group in
        # parentheses, a `case` terminator, a substitution or a process substitution outside quotes.
        self.modelled = True


# Bash's control operators and redirections, longest first.
_OPERATORS = ("&>>", ";;&", "<<<", "<<-", "&&", "||", ";;", ";&", "|&", "&>", "<<", "<>", "<&",
              ">>", ">&", ">|", ";", "|", "&", "(", ")", "<", ">")
REDIRECTING = _REDIRECTING = frozenset({"&>>", "<<<", "<<-", "&>", "<<", "<>", "<&", ">>", ">&", ">|", "<", ">"})
# Each wants a command on both sides; a newline after one continues the line.
_NEEDS_A_FOLLOWER = frozenset({"&&", "||", "|", "|&"})
_PIPES = ("|", "|&")
_ENDS_A_WORD = frozenset(" \t\n;&|()<>")
_PLAIN_RUN = re.compile(r"[^\\\s;&|()<>'\"$\x60]+")
_IN_DOUBLE_RUN = re.compile(r"[^\\\"$\x60]+")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]|[@*#?$!-]")
# The parameter a `${` names, its `#` (length) or `!` (indirection) before it.
_BRACED_PARAMETER = re.compile(r"[#!]?(?:[A-Za-z_][A-Za-z0-9_]*|[0-9]+|[@*#?$!-])")
# After it: an offset (`:` before none of `-=+?`), and the operators that take a default word.
_ARITHMETIC_OPERATOR = re.compile(r":(?![-=+?])")
_DEFAULT_OPERATOR = re.compile(r":?[-=+]")
_DESCRIPTOR = re.compile(r"\d+|\{[A-Za-z_][A-Za-z0-9_]*\}")
# The one depth budget of a line (#437): past this many levels of `$(…)`, `${…}`, `$((…))` and
# `<(…)`, or of lines run inside lines (`hidden`), the rest is not read and the line is
# `complete = False` (decision 0139), which every caller refuses or declines on. No real line
# nests past four; the bound keeps the deepest read near 200 frames, under any stack a hook has.
MAX_DEPTH = 16
# Programs that run the next words as the program, one in front of another: `sudo env nice gh`,
# `uv run poetry run pytest`, a gh alias that runs gh. Past this many, what runs is not read.
MOST_WRAPPERS = 8


class _TooDeep(Exception):
    """Raised where a construct opens at `MAX_DEPTH`: the line is read no further."""


@functools.lru_cache(maxsize=16)
def parse(line: str) -> Line:
    """`line` read as bash reads it, in one pass and linear time. Never raises: what bash would
    reject is `complete = False`, and so is a line nesting past `MAX_DEPTH`, read no further
    than where it went too deep. Read no further, rather than stepped over and read on: every
    line a reader hands on as nested was then read whole within the budget, so a caller reading
    those lines again (`hidden`, the state gate) is bounded by the same budget."""
    read = Line()
    try:
        _Reader(line or "", read).commands(0, closing=False, depth=0)
    except _TooDeep:
        read.complete = False
    read.documents.sort(key=lambda document: document.opened)
    return read


class _Scan:
    """Where `_Reader.commands` stands: the command being read, the heredocs waiting for their
    documents, whether an operator owes a command (`owed`) or a group just closed (`closed`),
    and how deep the parentheses and `case`s are."""

    __slots__ = ("at", "command", "pending", "owed", "closed", "parens", "cases", "groups")

    def __init__(self, at: int) -> None:
        self.at = at
        self.command = Command()
        self.pending: list = []
        self.owed = self.closed = False
        self.parens = self.cases = 0
        self.groups: tuple[int, ...] = ()


class _Reader:
    """Reads one text in one pass. A substitution's commands are read by a reader of its own over
    the same text, sharing `found` and `memo`; every nested construct is read here, at the depth
    it stands at, and never by a fresh reader starting again at the top (#437: each did, which
    reset the bound and read each level again, in exponential time)."""

    def __init__(self, text: str, into: Line, documents: list | None = None,
                 memo: dict | None = None) -> None:
        self.text, self.into = text, into
        self.descriptor = ""
        self.after = 0
        # Every document of the line, a substitution's among them: they stand in the same text.
        self.found = into.documents if documents is None else documents
        # What each nested construct read to, by kind, position and depth: `$((` that does not
        # close as arithmetic is read again as `$( (`, and what nests inside it is read once.
        self.memo: dict = {} if memo is None else memo
        # How many `(` this reader has read: each subshell's number in `Command.groups`.
        self.opened = 0

    def broken(self) -> None:
        self.into.complete = False

    # -- commands ------------------------------------------------------------------------------

    def commands(self, at: int, closing: bool, depth: int) -> int:
        """Read commands from `at`; inside a substitution (`closing`) up to the `)` that closes it,
        returned. Commands are recorded only at the top: a substitution's are read again as a
        line of their own by whoever asks for it."""
        scan, top = _Scan(at), not closing
        while scan.at < len(self.text):
            if self.skip(scan, top):
                continue
            if self.text[scan.at] == "\n":
                self.newline(scan, top, closing)
            elif closing and self.closes(scan):
                return self.close(scan, top)
            else:
                self.token(scan, top, depth)
        return self.finish(scan, top, closing)

    def skip(self, scan: _Scan, top: bool) -> bool:
        """Step over a line continuation, a blank or a comment at `scan.at`; False where none
        stands there. A comment is recorded at the top."""
        text, at = self.text, scan.at
        if text.startswith("\\\n", at):
            scan.at += 2
        elif text[at] in " \t":
            scan.at += 1
        elif text[at] == "#":
            end = text.find("\n", at)
            scan.at = len(text) if end < 0 else end
            if top:
                self.into.comments.append((at, scan.at))
        else:
            return False
        return True

    def newline(self, scan: _Scan, top: bool, closing: bool) -> None:
        """A newline ends the command, and the documents its heredocs opened follow it."""
        scan.at += 1
        if scan.command.tokens:
            self.end(scan.command, ";", top)
            scan.command, scan.owed = Command(), False
        scan.at = self.documents(scan.at, scan.pending, closing)
        scan.pending = []

    def closes(self, scan: _Scan) -> bool:
        """Is the character at `scan.at` the `)` closing the substitution being read?"""
        return self.text[scan.at] == ")" and not scan.parens and not scan.cases

    def close(self, scan: _Scan, top: bool) -> int:
        if scan.owed or (scan.pending and not scan.command.tokens):
            self.broken()
        if scan.command.tokens:
            self.end(scan.command, "", top)
        return scan.at

    def token(self, scan: _Scan, top: bool, depth: int) -> None:
        """Read the word, the redirection or the operator at `scan.at`. A `<(` or `>(` is a word."""
        text, at = self.text, scan.at
        substituted = text[at] in "<>" and text[at + 1:at + 2] == "("
        operator = "" if substituted else next(
            (op for op in _OPERATORS if text.startswith(op, at)), "")
        if not operator:
            self.a_word(scan, depth)
        elif operator in _REDIRECTING:
            scan.at = self.redirection(at, operator, scan.command, scan.pending, depth)
        else:
            scan.at += len(operator)
            self.operator(scan, operator, top)

    def a_word(self, scan: _Scan, depth: int) -> None:
        """A word, counted into the `case` nesting where it is a command's first."""
        scan.at = self.word(scan.at, scan.command, depth)
        scan.owed = False
        scan.command.groups = scan.groups
        words = scan.command.words
        if len(words) == 1 and not scan.command.redirections:
            scan.cases = max(scan.cases + {"case": 1, "esac": -1}.get(words[0].value, 0), 0)

    def operator(self, scan: _Scan, operator: str, top: bool) -> None:
        """A control operator: it ends the command before it, and `&&`, `||` and a pipe owe one
        after it."""
        if operator in ("(", ")", ";;", ";&", ";;&"):
            self.group(scan, operator, top)
            return
        if scan.command.tokens:
            self.end(scan.command, operator, top)
            scan.command = Command()
        elif scan.closed and top and self.into.commands:
            # `( a ) | b`, `( a ); b`: the operator after a group joins the group.
            self.into.commands[-1].joint = operator
        elif not scan.closed:
            self.broken()
        scan.owed, scan.closed = operator in _NEEDS_A_FOLLOWER, False

    def group(self, scan: _Scan, operator: str, top: bool) -> None:
        """A group, a subshell or a `case` branch: its commands are read, and `segments`
        declines the line."""
        self.into.modelled = False
        if operator == "(":
            self.opened += 1
            scan.groups += (self.opened,)
        elif operator == ")":
            scan.groups = scan.groups[:-1]
        scan.parens += {"(": 1, ")": -1}.get(operator, 0)
        if scan.parens < 0 and not scan.cases:
            self.broken()
        scan.parens = max(scan.parens, 0)
        if scan.command.tokens:
            scan.command = self.end(scan.command, operator, top)
        scan.owed, scan.closed = False, operator == ")"

    def finish(self, scan: _Scan, top: bool, closing: bool) -> int:
        """The text ran out: a substitution left open or an operator owed a command is broken."""
        if closing or scan.owed:
            self.broken()
        if scan.command.tokens:
            self.end(scan.command, "", top)
        self.documents(scan.at, scan.pending, closing)
        return scan.at

    def end(self, command: Command, joint: str, top: bool) -> Command:
        command.joint = joint
        if top:
            self.into.commands.append(command)
        return Command()

    # -- words ---------------------------------------------------------------------------------

    def word(self, at: int, command: Command, depth: int) -> int:
        """Read one word from `at` into `command`, a descriptor or an assignment among them."""
        word, at = self.read_word(at, depth)
        following = self.text[at:at + 1]
        if following in ("<", ">") and not word.quoted and not word.expands and \
                _DESCRIPTOR.fullmatch(word.text) and self.text[at + 1:at + 2] != "(":
            self.descriptor = word.text
            return at
        command.words.append(word)
        command.tokens.append(_Quoted(word.value) if word.quoted else word.value)
        return at

    def read_word(self, at: int, depth: int) -> tuple[Word, int]:
        text = self.text
        typed: list[str] = []
        value: list[str] = []
        nested: list[str] = []
        flags = {"quoted": False, "expands": text.startswith("~", at)}
        start = at
        while at < len(text):
            char = text[at]
            if char in "<>" and at == start and text[at + 1:at + 2] == "(":
                self.into.modelled = False
                at = self.substitution(at + 2, typed, value, nested, depth, opened=char + "(")
                flags["expands"] = True
            elif char in _ENDS_A_WORD:
                break
            elif char == "\\":
                at = self.backslash(at, typed, value, flags)
            elif char == "'":
                at = self.single(at, typed, value, flags)
            elif char in "\"$\x60":
                at = self.quoted_or_expanded(at, typed, value, nested, depth, flags)
            else:
                at = self.plain(at, typed, value, flags)
        return Word("".join(typed), "".join(value), flags["quoted"], flags["expands"],
                    tuple(nested)), at

    def backslash(self, at: int, typed: list[str], value: list[str], flags: dict) -> int:
        """A backslash outside quotes: a line continuation is nothing, the last character of the
        line is itself, and anything else is the character it quotes."""
        text = self.text
        if text.startswith("\n", at + 1):
            return at + 2
        if at + 1 >= len(text):
            typed.append("\\")
            value.append("\\")
            return at + 1
        typed.append(text[at:at + 2])
        value.append(text[at + 1])
        flags["quoted"] = True
        return at + 2

    def single(self, at: int, typed: list[str], value: list[str], flags: dict) -> int:
        """A single-quoted span from `at`; just past its closing quote."""
        end = self.text.find("'", at + 1)
        if end < 0:
            self.broken()
            end = len(self.text)
        typed.append(self.text[at:end + 1])
        value.append(self.text[at + 1:end])
        flags["quoted"] = True
        return end + 1

    def quoted_or_expanded(self, at: int, typed: list[str], value: list[str], nested: list[str],
                           depth: int, flags: dict) -> int:
        """A `"…"`, `$"…"`, `$'…'`, expansion or backquote at `at`; a `$` that starts none is
        the character itself."""
        text = self.text
        if text[at] == '"' or text.startswith('$"', at):
            flags["quoted"] = True
            return self.double(at + (1 if text[at] == '"' else 2), typed, value, nested, depth,
                               flags)
        if text.startswith("$'", at):
            return self.ansi(at, typed, value, flags)
        if not self.dollar(at, typed, value, nested, depth, flags):
            typed.append(text[at])
            value.append(text[at])
            return at + 1
        if text[at] == "\x60" or text.startswith("$(", at):
            self.into.modelled = False
        return self.after

    def ansi(self, at: int, typed: list[str], value: list[str], flags: dict) -> int:
        """A `$'…'` at `at`, decoded as bash decodes it and spelled as one single-quoted word."""
        end, decoded = _ansi_quote(self.text, at + 2)
        if end > len(self.text):
            self.broken()
        typed.append(_single_quoted(decoded))
        value.append(decoded)
        flags["quoted"] = True
        return end

    def plain(self, at: int, typed: list[str], value: list[str], flags: dict) -> int:
        """A run of characters no quote, expansion or operator starts; `=~` and `:~` expand."""
        run = _PLAIN_RUN.match(self.text, at)
        piece = run.group() if run else self.text[at]
        if "=~" in piece or ":~" in piece:
            flags["expands"] = True
        typed.append(piece)
        value.append(piece)
        return at + len(piece)

    def double(self, at: int, typed: list[str], value: list[str], nested: list[str], depth: int,
               flags: dict) -> int:
        """Read the inside of a double-quoted span from `at`; just past its closing quote."""
        text = self.text
        typed.append('"')
        while at < len(text):
            char = text[at]
            if char == '"':
                typed.append('"')
                return at + 1
            if char == "\\":
                following = text[at + 1:at + 2]
                if following == "\n":
                    at += 2
                    continue
                if following and following in '$\x60"\\':
                    typed.append("\\" + following)
                    value.append(following)
                    at += 2
                    continue
                typed.append("\\")
                value.append("\\")
                at += 1
            elif char in "$\x60" and self.dollar(at, typed, value, nested, depth, flags,
                                                  quoted=True):
                at = self.after
            elif char in "$\x60":
                typed.append(char)
                value.append(char)
                at += 1
            else:
                run = _IN_DOUBLE_RUN.match(text, at)
                typed.append(run.group())
                value.append(run.group())
                at = run.end()
        self.broken()
        return at

    def dollar(self, at: int, typed: list[str], value: list[str], nested: list[str], depth: int,
               flags: dict, quoted: bool = False) -> bool:
        """Read an expansion at `at` (`$(…)`, `$((…))`, a backquote, `${…}`, `$name`) into the
        word, its end in `self.after`; False where the `$` is a character. `quoted`: it stands
        in double quotes or in a document bash expands, where a `${…}` reads quotes otherwise."""
        text = self.text
        if text[at] == "\x60":
            end, body = _backquoted(text, at + 1)
            if end > len(text):
                self.broken()
            nested.append(body)
            piece = text[at:end]
        elif text.startswith("$((", at) and \
                (end := self.arithmetic(at + 3, nested, depth)) is not None:
            piece = text[at:end]
        elif text.startswith("$(", at):
            inner = []
            end = self.substitution(at + 2, inner, [], nested, depth, opened="$(")
            piece = "".join(inner)
        elif text.startswith("${", at):
            end = self.braced(at + 2, nested, depth, quoted)
            if end > len(text):
                self.broken()
            piece = text[at:end]
        else:
            name = _NAME.match(text, at + 1)
            if not name:
                return False
            end = name.end()
            piece = text[at:end]
        flags["expands"] = True
        typed.append(piece)
        value.append(piece)
        self.after = min(end, len(text))
        return True

    def substitution(self, at: int, typed: list[str], value: list[str], nested: list[str],
                     depth: int, opened: str) -> int:
        """Read the command line of a substitution opened at `at` up to its `)`; just past it."""
        text, key = self.text, ("(", at, depth)
        if key not in self.memo:
            _deep_enough(depth)
            inner = _Reader(text, Line(), self.found, self.memo)
            end = inner.commands(at, closing=True, depth=depth + 1)
            self.memo[key] = (end, inner.into.complete)
        end, complete = self.memo[key]
        if not complete or end >= len(text):
            self.broken()
        nested.append(text[at:end])
        piece = opened + text[at:end + 1]
        typed.append(piece)
        value.append(piece)
        return min(end + 1, len(text))

    def braced(self, at: int, nested: list[str], depth: int, quoted: bool = False) -> int:
        """Just past the `}` closing a `${` whose text starts at `at` (past the end where none
        does), the command lines its expansions run added to `nested`. Quotes, escapes and
        nested expansions are not its braces."""
        key = ("{", at, depth, quoted)
        if key not in self.memo:
            self.memo[key] = self.apart(
                lambda start, deeper, found: self.read_braced(start, deeper, found, quoted),
                at, depth)
        end, found, complete = self.memo[key]
        nested.extend(found)
        if not complete:
            self.broken()
        return end

    def read_braced(self, at: int, depth: int, found: list[str], quoted: bool = False) -> int:
        text = self.text
        flags = {"quoted": False, "expands": False}
        literal = _quote_is_a_character(text, at, quoted)
        while at < len(text):
            char = text[at]
            if char == "\\":
                at += 2
            elif char == "'":
                at = self.past_single(at, depth, found, literal)
            elif char == '"':
                at = self.double(at + 1, [], [], found, depth + 1, flags)
            elif char in "$\x60" and self.dollar(at, [], [], found, depth + 1, flags, quoted):
                at = self.after
            elif char == "}":
                return at + 1
            else:
                at += 1
        return len(text) + 1

    def past_single(self, at: int, depth: int, found: list[str], literal: tuple[int, int]) -> int:
        """Past a `'…'` at `at` inside a `${…}`. Within `literal` (`_quote_is_a_character`)
        bash takes the quote for a character: the span still holds a `}`, and each expansion in
        it runs. Elsewhere it is a quote, and nothing in it does."""
        text = self.text
        end = text.find("'", at + 1)
        stop = len(text) if end < 0 else end
        if not literal[0] <= at < literal[1]:
            return stop + 1 if end >= 0 else len(text)
        at += 1
        while at < stop:
            if text[at] == "\\":
                at += 2
            elif text[at] in "$\x60" and self.dollar(at, [], [], found, depth + 1,
                                                       {"quoted": False, "expands": False},
                                                       quoted=True):
                at = self.after
            else:
                at += 1
        return max(at, stop + 1)

    def arithmetic(self, at: int, nested: list[str], depth: int) -> int | None:
        """Just past the `))` closing `$((` whose text starts at `at`, the command lines it runs
        added to `nested`; None where the parentheses do not close as arithmetic, which bash then
        reads as a substitution of a subshell."""
        key = ("((", at, depth)
        if key not in self.memo:
            self.memo[key] = self.apart(self.read_arithmetic, at, depth)
        end, found, complete = self.memo[key]
        if end is not None:
            nested.extend(found)
            if not complete:
                self.broken()
        return end

    def read_arithmetic(self, at: int, depth: int, found: list[str]) -> int | None:
        text = self.text
        parens = 0
        while at < len(text):
            char = text[at]
            if char in "'\"":
                return None
            if char == ")" and not parens:
                return at + 2 if text.startswith("))", at) else None
            parens += {"(": 1, ")": -1}.get(char, 0)
            at = self.past_in_arithmetic(at, depth, found)
        return None

    def past_in_arithmetic(self, at: int, depth: int, found: list[str]) -> int:
        """Just past what stands at `at` inside `$((…))`: an escape, an expansion, its command
        lines added to `found`, or one character. A `$((` inside is its parentheses, counted by
        the caller."""
        text = self.text
        if text[at] == "\\":
            return at + 2
        if text[at] in "$\x60" and not text.startswith("$((", at) and \
                self.dollar(at, [], [], found, depth + 1, {"quoted": False, "expands": False}):
            return self.after
        return at + 1

    def apart(self, read, at: int, depth: int) -> tuple:
        """`read(at, depth, found)` with what it finds broken kept apart from the line's: `(its
        answer, the command lines found, whether all it read was whole)`, so that a `$((` read
        as arithmetic and then as a subshell breaks the line once, by the reading that holds."""
        _deep_enough(depth)
        found: list[str] = []
        before, self.into.complete = self.into.complete, True
        try:
            end = read(at, depth, found)
        finally:
            complete, self.into.complete = self.into.complete, before
        return end, found, complete

    def expansions(self, at: int = 0) -> list[str]:
        """The command lines bash runs when it expands this text as it expands a heredoc's
        document, where a quote is a character: each `$(…)`, `$((…))` holding one, `${…}` and
        backquote."""
        text, found = self.text, []
        while at < len(text):
            if text[at] == "\\":
                at += 2
            elif text[at] in "$\x60" and \
                    self.dollar(at, [], [], found, 0, {"quoted": False, "expands": False},
                                quoted=True):
                at = self.after
            else:
                at += 1
        return found

    # -- redirections and documents ------------------------------------------------------------

    def redirection(self, at: int, operator: str, command: Command, pending: list,
                    depth: int) -> int:
        descriptor, self.descriptor = self.descriptor, ""
        target, end = self.target(at + len(operator), depth)
        redirection = Redirection(descriptor, operator, target)
        command.redirections.append(redirection)
        if descriptor:
            command.tokens.append(_Descriptor(descriptor))
        command.tokens.append(operator)
        if target is not None:
            command.tokens.append(_Quoted(target.value) if target.quoted else target.value)
            if operator in ("<<", "<<-"):
                pending.append((redirection, at, end))
        return end

    def target(self, at: int, depth: int) -> tuple[Word | None, int]:
        """The word a redirection names from `at`, past blanks; None where no word stands."""
        text = self.text
        while at < len(text) and (text[at] in " \t" or text.startswith("\\\n", at)):
            at += 2 if text[at] == "\\" else 1
        if at >= len(text) or text[at] in _ENDS_A_WORD:
            self.broken()
            return None, at
        return self.read_word(at, depth)

    def documents(self, at: int, pending: list, closing: bool) -> int:
        """Read the document of each heredoc in `pending`, from `at`; where the line goes on."""
        text = self.text
        for redirection, opened, closed in pending:
            delimiter = redirection.target
            expands = not delimiter.quoted
            end, after = _document_end(text, at, delimiter.value, redirection.operator == "<<-",
                                       expands, closing)
            document = Document(text[opened:closed], text[at:end], expands, opened, closed, at,
                                after)
            redirection.document = document
            self.found.append(document)
            at = after
        return at


def _quote_is_a_character(text: str, at: int, quoted: bool) -> tuple[int, int]:
    """Within the `${…}` whose text starts at `at`, the span `(start, end)` where bash takes a
    single quote for a character and expands what it holds, as bash 5.3 does: in a subscript and
    an offset or length, which are arithmetic, anywhere; in the word of `-`, `=` and `+` (with or
    without `:`) where the `${…}` is `quoted` (in double quotes, or a document bash expands).
    Empty where every single quote is a quote: `?`, and the patterns of `#`, `%`, `/`, `^`, `,`
    and `@`. Skipping every span let `echo "${x:-'$(gh pr merge 5)'}"` merge unseen."""
    name = _BRACED_PARAMETER.match(text, at)
    if not name:
        return 0, 0
    start = after = name.end()
    if text.startswith("[", after):
        close = text.find("]", after)
        after = len(text) if close < 0 else close + 1
    if _ARITHMETIC_OPERATOR.match(text, after) or (quoted and _DEFAULT_OPERATOR.match(text, after)):
        return start, len(text)
    return start, after


def _document_end(text: str, at: int, delimiter: str, tabs: bool, expands: bool,
                  closing: bool) -> tuple[int, int]:
    """Where a document starting at `at` ends, and where the line goes on past its delimiter:
    the line that is the delimiter (its leading tabs off for `<<-`) or, inside a substitution
    (`closing`), a line the delimiter starts before the `)`. The end of the text for both where
    none comes."""
    line_at = at
    while line_at < len(text):
        logical, stop = _logical_line(text, line_at, expands)
        compared = logical.lstrip("\t") if tabs else logical
        if compared == delimiter:
            return line_at, min(stop + 1, len(text))
        if closing and compared.startswith(delimiter) and \
                compared[len(delimiter):].lstrip(" \t").startswith(")"):
            return line_at, line_at + logical.index(delimiter) + len(delimiter)
        line_at = stop + 1
    return len(text), len(text)


def _logical_line(text: str, at: int, expands: bool) -> tuple[str, int]:
    """A document's line from `at` and the index of the newline ending it. In a document bash
    expands, a backslash-newline joins the next line on."""
    stop = _line_end(text, at)
    while expands and stop < len(text) and _ends_escaped(text, stop):
        stop = _line_end(text, stop + 1)
    return text[at:stop], stop


def _line_end(text: str, at: int) -> int:
    newline = text.find("\n", at)
    return len(text) if newline < 0 else newline


def _ends_escaped(text: str, newline: int) -> bool:
    """Is the newline at `newline` escaped, an odd run of backslashes before it?"""
    before = newline
    while before and text[before - 1] == "\\":
        before -= 1
    return (newline - before) % 2 == 1


def _backquoted(text: str, at: int) -> tuple[int, str]:
    """The command line of a backquoted substitution whose text starts at `at`, as bash reads it:
    a backslash before `$`, a backquote or a backslash taken off; and just past its closing quote
    (past the end where none closes it)."""
    body: list[str] = []
    while at < len(text):
        char = text[at]
        if char == "\\" and text[at + 1:at + 2] in ("$", "\x60", "\\"):
            body.append(text[at + 1])
            at += 2
        elif char == "\\":
            body.append(text[at:at + 2])
            at += 2
        elif char == "\x60":
            return at + 1, "".join(body)
        else:
            body.append(char)
            at += 1
    return len(text) + 1, "".join(body)


def _ansi_quote(text: str, at: int) -> tuple[int, str]:
    """Just past the `'` that closes a `$'…'` whose text starts at `at`, and what bash decodes it to."""
    end = at
    while end < len(text) and text[end] != "'":
        end += 2 if text[end] == "\\" else 1
    return end + 1, _ansi_decoded(text[at:min(end, len(text))])


def _single_quoted(text: str) -> str:
    """`text` as one single-quoted word, as bash's parser spells a `$'…'` it has decoded."""
    return "'" + text.replace("'", "'\\''") + "'"


def _deep_enough(depth: int) -> None:
    """Where a construct opens `depth` levels in: at `MAX_DEPTH` the line is read no further."""
    if depth >= MAX_DEPTH:
        raise _TooDeep


def _expansions_in(text: str) -> list[str]:
    """The command lines bash runs when it expands `text` as it expands a heredoc's document: a
    text of its own, read by a reader of its own."""
    return _Reader(text, Line()).expansions()


# An escape inside `$'…'`, as bash 5 decodes it: a named one, up to three octal digits, up to two
# hex ones, `\u` and `\U` with up to four and eight, `\c` and a control character, and any other
# kept whole with its backslash.
_ANSI_ESCAPE = re.compile(r"\\(?:([abeEfnrtv\\'\"?])|([0-7]{1,3})|x([0-9A-Fa-f]{1,2})"
                          r"|u([0-9A-Fa-f]{1,4})|U([0-9A-Fa-f]{1,8})|c(.))", re.S)
_ANSI_NAMED = {"a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n", "r": "\r",
               "t": "\t", "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?"}


def _ansi_decoded(body: str) -> str:
    """What bash makes of the inside of `$'…'`, ended at its first NUL as a C string is. Read as
    written, `$'\\x2eclaude/claude-bestpractice'` named no state, and was the state to bash."""
    return _ANSI_ESCAPE.sub(_ansi_one, body).split("\0", 1)[0]


def _ansi_one(found: re.Match) -> str:
    named, octal, *hexadecimal, control = found.groups()
    if named:
        return _ANSI_NAMED[named]
    if octal:
        return chr(int(octal, 8) & 0xFF)
    code = next((int(digits, 16) for digits in hexadecimal if digits), None)
    if code is not None:
        return chr(code) if code < 0x110000 else found.group()
    return chr(ord(control) & 0x1F)



def unwrapped(argv: list[str], through_cover: bool = True) -> list[str]:
    """`argv` from the program that really runs: leading `FOO=bar` assignments, the wrappers of
    `_WRAPPERS`, their options and the words they take, stripped.

    Bounded rather than recursive: a line wrapping a wrapper `MOST_WRAPPERS` deep is not a
    shape any real command takes, and an unbounded walk over attacker-supplied argv is a loop.
    """
    for _ in range(MOST_WRAPPERS):
        if not argv:
            return []
        name = program_name(argv[0])
        if _a_lookup(argv):
            return argv
        if _is_assignment(argv[0]):
            argv = argv[1:]
        elif name in _WRAPPERS and len(argv) > 1 and (through_cover or name not in _COVERS):
            argv = _past_wrapper_arguments(argv[1:], *_WRAPPERS[name])
        else:
            return argv
    return argv


_unwrap = unwrapped


def program_name(word: str) -> str:
    """The program a command's first word names, as every gate compares it: its directory gone,
    written with either separator, and a `.exe` off. `/usr/bin/gh`, `C:\\…\\gh.exe` and `gh` are
    one program; each reader taking its own basename was a spelling short somewhere (only the
    CI reader knew a backslash). The sweep in tests/test_unreadable_input_is_bounded.py keeps a
    basename from being taken by hand anywhere else."""
    name = word.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return name[:-4] if name[-4:].lower() == ".exe" else name


def _a_lookup(argv: list[str]) -> bool:
    """`command -v gh` LOOKS UP gh rather than running it, so the strip must not turn a query into
    the thing being queried."""
    return argv[0] == "command" and len(argv) > 1 and argv[1] in _LOOKUP_FLAGS


def _is_assignment(token: str) -> bool:
    """`FOO=bar` before the program name, which the shell consumes as environment."""
    name, sep, _ = token.partition("=")
    return bool(sep) and bool(name) and "/" not in name


def _past_wrapper_arguments(argv: list[str], valued: frozenset[str], own: int) -> list[str]:
    """`argv` past a wrapper's options, the values of those in `valued`, its assignments (`env`)
    and the `own` words it takes before the command."""
    at = 0
    while at < len(argv):
        word = argv[at]
        if word == "--":
            at += 1
            break
        if word.startswith("-") and word != "-":
            at += 2 if word in valued else 1
        elif _is_assignment(word):
            at += 1
        else:
            break
    return argv[min(at + own, len(argv)):]


def runs(line: str, program: str, *subcommand: str, any_shape: bool = False) -> list[list[str]]:
    """Every command in `line` that runs `program` with `subcommand` as its first words; with
    `any_shape`, also inside a group, a subshell, an `if`, a loop or a `case`
    (`commands_in_any_shape`).

    The program is compared on its basename, so `/usr/bin/gh` and `gh` are the same call.
    """
    found: list[list[str]] = []
    for argv in (commands_in_any_shape(line) if any_shape else commands(line)):
        name = program_name(argv[0])
        if name != program:
            continue
        argv = _subcommand_first(argv) if name == "gh" else argv
        if list(argv[1:1 + len(subcommand)]) != list(subcommand):
            continue
        found.append(argv)
    return found


# The options `gh` takes in front of its subcommand, and between its two words, with a value.
_GH_VALUE_FLAGS = {"-R", "--repo", "--hostname"}


def _subcommand_first(argv: list[str]) -> list[str]:
    """A `gh` call with the options written before its subcommand moved behind it.

    `gh -R owner/repo pr merge 5` and `gh pr --repo owner/repo merge 5` merge, as gh 2.89 reads
    them, and with the option where the subcommand was looked for they were no `gh pr merge`
    to any reader here: a merge went through on nobody's word, and a pull request opened that
    way was never recorded. Between the two words only the repository option moves: after
    `gh api`, `-X PUT` is the call's own, and its order is what `PUT` is read by.
    """
    moved: list[str] = []
    words: list[str] = []
    rest = list(argv[1:])
    while rest and len(words) < 2:
        word = rest[0]
        repository = word in _GH_VALUE_FLAGS or word.startswith(("--repo=", "--hostname=")) \
            or (word.startswith("-R") and len(word) > 2)
        if not word.startswith("-"):
            words.append(rest.pop(0))
        elif repository or not words:
            taken = 2 if word in _GH_VALUE_FLAGS else 1
            moved += rest[:taken]
            rest = rest[taken:]
        else:
            break
    return [argv[0], *words, *moved, *rest]


# What only reads (card 0045): one list and one function, asked by the state gate, the pacing of
# polls, the vouch and the merge gate alike, where each kept its own list and each was a program
# or a door short of the others: `tree -o`, `rg --pre=rm` and `git grep -O` wrote or ran through a
# program the state gate's list called a plain read, while the vouch knew those doors.
#
# Programs that read what they are handed and write nothing they name, whatever they are handed,
# save through a door below. Filters write their answer to stdout: not `tee`, `split`, `xxd`,
# `sort` (`-o`), `sed` (`-i`), `awk` or `find`, whose writes are read off their arguments by the
# gates that let them through.
READ_ONLY = frozenset({
    "cat", "head", "tail", "wc", "grep", "rg", "egrep", "fgrep", "nl", "cut", "column", "jq",
    "diff", "cmp", "file", "stat", "basename", "dirname", "realpath", "readlink", "ls", "tree",
    "du", "less", "more", "echo", "printf", "cd", "pwd", "pushd", "popd", "true", ":", "test",
    "[", "sha256sum", "md5sum", "uniq",
    "tr", "paste", "fold", "fmt", "rev", "tac", "od", "strings", "base64", "comm", "join",
    "expand", "numfmt", "date", "seq", "sleep",
    "free", "uptime", "ps", "df", "uname", "whoami", "hostname",
})

# git subcommands that cannot change a file, an index or a ref. `tag`, `branch -d`, `stash`
# and `config` are absent because each of them writes when given the right argument.
GIT_READS = frozenset({
    "log", "diff", "status", "show", "rev-parse", "ls-files", "blame", "describe",
    "shortlog", "cat-file", "diff-tree", "rev-list", "whatchanged", "grep", "ls-tree",
    "check-ignore", "check-attr",
})

# Options that turn a program on the lists above into one that RUNS something, DELETES
# something, or writes where it was asked to read. The program is whitelisted; these are the
# doors its own flags open, named per program because the same letter is harmless anywhere
# else — `-x` stops pytest at its first failure and hands tox a command to run. Read off each
# program's own reference, and the first four run on a machine to see what they do:
#
#   rg --pre=rm zzz .               ran `rm` on every file it searched: the tracked tree, gone
#   pytest --basetemp=DIR           emptied DIR the moment a test asked for `tmp_path`
#   git grep --open-files=CMD       ran CMD on every matching file
#   make --eval='check: ; CMD' check    ran CMD as the recipe of a target named `check`
#
# A long option matches by PREFIX, because git and make take any unambiguous abbreviation —
# `--open-files` above is `--open-files-in-pager`. A single letter matches anywhere in a
# cluster, because `-nOcmd` is `-n -Ocmd`. A bare word is a subcommand that runs whatever
# follows it.
DOORS = {
    "rg": ("--pre", "--pre-glob", "--hostname-bin"),
    "git": ("--output", "--open-files-in-pager", "-O"),
    "tree": ("-o",),
    "file": ("-C", "--compile"),
    "pytest": ("--basetemp", "--override-ini", "-o", "-c", "--pastebin"),
    "pylint": ("--init-hook",),
    "mypy": ("--install-types",),
    "tox": ("--override", "-x", "exec", "e"),
    "make": ("--eval", "-E", "--file", "--makefile", "-f", "--directory", "-C",
             "--include-dir", "-I"),
    "go": ("-exec", "-toolexec", "-vettool", "-ldflags"),
    "cargo": ("--config", "-Z"),
}
# Short options that take a value stuck to them, by program: in `-SOME` the `O` is `-S`'s value,
# and in `git commit -m'Our change'` the message's, not git's `-O` door, while `-nO` and
# `-Otouch` open it (card 0050). git's by subcommand: its only `-O` that runs something is
# `git grep`'s, where `-G` is a flag that takes no value and `-e`, `-f`, `-m`, `-A`, `-B` and `-C`
# each take one.
STUCK_VALUES = {
    "git": "SGmCcFLlMBUXeftu",
    "git grep": "efmABC",
}
# What follows a bare `--`, and whatever a script runner passes on, is read by a program this
# cannot see: `tox -e py -- --basetemp=src` is pytest's door opened through tox. So those
# words are held to every long door above, whoever's it was.
BLIND = tuple(sorted({door for doors in DOORS.values() for door in doors
                       if door.startswith("--")}))


def opens_a_door(name: str, args: list[str], blind: bool = False) -> bool:
    """Does a word of `args` make the program `name` run, delete or write something (`DOORS`)?
    `blind`: the program passes its words on to one this cannot see, held to every long door."""
    doors = BLIND if blind else DOORS.get(name, ())
    stuck = "" if blind else STUCK_VALUES.get(_with_subcommand(name, args), "")
    for index, token in enumerate(args):
        if token == "--":
            return any(is_door(word, BLIND) for word in args[index + 1:])
        if is_door(token, doors, stuck):
            return True
    return False


def _with_subcommand(name: str, args: list[str]) -> str:
    """`name`, and for git its subcommand after it where `STUCK_VALUES` names that one."""
    if name != "git":
        return name
    from .gitpolicy import split_git

    spelled = f"git {split_git(['git', *args])[1]}"
    return spelled if spelled in STUCK_VALUES else name


def is_door(token: str, doors: tuple[str, ...], stuck: str = "") -> bool:
    """Is this one word one of these doors, in any spelling its program accepts? `stuck`: the
    short options that take the rest of their word as a value, which holds no door."""
    if not token.startswith("-"):
        return token in doors
    names = [door.lstrip("-") for door in doors if door.startswith("-")]
    given = token.lstrip("-").partition("=")[0]
    if token.startswith("--"):
        return bool(given) and any(len(name) > 1 and name.startswith(given) for name in names)
    # `-exec` is one option to go; `-Otouch` is `-O touch` to git, `-nO` is `-n -O`.
    return given in names or _door_in_cluster(token[1:], names, stuck)


def _door_in_cluster(letters: str, names: list[str], stuck: str) -> bool:
    """Is a one-letter door among these short flags, before one that takes the rest as a value?"""
    for letter in letters:
        if letter in names:
            return True
        if letter in stuck:
            return False
    return False


def only_reads(argv: list[str]) -> bool:
    """Does this command, its program first, only read: a program of `READ_ONLY`, or `git` with a
    subcommand of `GIT_READS`, with no door of its own opened?"""
    if not argv:
        return False
    name = program_name(argv[0])
    args = without_redirections(argv[1:])
    if name == "git":
        from .gitpolicy import split_git

        return split_git(argv)[1] in GIT_READS and not opens_a_door(name, args)
    return name in READ_ONLY and not opens_a_door(name, args)


# The name a Python goes by.
_PYTHON = re.compile(r"python(?:\d+(?:\.\d+)?)?")


def module_run(argv: list[str]) -> list[str] | None:
    """`python3 -m json.tool f` as the module runs it, `["json.tool", "f"]`, so a gate reads the
    module's words by its own grammar as it reads a program's (card 0140); None for anything else.
    `-m` must be Python's first word: a flag before it is code run all the same (`-i` runs what
    stdin holds once the module returns), so none is taken."""
    if not argv or not _PYTHON.fullmatch(program_name(argv[0])):
        return None
    if argv[1:2] == ["-m"]:
        return argv[2:] or None
    return [argv[1][2:], *argv[2:]] if len(argv) > 1 and argv[1].startswith("-m") else None


def acting(line: str) -> list[list[str]]:
    """The commands in `line` that could do something, readers dropped.

    Empty for an unparseable line, which every caller treats as "decide the old way" —
    failing towards the previous behaviour rather than towards permission.
    """
    return [argv for argv in commands(line) if not only_reads(argv)]


# Programs that run a command line handed to them as ONE string, which is read again here.
_SCRIPT_RUNNERS = {"bash", "sh", "zsh", "dash", "ksh", "ash", "fish", "eval", "su", "ssh",
                   "watch", "script"}


def without_redirections(words: list[str]) -> list[str]:
    """`words` as the program receives them: each redirection gone, with its target and the
    descriptor written against it. `gh pr merge 5 >out` passes `5` on, `gh pr merge 5>out` and
    `gh pr merge 2>&1` pass nothing, and `-b '> said'` is a flag and its value."""
    kept: list[str] = []
    target = False
    for word in words:
        if target or isinstance(word, _Descriptor):
            target = False
        elif not isinstance(word, _Quoted) and _REDIRECTION.fullmatch(word):
            target = True
        else:
            kept.append(word)
    return kept


def written_by_redirection(words: list[str]) -> list[str]:
    """The files `words` redirect output into, as written: the word after each operator that
    writes. `2>&1` and `>&-` name a descriptor, `<` reads, and a quoted `>` is text."""
    targets: list[str] = []
    operator = ""
    for word in words:
        if operator:
            if ">" in operator and not word.isdigit() and word != "-":
                targets.append(str(word))
            operator = ""
        elif not isinstance(word, (_Quoted, _Descriptor)) and _REDIRECTION.fullmatch(word):
            operator = word
    return targets


def masked_by(line: str, argv: list[str]) -> str | None:
    """The operator that lets `line` exit 0 when its command `argv` failed, "" when none does.
    None when `argv` is not a command of `line`.

    A pipe after it hands the line the next command's status; `;`, `||` or `&` after it, or a
    line sent to the background, goes on whatever it did; and `||` before its pipeline skips
    it when what came first succeeded. `&&` after it carries its failure to the end, past
    every pipeline the failure skips, and `;` before it or after the last command joins
    nothing it depends on.
    """
    links = _linked(line)
    at = next((at for at, (words, _) in enumerate(links) if _unwrap(list(words)) == argv), None)
    if at is None:
        return None
    joints = [joint for _, joint in links]
    if joints[at] in _PIPES:
        return joints[at]
    for joint in joints[at:-1]:
        if joint not in ("&&", *_PIPES):
            return joint
    if joints[-1] == "&":
        return "&"
    before = next((joint for joint in reversed(joints[:at]) if joint not in _PIPES), "")
    return before if before == "||" else ""


def hidden(line: str, program: str, *subcommand: str) -> bool:
    """Does `line` run `program` with `subcommand` from somewhere `runs` does not report?

    `runs` reads the first word of each command, so `gh pr merge` in a loop, a condition or a
    group, behind `!`, handed to `xargs`, `sudo` or `exec`, in a string `sh -c`, `eval` or
    `ssh` runs, in a document a shell reads as its script, or in a substitution bash expands,
    `"$(…)"` included, was no merge at all to the gate that judges merges, and `for n in 1 2;
    do gh pr merge $n; done` went through on nobody's word. Here a word that is not the program
    in front of it is no cover, every line the line runs (`lines_inside`) is read as a line, and
    a reader's arguments are data, as everywhere else.
    """
    wanted = [program, *subcommand]
    # A line not read whole (decision 0139), past `MAX_DEPTH` among them, is read as running it
    # wherever its words stand in it.
    if not parse(line).complete and _words(wanted).search(line):
        return True
    return _hidden(line, wanted, 0, set())


def _hidden(line: str, wanted: list[str], depth: int, seen: set[str]) -> bool:
    """`hidden` for a line `depth` lines inside the one asked about. `seen`: the lines already
    read for this question, each read once: `eval $(eval …)` hands on the same line two ways at
    every level, and read each time that was 2^n."""
    if depth > MAX_DEPTH:
        return True
    if any(_runs_behind_a_word(command, wanted) for command in parse(line).commands):
        return True
    inner = [one for one in lines_inside(line) if one not in seen]
    seen.update(inner)
    return any(_runs_text(one, wanted, depth + 1, seen) for one in inner)


def _runs_behind_a_word(command: Command, wanted: list[str]) -> bool:
    """Does `command` run `wanted` after a word of its own that is no cover: `xargs`, `sudo`,
    `exec`, `!`, a loop's `do`?"""
    argv = unwrapped(command.argv(), through_cover=False)
    names = [program_name(word) for word in argv]
    return bool(names) and not only_reads(argv) and \
        any(_begins(names[at:], wanted) for at in range(1, len(names)))


def _begins(names: list[str], wanted: list[str]) -> bool:
    """Do these words open with `wanted`, read past the options `gh` takes in front?"""
    if not names or names[0] != wanted[0]:
        return False
    names = _subcommand_first(names) if names[0] == "gh" else names
    return names[:len(wanted)] == wanted


def _runs_text(text: str, wanted: list[str], depth: int, seen: set[str]) -> bool:
    """Does `text`, run as a shell line, run `wanted`? Matched as words where bash would not
    read it, which errs towards seeing the command."""
    read = parse(text)
    if not read.complete and _words(wanted).search(text):
        return True
    return any(_begins([program_name(word) for word in _unwrap(command.argv())], wanted)
               for command in read.commands) or _hidden(text, wanted, depth, seen)


def lines_inside(line: str) -> list[str]:
    """Every command line `line` runs as a line of its own: what each substitution, process
    substitution and expanded document runs, each argument a shell, `eval`, `ssh` or their like
    runs as a string, and the text a script runner reads on its input, from a heredoc, a
    here-string or an `echo` piped to it (`bash <<'EOF'`, `cat <<'EOF' | sh`, `echo … | bash`).
    Of a substitution handed to a script runner, what it prints: `bash -c "$(cat <<'EOF' … EOF)"`
    runs the document."""
    read = parse(line)
    return [inner for at in range(len(read.commands)) for inner in lines_run_by(read, at)]


def lines_run_by(read: Line, at: int) -> list[str]:
    """The command lines command `at` of `read` runs as lines of their own (`lines_inside`),
    each once."""
    command = read.commands[at]
    out = command.nested() + _run_as_strings(command)
    if _a_shell_reads(read.commands, at):
        out += _written_for(command)
    return list(dict.fromkeys(out))


def _run_as_strings(command: Command) -> list[str]:
    """What a script runner (`bash -c`, `eval`, `ssh`) runs of its words, each a line of its
    own, and what its substitutions print. A word that is one substitution and nothing else
    runs what it prints, and the line it runs is in `Command.nested` already: read again as a
    line of its own, `eval $(eval $(…))` handed every level on twice, and a reader that reads
    each line it is handed took 2^n."""
    argv = _unwrap(command.argv())
    name = program_name(argv[0]) if argv else ""
    if name not in _SCRIPT_RUNNERS:
        return []
    whole = {f"$({inner})" for word in command.words for inner in word.nested}
    joined = " ".join(argv[1:])
    run = [*argv[1:], joined] if name in ("eval", "watch") else argv[1:]
    printed = [line for word in command.words for inner in word.nested
               for line in _printed_by(inner)]
    return [line for line in run if line not in whole] + printed


def _written_for(command: Command) -> list[str]:
    """The text a command hands on for the next to read: its documents, its here-strings, and
    what an `echo` or a `printf` prints."""
    written = [found.document.body for found in command.redirections if found.document]
    written += [found.target.value for found in command.redirections
                if found.operator == "<<<" and found.target]
    argv = _unwrap(command.argv())
    if argv and program_name(argv[0]) in ("echo", "printf"):
        written.append(" ".join(argv[1:]))
    return written


def _printed_by(line: str) -> list[str]:
    """What `line` prints that a reader of its output may run: an `echo`'s or a `printf`'s words,
    and the documents and here-strings `cat` prints."""
    out: list[str] = []
    for command in parse(line).commands:
        argv = _unwrap(command.argv())
        if argv and program_name(argv[0]) in ("echo", "printf", "cat"):
            out += _written_for(command)
    return out


def _a_shell_reads(commands_: list[Command], at: int) -> bool:
    """Is command `at` a script runner, or does its output reach one through pipes? Walked from
    `at`, not from a copy of the rest: asked of each command, a copy made 10,000 commands
    quadratic."""
    for index in range(at, len(commands_)):
        command = commands_[index]
        argv = _unwrap(command.argv())
        names = [program_name(word) for word in argv]
        if names and not only_reads(argv) and any(name in _SCRIPT_RUNNERS for name in names):
            return True
        if command.joint not in _PIPES:
            return False
    return False


def _words(wanted: list[str]) -> re.Pattern[str]:
    return re.compile(r"\b" + r"\s+".join(map(re.escape, wanted)) + r"\b")


# Text a quote keeps from running on the line that holds it: a single-quoted span, and a
# double-quoted one with no `$(` or backtick in it. An escape is matched first and kept, so
# `\'` opens no span: `echo \'; gh pr merge 1; \'` runs the merge.
_INERT = re.compile(
    r"""(?P<escape>\\.)|'[^']*'|"(?:[^"\\$`]|\\.|\$(?!\())*\"""", re.S)

# Programs that can run text handed to them as one string: the script runners `hidden` reads,
# plus the ones it does not, whose string is code all the same (`xargs sh`, `find -exec`,
# `python3 -c "os.system('…')"`). On a line naming one, a quoted span may be the command.
_RUNS_A_STRING = re.compile(
    r"(?<![\w.-])(?:" + "|".join(sorted(_SCRIPT_RUNNERS | {
        "xargs", "parallel", "sudo", "doas", "env", "find", "tmux", "screen", "nohup",
        "python", "python3", "node", "perl", "ruby", "php", "deno", "bun", "osascript",
        "pwsh", "powershell", "awk", "gawk", "mawk", "nawk", "busybox", "source"}))
    + r"|python\d(?:\.\d+)?)(?![\w.-])")


def outside_quotes(line: str) -> str:
    """`line` with the text its quoting keeps from running blanked out, for a gate that falls
    back to matching words because `commands` cannot read the line.

    That fallback matched the whole line, so `grep 'gh pr merge' $(git ls-files)` and
    `grep -n '…\\|gh pr merge\\|…' <(…)` were refused as merges: the substitution made the line
    unreadable, and the pattern being searched for was read as the command (#367). Quoting is
    what tells the two apart, as it is in `commands`.

    Unchanged wherever a program on the line can run a string (`runs_a_string`): there the
    quoted span may be exactly the merge, and the old reading is the safe one. The line is read
    whole, never command by command: read per command, `echo '…' | while read c; do sh -c
    "$c"; done` and `x=$(…); sh -c "$x"` merged unread, the runner standing in another command.
    """
    if runs_a_string(line):
        return line
    return _INERT.sub(_as_bash_reads_it, line)


def _as_bash_reads_it(found: re.Match[str]) -> str:
    """One quoted span or escape of a line no program runs strings on, as the words bash hands
    on: a span holding no whitespace is part of the word it stands in (`gh 'pr' merge` is
    `gh pr merge`, `g\\h` is `gh`), and one that holds some is one argument, a pattern
    being searched for, blanked. Blanked whole, `gh 'pr' merge 7 $(true)` merged unread (#384)."""
    text = found.group(0)
    if found.group("escape"):
        return "_" if text[1:].isspace() else text[1:]
    inner = text[1:-1]
    return inner if inner and not any(char.isspace() for char in inner) else " " * len(text)


# `awk` in the one shape whose program is plainly its first quoted word: options only `-F` with
# an unquoted separator, then the program single-quoted. Any other option (`-v`, `-f`, a quoted
# `-F ':'`) or an unquoted program reads as one that may run a string.
_AWK_PROGRAM = re.compile(
    r"(?<![\w.-])g?awk(?:\s+-F[^\s'\"\\]+|\s+-F\s+[^\s'\"\\-][^\s'\"\\]*)*\s+'(?P<program>[^']*)'")
# What makes an awk program run a command: `system(…)`, or a pipe to or from one.
_AWK_RUNS = re.compile(r"system\s*\(|\|")
_FIND_RUNS = re.compile(r"(?<![\w-])-(?:exec|execdir|ok|okdir)(?![\w-])")
# `.` where a command starts, which is `source`: `. <(echo …)` runs what it is handed (#384).
_DOT_SOURCES = re.compile(r"(?:^|[;&|(\n])\s*\.\s")


def runs_a_string(line: str) -> bool:
    """Does a program on this line run a string it is handed (`_RUNS_A_STRING`), its name
    quoted or not? Two are spared where they plainly run none: `awk` in its plain shape
    (`_AWK_PROGRAM`) with no `system` or pipe in its program, and `find` with no `-exec` or
    `-ok` on the line, read with quotes and backslashes taken out. `env` is never spared: what it
    starts may be any interpreter, one this list does not name among them (review of 2.20.0)."""
    if _DOT_SOURCES.search(line):
        return True
    for found in _RUNS_A_STRING.finditer(line):
        name = found.group()
        if name in ("awk", "gawk") and _awk_runs_none(line, found.start()):
            continue
        if name == "find" and not _FIND_RUNS.search(re.sub(r"[\\'\"]", "", line)):
            continue
        return True
    return False


def _awk_runs_none(line: str, at: int) -> bool:
    written = _AWK_PROGRAM.match(line, at)
    return written is not None and not _AWK_RUNS.search(written["program"])

def unquoted(text: str) -> str:
    """`text` after bash's quote removal: quotes go, a backslash outside single quotes takes the
    character after it as written (inside double quotes only before a dollar, a backquote, a
    double quote, a backslash or a newline)."""
    out, quoted, at = [], "", 0
    while at < len(text):
        char = text[at]
        if char == "\\" and quoted != "'":
            # A backslash that ends the text escapes nothing, and quote removal takes it.
            out.append(_escaped(quoted, text[at + 1]) if at + 1 < len(text) else "")
            at += 2
            continue
        if char in "'\"" and quoted in ("", char):
            quoted = "" if quoted else char
        else:
            out.append(char)
        at += 1
    return "".join(out)


def _escaped(quoted: str, following: str) -> str:
    """What a backslash before `following` leaves after quote removal."""
    if following == "\n":
        return ""
    if quoted == '"' and following not in '$`"\\':
        return "\\" + following
    return following


# sed's and awk's own grammar of the script they are handed (card 0045): what makes one write a
# file or run a command is read off the script, not off a name list or a character anywhere in
# it. `sed -n 1,60p …` reads; `sed 's/x/y/w out'`, `sed e` and `sed '1w out'` do not, and `awk
# '$1 > 5'` compares where `awk '{print > "f"}'` writes.

def sed_script_acts(script: str) -> bool:
    """Does this sed script (GNU sed's grammar) write a file or run a command: a `w`, `W` or `e`
    command, or an `s` with the `w` or `e` flag? A command this does not know answers yes."""
    at = 0
    while at < len(script):
        following = _sed_step(script, at)
        if following is None:
            return True
        at = following
    return False


# What stands alone in a sed script: separators, a block, negation, a line address, and the
# commands that take no argument.
_SED_ALONE = frozenset(" \t\n;{}!,$+~0123456789=dDgGhHnNpPxzLlqQ")


def _sed_step(script: str, at: int) -> int | None:
    """Where the piece of a sed script after the one at `at` starts; None for a piece that writes
    or runs (`w`, `W`, `e`, `s///w`, `s///e`) or one sed's grammar does not have."""
    char = script[at]
    if char in _SED_ALONE:
        return at + 1
    if char == "#":
        return _sed_line_end(script, at)
    if char in "/\\":
        return _sed_past_regex(script, at)
    if char in "aic:rRbtTvF":
        return _sed_line_end(script, at + 1)
    if char == "y":
        return _sed_past_parts(script, at + 1, 2)
    if char != "s":
        return None
    at = _sed_past_parts(script, at + 1, 2)
    while at < len(script) and script[at] in "gpiImM0123456789":
        at += 1
    return None if script[at:at + 1] in ("w", "e") else at


def _sed_line_end(script: str, at: int) -> int:
    """Where an argument running to the end of its line ends (`a`, `r`, a label, a comment)."""
    newline = script.find("\n", at)
    return len(script) if newline < 0 else newline


def _sed_past_regex(script: str, at: int) -> int:
    """Past an address regex: `/re/` or `\\cREc`, and its `I`/`M` flags."""
    if script[at] == "\\":
        at += 1
    at = _sed_past_parts(script, at, 1)
    while at < len(script) and script[at] in "IM":
        at += 1
    return at


def _sed_past_parts(script: str, at: int, count: int) -> int:
    """`at` stands on a delimiter: just past the `count`th one after it not escaped."""
    if at >= len(script):
        return at
    delimiter, at = script[at], at + 1
    for _ in range(count):
        while at < len(script) and script[at] != delimiter:
            at += 2 if script[at] == "\\" else 1
        at += 1
    return at


_AWK_STRING = re.compile(r'"(?:\\.|[^"\\])*"')
_AWK_REGEX = re.compile(r"(?:(?<=[(,~!&|{};\n])|^)\s*/(?:\\.|[^/\\\n])*/")


def awk_program_acts(program: str) -> bool:
    """Does this awk program write a file or run a command: `system(…)`, a pipe (`print | "cmd"`,
    `"cmd" | getline`), or a `>` / `>>` that redirects a `print` or `printf` (outside parentheses,
    where it compares)? Strings and regex literals are text."""
    code = _AWK_REGEX.sub(" //", _AWK_STRING.sub('""', program))
    if re.search(r"\bsystem\s*\(", code) or re.search(r"(?<!\|)\|(?!\|)", code):
        return True
    for statement in re.finditer(r"\bprintf?\b([^;\n}]*)", code):
        depth = 0
        for char in statement.group(1):
            depth += {"(": 1, ")": -1}.get(char, 0)
            if char == ">" and depth <= 0:
                return True
    return False
