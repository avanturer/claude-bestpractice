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
from typing import Iterator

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

    def spellings(self, budget: list[int] | None = None) -> list[str]:
        """The arguments bash makes of this word by brace expansion and quote removal."""
        return brace_expanded(self.text, unquote=True, budget=budget)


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
        return list(_expansions_in(self.body)) if self.expands else []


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
    """A simple command: its words, its redirections, the operator after it ("" for none), and its
    tokens as `segments` hands them on, redirections in place."""

    __slots__ = ("words", "redirections", "joint", "tokens")

    def __init__(self) -> None:
        self.words: list[Word] = []
        self.redirections: list[Redirection] = []
        self.joint = ""
        self.tokens: list[str] = []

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
_DESCRIPTOR = re.compile(r"\d+|\{[A-Za-z_][A-Za-z0-9_]*\}")
# Past this many nested substitutions a line is read as bash might run anything in it.
_MAX_DEPTH = 64


class _TooDeep(Exception):
    pass


@functools.lru_cache(maxsize=16)
def parse(line: str) -> Line:
    """`line` read as bash reads it. Never raises: what bash would reject is `complete = False`."""
    read = Line()
    reader = _Reader(line or "", read)
    try:
        reader.commands(0, closing=False, depth=0)
    except _TooDeep:
        read.complete = False
    read.documents.sort(key=lambda document: document.opened)
    return read


class _Reader:
    def __init__(self, text: str, into: Line, documents: list | None = None) -> None:
        self.text, self.into = text, into
        self.descriptor = ""
        self.after = 0
        # Every document of the line, a substitution's among them: they stand in the same text.
        self.found = into.documents if documents is None else documents

    def broken(self) -> None:
        self.into.complete = False

    # -- commands ------------------------------------------------------------------------------

    def commands(self, at: int, closing: bool, depth: int) -> int:
        """Read commands from `at`; inside a substitution (`closing`) up to the `)` that closes it,
        returned. Commands are recorded only at the top: a substitution's are read again as a
        line of their own by whoever asks for it."""
        if depth > _MAX_DEPTH:
            raise _TooDeep
        text, top = self.text, not closing
        command, pending = Command(), []
        owed = closed = False
        parens = cases = 0
        while at < len(text):
            char = text[at]
            if text.startswith("\\\n", at):
                at += 2
            elif char in " \t":
                at += 1
            elif char == "#":
                end = text.find("\n", at)
                end = len(text) if end < 0 else end
                if top:
                    self.into.comments.append((at, end))
                at = end
            elif char == "\n":
                at += 1
                if command.tokens:
                    self.end(command, ";", top)
                    command, owed = Command(), False
                at = self.documents(at, pending, closing)
                pending = []
            elif closing and char == ")" and parens == 0 and cases == 0:
                if owed or (pending and not command.tokens):
                    self.broken()
                if command.tokens:
                    self.end(command, "", top)
                return at
            elif char in "<>" and text[at + 1:at + 2] == "(":
                at = self.word(at, command, depth)
                owed = False
            else:
                operator = next((op for op in _OPERATORS if text.startswith(op, at)), "")
                if not operator:
                    at = self.word(at, command, depth)
                    owed = False
                    if len(command.words) == 1 and not command.redirections:
                        cases += {"case": 1, "esac": -1}.get(command.words[0].value, 0)
                        cases = max(cases, 0)
                elif operator in _REDIRECTING:
                    at = self.redirection(at, operator, command, pending, depth)
                else:
                    at += len(operator)
                    if operator in ("(", ")", ";;", ";&", ";;&"):
                        # A group, a subshell or a `case` branch: its commands are read, and
                        # `segments` declines the line.
                        self.into.modelled = False
                        parens += {"(": 1, ")": -1}.get(operator, 0)
                        if parens < 0 and not cases:
                            self.broken()
                        parens = max(parens, 0)
                        if command.tokens:
                            command = self.end(command, operator, top)
                        owed, closed = False, operator == ")"
                        continue
                    if command.tokens:
                        self.end(command, operator, top)
                        command = Command()
                    elif closed and top and self.into.commands:
                        # `( a ) | b`, `( a ); b`: the operator after a group joins the group.
                        self.into.commands[-1].joint = operator
                    elif not closed:
                        self.broken()
                    owed, closed = operator in _NEEDS_A_FOLLOWER, False
        if closing:
            self.broken()
        if owed:
            self.broken()
        if command.tokens:
            self.end(command, "", top)
        self.documents(at, pending, closing)
        return at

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
        flags = {"quoted": False, "expands": False}
        start = at
        if text.startswith("~", at):
            flags["expands"] = True
        while at < len(text):
            char = text[at]
            if char == "\\":
                if text.startswith("\n", at + 1):
                    at += 2
                    continue
                if at + 1 >= len(text):
                    typed.append("\\")
                    value.append("\\")
                    at += 1
                    continue
                typed.append(text[at:at + 2])
                value.append(text[at + 1])
                flags["quoted"] = True
                at += 2
            elif char in "<>" and at == start and text[at + 1:at + 2] == "(":
                self.into.modelled = False
                at = self.substitution(at + 2, typed, value, nested, depth, opened=char + "(")
                flags["expands"] = True
            elif char in _ENDS_A_WORD:
                break
            elif char == "'":
                end = text.find("'", at + 1)
                if end < 0:
                    self.broken()
                    end = len(text)
                typed.append(text[at:end + 1])
                value.append(text[at + 1:end])
                flags["quoted"] = True
                at = end + 1
            elif char == '"':
                at = self.double(at + 1, typed, value, nested, depth, flags)
                flags["quoted"] = True
            elif char == "$" and text.startswith("'", at + 1):
                end, decoded = _ansi_quote(text, at + 2)
                if end > len(text):
                    self.broken()
                typed.append(_single_quoted(decoded))
                value.append(decoded)
                flags["quoted"] = True
                at = end
            elif char == "$" and text.startswith('"', at + 1):
                at = self.double(at + 2, typed, value, nested, depth, flags)
                flags["quoted"] = True
            elif char in "$\x60":
                if not self.dollar(at, typed, value, nested, depth, flags):
                    typed.append(char)
                    value.append(char)
                    at += 1
                else:
                    if char == "`" or text.startswith("$(", at):
                        self.into.modelled = False
                    at = self.after
            else:
                run = _PLAIN_RUN.match(text, at)
                piece = run.group() if run else char
                if "=~" in piece or ":~" in piece:
                    flags["expands"] = True
                typed.append(piece)
                value.append(piece)
                at += len(piece)
        return Word("".join(typed), "".join(value), flags["quoted"], flags["expands"],
                    tuple(nested)), at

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
            elif char in "$\x60" and self.dollar(at, typed, value, nested, depth, flags):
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
               flags: dict) -> bool:
        """Read an expansion at `at` (`$(…)`, `$((…))`, a backquote, `${…}`, `$name`) into the
        word, its end in `self.after`; False where the `$` is a character."""
        text = self.text
        if text[at] == "\x60":
            end, body = _backquoted(text, at + 1)
            if end > len(text):
                self.broken()
            nested.append(body)
            piece = text[at:end]
        elif text.startswith("$((", at) and _arithmetic_end(text, at + 3) is not None:
            end = _arithmetic_end(text, at + 3)
            nested.extend(_expansions_in(text[at + 3:end - 2]))
            piece = text[at:end]
        elif text.startswith("$(", at):
            inner = []
            end = self.substitution(at + 2, inner, [], nested, depth, opened="$(")
            piece = "".join(inner)
        elif text.startswith("${", at):
            end = _braced_end(text, at + 2)
            if end > len(text):
                self.broken()
            nested.extend(_expansions_in(text[at + 2:end - 1], braced=True))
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
        inner = _Reader(self.text, Line(), self.found)
        end = inner.commands(at, closing=True, depth=depth + 1)
        if not inner.into.complete or end >= len(self.text):
            self.broken()
        nested.append(self.text[at:end])
        piece = opened + self.text[at:end + 1]
        typed.append(piece)
        value.append(piece)
        return min(end + 1, len(self.text))

    # -- redirections and documents ------------------------------------------------------------

    def redirection(self, at: int, operator: str, command: Command, pending: list,
                    depth: int) -> int:
        text = self.text
        descriptor, self.descriptor = self.descriptor, ""
        opened = at
        at += len(operator)
        while at < len(text) and (text[at] in " \t" or text.startswith("\\\n", at)):
            at += 2 if text[at] == "\\" else 1
        if at >= len(text) or text[at] in _ENDS_A_WORD:
            self.broken()
            target = None
        else:
            target, at = self.read_word(at, depth)
        redirection = Redirection(descriptor, operator, target)
        command.redirections.append(redirection)
        if descriptor:
            command.tokens.append(_Descriptor(descriptor))
        command.tokens.append(operator)
        if target is not None:
            command.tokens.append(_Quoted(target.value) if target.quoted else target.value)
        if operator in ("<<", "<<-") and target is not None:
            pending.append((redirection, opened, at))
        return at

    def documents(self, at: int, pending: list, closing: bool) -> int:
        """Read the document of each heredoc in `pending`, from `at`; where the line goes on."""
        text = self.text
        for redirection, opened, closed in pending:
            delimiter = redirection.target
            expands = not delimiter.quoted
            tabs = redirection.operator == "<<-"
            start = at
            end = after = len(text)
            line_at = at
            while line_at < len(text):
                newline = text.find("\n", line_at)
                stop = len(text) if newline < 0 else newline
                logical = text[line_at:stop]
                # In a document bash expands, a backslash-newline joins the next line on.
                while expands and _ends_escaped(text, stop) and stop < len(text):
                    newline = text.find("\n", stop + 1)
                    stop = len(text) if newline < 0 else newline
                    logical = text[line_at:stop]
                compared = logical.lstrip("\t") if tabs else logical
                if compared == delimiter.value:
                    end, after = line_at, min(stop + 1, len(text))
                    break
                if closing and compared.startswith(delimiter.value) and \
                        compared[len(delimiter.value):].lstrip(" \t").startswith(")"):
                    end = line_at
                    after = line_at + logical.index(delimiter.value) + len(delimiter.value)
                    break
                line_at = stop + 1
            document = Document(text[opened:closed], text[start:end], expands, opened, closed,
                                start, after)
            redirection.document = document
            self.found.append(document)
            at = after
        return at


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


def _braced_end(text: str, at: int) -> int:
    """Just past the `}` that closes a `${` whose text starts at `at`: quotes, escapes and nested
    expansions are not its braces."""
    depth = 1
    while at < len(text):
        char = text[at]
        if char == "\\":
            at += 2
        elif char == "'":
            end = text.find("'", at + 1)
            at = len(text) if end < 0 else end + 1
        elif char == '"':
            at = _past_double(text, at + 1)
        elif char == "\x60":
            at = _backquoted(text, at + 1)[0]
        elif text.startswith("$(", at):
            at = _Reader(text, Line()).commands(at + 2, closing=True, depth=1) + 1
        elif text.startswith("${", at):
            depth += 1
            at += 2
        elif char == "}":
            depth -= 1
            at += 1
            if not depth:
                return at
        else:
            at += 1
    return len(text) + 1


def _past_double(text: str, at: int) -> int:
    reader = _Reader(text, Line())
    return reader.double(at, [], [], [], 1, {"quoted": True, "expands": False})


def _arithmetic_end(text: str, at: int) -> int | None:
    """Just past the `))` closing `$((` whose text starts at `at`, or None where the parentheses
    do not close as arithmetic, which bash then reads as a substitution of a subshell."""
    depth = 0
    while at < len(text):
        char = text[at]
        if char == "\\":
            at += 2
            continue
        if char in "'\"":
            return None
        if char == "`":
            at = _backquoted(text, at + 1)[0]
            continue
        if text.startswith("${", at):
            at = _braced_end(text, at + 2)
            continue
        if text.startswith("$(", at) and not text.startswith("$((", at):
            at = _Reader(text, Line()).commands(at + 2, closing=True, depth=1) + 1
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            if not depth:
                return at + 2 if text.startswith("))", at) else None
            depth -= 1
        at += 1
    return None


def _expansions_in(text: str, braced: bool = False) -> Iterator[str]:
    """The command lines bash runs when it expands `text` as it expands a heredoc's document (or,
    `braced`, the inside of `${…}`): each `$(…)`, `$((…))` holding one, and backquote, nested."""
    reader = _Reader(text, Line())
    at = 0
    while at < len(text):
        char = text[at]
        if char == "\\":
            at += 2
        elif braced and char == "'":
            end = text.find("'", at + 1)
            at = len(text) if end < 0 else end + 1
        elif char in "$\x60":
            nested: list[str] = []
            if reader.dollar(at, [], [], nested, 1, {"quoted": False, "expands": False}):
                yield from nested
                at = reader.after
            else:
                at += 1
        else:
            at += 1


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

    Bounded rather than recursive: a line wrapping a wrapper eight deep is not a shape any
    real command takes, and an unbounded walk over attacker-supplied argv is a loop.
    """
    for _ in range(8):
        if not argv:
            return []
        name = argv[0].rsplit("/", 1)[-1]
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


def runs(line: str, program: str, *subcommand: str) -> list[list[str]]:
    """Every command in `line` that runs `program` with `subcommand` as its first words.

    The program is compared on its basename, so `/usr/bin/gh` and `gh` are the same call.
    """
    found: list[list[str]] = []
    for argv in commands(line):
        name = argv[0].rsplit("/", 1)[-1]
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
# What follows a bare `--`, and whatever a script runner passes on, is read by a program this
# cannot see: `tox -e py -- --basetemp=src` is pytest's door opened through tox. So those
# words are held to every long door above, whoever's it was.
BLIND = tuple(sorted({door for doors in DOORS.values() for door in doors
                       if door.startswith("--")}))


def opens_a_door(name: str, args: list[str], blind: bool = False) -> bool:
    """Does a word of `args` make the program `name` run, delete or write something (`DOORS`)?
    `blind`: the program passes its words on to one this cannot see, held to every long door."""
    doors = BLIND if blind else DOORS.get(name, ())
    for index, token in enumerate(args):
        if token == "--":
            return any(is_door(word, BLIND) for word in args[index + 1:])
        if is_door(token, doors):
            return True
    return False


def is_door(token: str, doors: tuple[str, ...]) -> bool:
    """Is this one word one of these doors, in any spelling its program accepts?"""
    if not token.startswith("-"):
        return token in doors
    names = [door.lstrip("-") for door in doors if door.startswith("-")]
    given = token.lstrip("-").partition("=")[0]
    if token.startswith("--"):
        return bool(given) and any(len(name) > 1 and name.startswith(given) for name in names)
    # `-exec` is one option to go; `-Otouch` is `-O touch` to git.
    return given in names or any(len(name) == 1 and name in token for name in names)


def only_reads(argv: list[str]) -> bool:
    """Does this command, its program first, only read: a program of `READ_ONLY`, or `git` with a
    subcommand of `GIT_READS`, with no door of its own opened?"""
    if not argv:
        return False
    name = argv[0].rsplit("/", 1)[-1]
    args = without_redirections(argv[1:])
    if name == "git":
        from .gitpolicy import split_git

        return split_git(argv)[1] in GIT_READS and not opens_a_door(name, args)
    return name in READ_ONLY and not opens_a_door(name, args)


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
    try:
        return _hidden(line, [program, *subcommand], 0)
    except RecursionError:
        # Nested past what a stack can follow: read as running it, never as running nothing.
        return True


def _hidden(line: str, wanted: list[str], depth: int) -> bool:
    if depth > _MAX_DEPTH:
        return True
    for command in parse(line).commands:
        argv = unwrapped(command.argv(), through_cover=False)
        names = [word.rsplit("/", 1)[-1] for word in argv]
        if names and not only_reads(argv) and \
                any(_begins(names[at:], wanted) for at in range(1, len(names))):
            return True
    return any(_runs_text(inner, wanted, depth + 1) for inner in lines_inside(line))


def _begins(names: list[str], wanted: list[str]) -> bool:
    """Do these words open with `wanted`, read past the options `gh` takes in front?"""
    if not names or names[0] != wanted[0]:
        return False
    names = _subcommand_first(names) if names[0] == "gh" else names
    return names[:len(wanted)] == wanted


def _runs_text(text: str, wanted: list[str], depth: int) -> bool:
    """Does `text`, run as a shell line, run `wanted`? Matched as words where bash would not
    read it, which errs towards seeing the command."""
    read = parse(text)
    if not read.complete and _words(wanted).search(text):
        return True
    return any(_begins([word.rsplit("/", 1)[-1] for word in _unwrap(command.argv())], wanted)
               for command in read.commands) or _hidden(text, wanted, depth)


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
    """The command lines command `at` of `read` runs as lines of their own (`lines_inside`)."""
    command = read.commands[at]
    out = command.nested()
    argv = _unwrap(command.argv())
    name = argv[0].rsplit("/", 1)[-1] if argv else ""
    if name in _SCRIPT_RUNNERS:
        out += argv[1:]
        out += [" ".join(argv[1:])] if name in ("eval", "watch") else []
        out += [printed for word in command.words for inner in word.nested
                for printed in _printed_by(inner)]
    if _a_shell_reads(read.commands, at):
        out += _written_for(command)
    return out


# The shells whose `-c` takes the line they run as a word.
_SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "ash", "mksh", "yash", "busybox"})


def code_words(argv: list[str]) -> list[int]:
    """Where in `argv`, a command with its wrappers stripped, the words are a line its program runs
    rather than arguments it is handed: a shell's `-c` string (`-c`, `-lc`, `-ec`, its first word
    that is no option), every word of `eval` and `watch`, and `su`'s `-c`."""
    name = argv[0].rsplit("/", 1)[-1] if argv else ""
    if name in ("eval", "watch"):
        return list(range(1, len(argv)))
    if name not in _SHELLS and name != "su":
        return []
    for at, word in enumerate(argv[1:], start=1):
        if word == "--" or (name != "su" and not word.startswith(("-", "+"))):
            return []
        if word in ("-c", "--command") or (name != "su" and _RUNS_ITS_STRING.fullmatch(word)):
            return next(([later] for later in range(at + 1, len(argv))
                         if not argv[later].startswith(("-", "+"))), [])
    return []


_RUNS_ITS_STRING = re.compile(r"-[A-Za-z]*c[A-Za-z]*")


def _written_for(command: Command) -> list[str]:
    """The text a command hands on for the next to read: its documents, its here-strings, and
    what an `echo` or a `printf` prints."""
    written = [found.document.body for found in command.redirections if found.document]
    written += [found.target.value for found in command.redirections
                if found.operator == "<<<" and found.target]
    argv = _unwrap(command.argv())
    if argv and argv[0].rsplit("/", 1)[-1] in ("echo", "printf"):
        written.append(" ".join(argv[1:]))
    return written


def _printed_by(line: str) -> list[str]:
    """What `line` prints that a reader of its output may run: an `echo`'s or a `printf`'s words,
    and the documents and here-strings `cat` prints."""
    out: list[str] = []
    for command in parse(line).commands:
        argv = _unwrap(command.argv())
        if argv and argv[0].rsplit("/", 1)[-1] in ("echo", "printf", "cat"):
            out += _written_for(command)
    return out


def _a_shell_reads(commands_: list[Command], at: int) -> bool:
    """Is command `at` a script runner, or does its output reach one through pipes?"""
    for command in commands_[at:]:
        argv = _unwrap(command.argv())
        names = [word.rsplit("/", 1)[-1] for word in argv]
        if names and not only_reads(argv) and any(name in _SCRIPT_RUNNERS for name in names):
            return True
        if command.joint not in _PIPES:
            return False
    return False


def substitutions(text: str, quoting: bool = True) -> list[str]:
    """The command each outermost `$(…)` or backquote substitution in `text` runs; with
    `quoting` False, as bash expands a heredoc's document, where a quote is a character."""
    if not quoting:
        return list(_expansions_in(text))
    return [inner for command in parse(text).commands for inner in command.nested()]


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

# How many spellings one word may be expanded to; past it, the word is returned as written.
_MAX_EXPANSIONS = 64
# Work one word may cost the brace reader before it answers as bash might expand anything: bash's
# own reader is quadratic in unmatched braces, and a hook has 15 seconds.
_BRACE_BUDGET = 2_000_000
_BLANK = " \t\n"


class _OverBudget(Exception):
    pass


def brace_expanded(word: str, unquote: bool = False, budget: list[int] | None = None) -> list[str]:
    """The words bash makes of `word` by brace expansion, or `word` alone where it makes none.

    Read as bash reads it (`_brace_parts`): quotes, backslashes, `$(…)` and `${…}` are not
    braces, a list closes at the first `}` after a comma at its level, a sequence `{x..y[..n]}`
    spells numbers or letters. With `unquote`, each word comes back after quote removal, as the
    command receives it. Past `_MAX_EXPANSIONS` spellings, or past the reader's budget, `word`
    comes back alone as written, and `still_expands` says so: a caller reads it as a pattern.
    A spelling left empty is no word, as bash drops an unquoted empty one: `{,x}` is `x`.
    `budget`, shared by every word of one line, bounds the line's cost, not each word's."""
    try:
        spelled = _spellings(word, [0] if budget is None else budget)
    except _OverBudget:
        spelled = None
    if spelled is None:
        return [word]
    spelled = [each for each in spelled if each] if word else spelled
    return [unquoted(each) for each in spelled] if unquote else spelled


def still_expands(word: str, budget: list[int] | None = None) -> bool:
    """Whether bash would expand a brace in `word` (one `brace_expanded` left as written)."""
    try:
        return any(not isinstance(part, str)
                   for part in _brace_parts(word, [0] if budget is None else budget))
    except _OverBudget:
        return True


def can_spell(word: str, needle: str, budget: list[int] | None = None) -> bool:
    """Whether some word bash makes of `word` by brace expansion, after quote removal, holds
    `needle`, with no cap on spellings.

    Read off the braces' structure rather than their spellings: a KMP automaton for `needle` is
    run over the parts, a list handing each item the set of states it was reached in, the set after
    it being their union, so the work is linear in the parts however many spellings they make.
    Every rule written about the spellings past a cap was one brace short (reviewing 2.25.0); this
    one is checked against bash itself on random words (tests/test_ordinary_calls_are_not_refused.py).
    A parameter's value is not known: `${x}` is read as its own text. Past the reader's budget it
    answers yes. A word whose letters do not hold `needle` in order, and that has no `..` for a
    letter range, cannot spell it: every spelling is a subsequence of it otherwise."""
    if ".." not in word and not _in_order(needle, word):
        return False
    fail = _kmp_failure(needle)
    try:
        return len(needle) in _states_through(word, {0}, needle, fail,
                                              [0] if budget is None else budget, 0)
    except _OverBudget:
        return True


def _in_order(needle: str, word: str) -> bool:
    at = 0
    for char in word:
        if at < len(needle) and char == needle[at]:
            at += 1
    return at == len(needle)


def _states_through(text: str, states: set[int], needle: str, fail: list[int], spent: list[int],
                    depth: int) -> set[int]:
    if depth > 200:
        raise _OverBudget
    for part in _brace_parts(text, spent):
        if isinstance(part, str):
            states = {_step(state, unquoted(part), needle, fail) for state in states}
        elif part[0] == "seq":
            states = {_step(state, item, needle, fail) for state in states for item in part[1]}
        else:
            states = set().union(*(_states_through(item, states, needle, fail, spent, depth + 1)
                                   for item in part[1]))
        if len(needle) in states:
            return states
    return states


def _spellings(text: str, spent: list[int], depth: int = 0) -> list[str] | None:
    """Every spelling of `text`, quotes kept; None past `_MAX_EXPANSIONS`."""
    if depth > 200:
        raise _OverBudget
    made = [""]
    for part in _brace_parts(text, spent):
        if isinstance(part, str):
            options = [part]
        elif part[0] == "seq":
            options = part[1]
        else:
            options = []
            for item in part[1]:
                inner = _spellings(item, spent, depth + 1)
                if inner is None:
                    return None
                options += inner
        if len(made) * len(options) > _MAX_EXPANSIONS:
            return None
        made = [left + right for left in made for right in options]
    return made


def _brace_parts(text: str, spent: list[int]) -> list:
    """`text` as bash's brace expansion reads it: literal runs, `("list", [item texts])` and
    `("seq", [spelled])`, left to right, the items not yet read. As bash's `brace_expand`: the
    first `{` that has a closing `}`; its text split at the commas of its own level; no comma and
    the shape of a sequence spells it, and no comma otherwise leaves it as text."""
    parts: list = []
    start = 0
    while start < len(text):
        found = _first_brace(text, start, spent)
        if found is None:
            parts.append(text[start:])
            break
        opened, closed = found
        inner = text[opened + 1:closed]
        items = _items(inner, spent)
        sequence = _SEQUENCE.fullmatch(text, opened, closed + 1) if len(items) == 1 else None
        spelled = _spelled(*sequence.groups()) if sequence else []
        if len(items) > 1 or spelled:
            parts += [text[start:opened], ("list", items) if len(items) > 1 else ("seq", spelled)]
            # Bash reads what follows as a word of its own, from its start: a `{}` there opens
            # nothing (`x{a,b}{}c,}` is `xa{}c,}` and `xb{}c,}`).
            text, start = text[closed + 1:], 0
            continue
        else:
            # Not a list and not a sequence: bash leaves this `{` as text and reads on after it,
            # so the braces inside it still expand.
            parts.append(text[start:opened + 1])
            start = opened + 1
    return [part for part in parts if part != ""]


def _first_brace(text: str, start: int, spent: list[int]) -> tuple[int, int] | None:
    at = start
    # No `}`, or no `,` and no `..` before the last one: no list and no sequence can close.
    last = text.rfind("}")
    if last < start or ("," not in text[start:last] and ".." not in text[start:last]):
        return None
    while True:
        opened = _gobble(text, at, "{", spent)
        if opened < 0:
            return None
        closed = _gobble(text, opened + 1, "}", spent)
        if closed >= 0:
            return opened, closed
        at = opened + 1


def _items(inner: str, spent: list[int]) -> list[str]:
    items, at = [], 0
    while True:
        comma = _gobble(inner, at, ",", spent)
        if comma < 0:
            return items + [inner[at:]]
        items.append(inner[at:comma])
        at = comma + 1


def _gobble(text: str, at: int, wanted: str, spent: list[int]) -> int:
    """Where bash's `brace_gobbler` stops looking for `wanted` from `at`, -1 for nowhere:
    outside quotes, past a backslash's character, `$(…)` and `${…}` (the last raising the level
    its `}` lowers), at the level it began. A `}` ends a list only after a comma or a sequence's
    `..` at its level; a `{` between blanks, or before `}` after one, opens nothing."""
    level, commas = 0, 0
    for where, char in _structure(text, at, spent):
        if char == wanted and level == 0 and _stops(text, where, wanted, commas):
            return where
        level, commas = _counted(text, where, char, level, commas if wanted == "}" else -1)
    return -1


def _counted(text: str, where: int, char: str, level: int, commas: int) -> tuple[int, int]:
    """The level and the comma count after `char`; a count of -1 is one nobody keeps."""
    if char in ("{", "${"):
        return level + 1, commas
    if char == "}":
        return max(level - 1, 0), commas
    if level == 0 and commas >= 0 and (char == "," or (
            text.startswith("..", where) and text[where + 2:where + 3] != "}")):
        return level, commas + 1
    return level, commas


def _structure(text: str, at: int, spent: list[int]):
    """The characters of `text` from `at` that bash's brace reader acts on, with where they stand:
    none inside quotes, after a backslash, or inside `$(…)`; `${` as one."""
    while at < len(text):
        spent[0] += 1
        if spent[0] > _BRACE_BUDGET:
            raise _OverBudget
        char = text[at]
        if char == "\\":
            at += 2
        elif char in "'\"`":
            at = _past_quote(text, at)
        elif char in "$<>" and text[at + 1:at + 2] == "(":
            at = _past_parens(text, at + 1)
        elif char == "$" and text[at + 1:at + 2] == "{":
            yield at, "${"
            at += 2
        else:
            yield at, char
            at += 1


def _past_quote(text: str, opened: int) -> int:
    """Just past the quote that closes the one at `opened`; a backslash escapes inside `"` and ```."""
    quote, at = text[opened], opened + 1
    while at < len(text):
        if text[at] == "\\" and quote != "'":
            at += 2
            continue
        if text[at] == quote:
            return at + 1
        at += 1
    return len(text)


def _stops(text: str, at: int, wanted: str, commas: int) -> bool:
    if wanted == "}":
        return commas > 0
    if wanted == "{":
        before = text[at - 1] if at else " "
        after = text[at + 1:at + 2] or " "
        return not (before in _BLANK and (after in _BLANK or after == "}"))
    return True


def _past_parens(text: str, opened: int) -> int:
    """Just past the `)` that closes the `(` at `opened`, quotes respected; the end if none."""
    depth, quoted, at = 0, "", opened
    while at < len(text):
        char = text[at]
        if char == "\\" and quoted != "'":
            at += 2
            continue
        if quoted:
            quoted = "" if char == quoted else quoted
        elif char in "'\"":
            quoted = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return at + 1
        at += 1
    return len(text)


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


def _kmp_failure(needle: str) -> list[int]:
    fail = [0] * len(needle)
    k = 0
    for i in range(1, len(needle)):
        while k and needle[i] != needle[k]:
            k = fail[k - 1]
        if needle[i] == needle[k]:
            k += 1
        fail[i] = k
    return fail


def _step(state: int, text: str, needle: str, fail: list[int]) -> int:
    for char in text:
        if state == len(needle):
            return state
        while state and char != needle[state]:
            state = fail[state - 1]
        if char == needle[state]:
            state += 1
    return state


# `{1..9}`, `{a..z}`, `{10..1..3}`: bash's sequence.
_SEQUENCE = re.compile(r"\{([-+]?\d+|[A-Za-z])\.\.([-+]?\d+|[A-Za-z])(?:\.\.([-+]?\d+))?\}")


def _spelled(low: str, high: str, step: str | None) -> list[str]:
    """What `{low..high..step}` spells: numbers or letters, never one end of each (none), at most
    `_MAX_EXPANSIONS` of them: a letter range is 58 at most, and a cut numeric one holds only digits
    and `-`, which spell no letter."""
    numeric = [end.lstrip("-+").isdigit() for end in (low, high)]
    if numeric[0] != numeric[1]:
        return []
    first, last = (int(low), int(high)) if numeric[0] else (ord(low), ord(high))
    way = 1 if last >= first else -1
    span = range(first, last + way, way * (abs(int(step or 1)) or 1))[:_MAX_EXPANSIONS]
    if not numeric[0]:
        return [chr(n) for n in span]
    # Padded as bash pads: to the longer end, where either is written with a leading zero.
    width = max(len(low), len(high)) if any(_PADDED.match(end) for end in (low, high)) else 0
    return [f"{n:0{width}d}" for n in span]


_PADDED = re.compile(r"-?0\d")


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
