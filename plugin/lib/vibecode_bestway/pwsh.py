"""Where a PowerShell line writes, and the words it writes there.

Codex on Windows runs every shell call in Windows PowerShell 5.1 (measured on Codex 0.177.4): the
`command` of its `Bash` call is PowerShell, which `pre-tool`'s POSIX reading cannot see a write in.
This reads the same two things `bash_writes` does, for the same rules: the files a line writes,
removes, copies or moves onto, and the part of its text that lands in a file, for the credential scan.

Not a PowerShell interpreter. A path it cannot read (a variable, a subexpression, a provider such as
`Env:`) is a write it does not claim, as `bash_writes` does with a `$VAR` the line did not set.
The rules that read a command's own arguments (git's verbs, the trees it is pointed at, what it
stages) read the line through `as_posix`, the same words put as a POSIX shell would hand them.
"""

from __future__ import annotations

import itertools
import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import hostos, shellcmd

# A Windows path: a drive letter, or a UNC share.
_WINDOWS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")
# `Env:`, `HKCU:`, `Variable:`, `Function:`, `Cert:`: a provider, not the file system. A drive
# letter is one character.
_PROVIDER = re.compile(r"^[A-Za-z][\w.]+:")


def speaks(cwd: str, transcript_path: str) -> bool:
    """Whether a Codex shell line is PowerShell: Codex runs on Windows, which its payload shows in
    the paths it names (the rollout under `C:\\Users\\...\\.codex`, the project's directory)."""
    return hostos.windows() or any(_WINDOWS_PATH.match(str(path or ""))
                                   for path in (cwd, transcript_path))


@dataclass
class _Word:
    start: int
    end: int = 0
    raw: str = ""
    # What PowerShell hands the command, or None where it holds something only PowerShell knows.
    value: str | None = ""
    # A redirection: the operator; its file is the word after it.
    redirect: str = ""
    # Joined to the word before it by `,`: one array argument (`Remove-Item a, b`).
    joined: bool = False


@dataclass
class _Command:
    words: list[_Word] = field(default_factory=list)


@dataclass
class _Cmdlet:
    positional: tuple[str, ...]
    # Parameters naming a file the command writes, removes, or (for a move) takes away.
    targets: frozenset[str] = frozenset()
    # Parameters whose words reach the file.
    words: frozenset[str] = frozenset()
    # Where a copy or a move lands; the sources it reads (a copy) or takes away (a move).
    destination: str = ""
    sources_taken: bool = False
    renames: bool = False
    takes_values: frozenset[str] = frozenset()
    aliases: tuple[tuple[str, str], ...] = ()


_COMMON = frozenset({"filter", "include", "exclude", "credential", "stream", "encoding"})
_CONTENT = _Cmdlet(("path", "value"), frozenset({"path", "literalpath"}), frozenset({"value"}),
                   takes_values=_COMMON, aliases=(("pspath", "literalpath"), ("lp", "literalpath")))
_TO_A_FILE = _Cmdlet(("filepath", "encoding"), frozenset({"filepath", "literalpath"}),
                     frozenset({"inputobject"}), takes_values=_COMMON | {"width", "variable"},
                     aliases=(("path", "filepath"), ("pspath", "literalpath"), ("lp", "literalpath")))
_MOVES = dict(positional=("path", "destination"), destination="destination",
              takes_values=_COMMON | {"fromsession", "tosession"},
              aliases=(("pspath", "literalpath"), ("lp", "literalpath")))
_REMOVES = _Cmdlet(("path",), frozenset({"path", "literalpath"}), takes_values=_COMMON,
                   aliases=(("pspath", "literalpath"), ("lp", "literalpath")))
_CMDLETS: dict[str, _Cmdlet] = {
    "set-content": _CONTENT, "sc": _CONTENT, "add-content": _CONTENT, "ac": _CONTENT,
    "out-file": _TO_A_FILE, "tee-object": _TO_A_FILE, "tee": _TO_A_FILE,
    "clear-content": _REMOVES, "clc": _REMOVES,
    "new-item": _Cmdlet(("path",), frozenset({"path"}), frozenset({"value"}),
                        takes_values=_COMMON | {"itemtype", "name", "value"},
                        aliases=(("type", "itemtype"),)),
    "copy-item": _Cmdlet(**_MOVES), "move-item": _Cmdlet(sources_taken=True, **_MOVES),
    "remove-item": _REMOVES,
    "rename-item": _Cmdlet(("path", "newname"), frozenset({"path", "literalpath"}), renames=True,
                           takes_values=_COMMON | {"newname"},
                           aliases=(("pspath", "literalpath"), ("lp", "literalpath"))),
}
for _alias, _name in (("ni", "new-item"), ("cp", "copy-item"), ("copy", "copy-item"),
                      ("cpi", "copy-item"), ("mv", "move-item"), ("move", "move-item"),
                      ("mi", "move-item"), ("rm", "remove-item"), ("del", "remove-item"),
                      ("ri", "remove-item"), ("erase", "remove-item"), ("rd", "remove-item"),
                      ("rmdir", "remove-item"), ("rni", "rename-item"), ("ren", "rename-item")):
    _CMDLETS[_alias] = _CMDLETS[_name]
_MOVES_HERE = frozenset({"set-location", "sl", "cd", "chdir", "push-location", "pushd"})
_SWITCHES = frozenset({"force", "nonewline", "append", "recurse", "passthru", "whatif", "confirm",
                       "noclobber", "container", "asbytestream", "usetransaction"})
# Ends a bare word: PowerShell's own operators and separators.
_BREAKS = set(" \t\r\n;|&,(){}<>'\"")


def writes(command: str, cwd: Path | None,
           resolve: Callable[[Path | None, str], Path | None]) -> tuple[list[Path], str]:
    """Where a PowerShell line writes, and the part of its text that lands there, as
    `bash_writes` answers for a POSIX one: the text keeps the line's length and line breaks and
    blanks all but the pipelines that write their own words into a file."""
    out: list[Path] = []
    written = [char if char == "\n" else " " for char in command]
    here = cwd
    set_here: list[tuple[str, int, int]] = []
    for pipeline in _statements(command):
        set_here += _assignment(command, pipeline)
        for at, cmd in enumerate(pipeline):
            words = _past_the_call(cmd.words)
            name = _command_name(words)
            if name in _MOVES_HERE:
                here = _moved(here, words[1:], resolve)
                continue
            raws, carries = _what_it_names(name, words, piped=at > 0)
            for raw in raws:
                path = _placed(here, raw, resolve)
                if path is not None and path not in out:
                    out.append(path)
            if carries:
                start, end = pipeline[0].words[0].start, cmd.words[-1].end
                written[start:end] = command[start:end]
    _with_what_it_names(command, written, set_here)
    return out, "".join(written)


# `$line = ...`, `$line='...'`: a variable set by the line itself.
_ASSIGNED = re.compile(r"\$([\w:]+)\s*[+]?=(?!=)")


def _assignment(command: str, pipeline: list[_Command]) -> list[tuple[str, int, int]]:
    """The variable a statement sets, and where the statement lies; none for any other."""
    words = pipeline[0].words if len(pipeline) == 1 else []
    assigned = _ASSIGNED.match(command, words[0].start) if words else None
    return [(assigned[1], words[0].start, words[-1].end)] if assigned else []


def _with_what_it_names(command: str, written: list[str], set_here: list[tuple[str, int, int]]) -> None:
    """Each variable the line sets whose name the written words carry, its setting counted as
    written too, through a chain of them: Codex's model set the credential in `$line` and wrote
    `-Value $line` on the next line. A variable no write names stays unscanned."""
    left = list(set_here)
    while left:
        text = "".join(written)
        named = [one for one in left
                 if re.search(rf"\$(?:{re.escape(one[0])})(?![\w:])", text, re.IGNORECASE)]
        if not named:
            return
        for one in named:
            left.remove(one)
            written[one[1]:one[2]] = command[one[1]:one[2]]


def as_posix(command: str) -> str:
    """The line's commands as a POSIX shell would hand them over: each word as PowerShell hands it,
    quoted; a directory change as `cd`; statements joined by `;`, a pipeline's commands by `|`.
    A command holding a word only PowerShell knows is left out, and every redirection: what this
    cannot read it claims nothing of."""
    statements: list[str] = []
    for pipeline in _statements(command):
        commands = [posix for posix in map(_as_posix_command, pipeline) if posix]
        if commands:
            statements.append(" | ".join(commands))
    return "; ".join(statements)


def word_for_word(command: str) -> str:
    """The line in POSIX words for a vouch, each word as PowerShell hands it and the program by the
    path it is called by: `& 'x.cmd' a` is `x.cmd a`, a directory change is `cd`. "" where any word
    is one only PowerShell knows, an array, or a redirection: a vouch claims nothing it cannot read.
    Unlike `as_posix`, it drops no command and does not shorten the program to its name."""
    statements: list[str] = []
    for pipeline in _statements(command):
        commands = [_word_for_word_command(cmd) for cmd in pipeline]
        if not all(commands):
            return ""
        statements.append(" | ".join(commands))
    return "; ".join(statements)


def _word_for_word_command(cmd: _Command) -> str:
    """One command of `word_for_word`, "" where it cannot be read whole."""
    words = list(itertools.dropwhile(lambda word: word.raw == "&", cmd.words))
    if not words or not all(map(_literal, words)):
        return ""
    if _command_name(words) in _MOVES_HERE:
        return shlex.join(["cd", *(str(w.value) for w in words[1:] if not _parameter(w)[0])])
    return shlex.join(str(w.value) for w in words)


def _literal(word: _Word) -> bool:
    """A word POSIX can be handed as it is: no value only PowerShell knows, no redirection, no array."""
    return word.value is not None and not word.redirect and not word.joined


def _as_posix_command(cmd: _Command) -> str:
    words = _redirections(_past_the_call(cmd.words))[0]
    if not words or any(word.value is None for word in words):
        return ""
    name = _command_name(words)
    argv = [name or str(words[0].value)] + [str(word.value) for word in words[1:]]
    if name in _MOVES_HERE:
        argv = ["cd"] + [str(word.value) for word in words[1:] if not _parameter(word)[0]]
    return " ".join(shlex.quote(arg.replace("\\", "/")) for arg in argv)


def _placed(here: Path | None, raw: str | None, resolve) -> Path | None:
    if not raw or raw.lower() in ("$null", "nul") or _PROVIDER.match(raw):
        return None
    return resolve(here, raw.replace("\\", "/"))


def _moved(here: Path | None, args: list[_Word], resolve) -> Path | None:
    named = [w for w in args if not w.redirect and not _parameter(w)[0]] or \
        [w for w in args if _parameter(w)[0] in ("path", "literalpath")]
    if len(named) != 1 or not named[0].value or here is None:
        return None
    return _placed(here, named[0].value, resolve)


def _past_the_call(words: list[_Word]) -> list[_Word]:
    """The command's own words: past `&` and `.`, and past `$x =` that keeps its output."""
    if len(words) > 2 and words[1].raw == "=" and words[0].raw.startswith("$"):
        words = words[2:]
    while words and words[0].raw in ("&", "."):
        words = words[1:]
    return words


def _command_name(words: list[_Word]) -> str:
    if not words or words[0].redirect or not words[0].value:
        return ""
    return shellcmd.program_name(words[0].value).lower()


def _parameter(word: _Word) -> tuple[str, str | None]:
    """A `-Name` word's name, lower case, and the value it carries after `:`; ("", None) for
    any other word."""
    if word.redirect or word.joined or not re.match(r"-[A-Za-z]", word.raw):
        return "", None
    name, colon, _ = word.raw[1:].partition(":")
    if not colon:
        return name.lower(), None
    value = word.value[len(name) + 2:] if word.value is not None else None
    return name.lower(), value


def _what_it_names(name: str, words: list[_Word], piped: bool) -> tuple[list[str | None], bool]:
    """The raw paths this command writes, and whether its words or its input land in a file."""
    plain, raws = _redirections(words[1:] if name else words)
    carries = bool(raws)
    cmdlet = _CMDLETS.get(name)
    if cmdlet is None:
        return raws, carries
    given = _arguments(cmdlet, plain)
    if cmdlet.words:
        carries = carries or piped or any(p in given for p in cmdlet.words)
    return raws + _named_by(cmdlet, given), carries


def _redirections(words: list[_Word]) -> tuple[list[_Word], list[str | None]]:
    """The words that are not redirections, and the files the redirections write."""
    plain: list[_Word] = []
    raws: list[str | None] = []
    rest = iter(words)
    for word in rest:
        if not word.redirect:
            plain.append(word)
            continue
        target = next(rest, None)
        if not word.redirect.endswith("&") and target is not None:
            raws.append(target.value)
    return plain, raws


def _named_by(cmdlet: _Cmdlet, given: dict[str, list[str | None]]) -> list[str | None]:
    """What a cmdlet writes, removes, or copies and moves onto, of the arguments it is given."""
    sources = given.get("path", []) + given.get("literalpath", [])
    if "directory" in [(kind or "").lower() for kind in given.get("itemtype", [])]:
        return []
    raws = [raw for parameter in sorted(cmdlet.targets) for raw in given.get(parameter, [])]
    if cmdlet.destination:
        raws = given.get(cmdlet.destination, []) + (sources if cmdlet.sources_taken else [])
    return raws + (_renamed(sources, given.get("newname", [])) if cmdlet.renames else [])


def _renamed(sources: list[str | None], names: list[str | None]) -> list[str | None]:
    """Where `Rename-Item` puts each source: its new name, in the source's own directory."""
    out: list[str | None] = []
    for source, new in ((source, new) for source in sources for new in names):
        parent = (source or "").replace("\\", "/").rpartition("/")[0]
        out.append(None if source is None or new is None else f"{parent}/{new}" if parent else new)
    return out


def _arguments(cmdlet: _Cmdlet, words: list[_Word]) -> dict[str, list[str | None]]:
    """Each parameter of this cmdlet the words give, by its full name, with its values."""
    aliases = dict(cmdlet.aliases)
    known = set(cmdlet.positional) | cmdlet.targets | cmdlet.words | cmdlet.takes_values
    names = known | set(aliases) | _SWITCHES
    given: dict[str, list[str | None]] = {}
    positional = iter(cmdlet.positional)
    last = ""
    rest = iter(words)
    for word in rest:
        name, attached = _parameter(word)
        if word.joined and last or not name:
            last = last if word.joined else next(positional, "")
            given.setdefault(last, []).append(word.value) if last else None
            continue
        full = aliases.get(_full_name(name, names), _full_name(name, names))
        last = full if full in known else ""
        if last:
            value = attached if attached is not None else getattr(next(rest, None), "value", None)
            given.setdefault(full, []).append(value)
    return given


def _full_name(given: str, names: set[str]) -> str:
    """The parameter a name or its unique abbreviation means, as PowerShell completes it."""
    if given in names:
        return given
    matches = [name for name in names if name.startswith(given)]
    return matches[0] if len(matches) == 1 else given


class _Splitter:
    """A line cut into pipelines of commands of words."""

    def __init__(self) -> None:
        self.statements: list[list[_Command]] = []
        self.pipeline: list[_Command] = []
        self.cmd = _Command()

    def close_command(self) -> None:
        if self.cmd.words:
            self.pipeline.append(self.cmd)
        self.cmd = _Command()

    def close_statement(self) -> None:
        self.close_command()
        if self.pipeline:
            self.statements.append(self.pipeline)
        self.pipeline = []

    def separate(self, kind: str, newline: bool) -> None:
        # A line that ends on `|` goes on to the next one.
        if kind == "statement" and (not newline or self.cmd.words or not self.pipeline):
            self.close_statement()
        elif kind == "pipe":
            self.close_command()


def _statements(command: str) -> list[list[_Command]]:
    """The pipelines of a line, each a list of commands, each a list of words."""
    split = _Splitter()
    at = 0
    joined = False
    while at < len(command):
        kind, past = _separator(command, at)
        op = "" if kind else _redirect_at(command, at)
        if kind:
            split.separate(kind, command[at] == "\n")
            joined = joined or kind == "join"
        elif op:
            past = at + len(op)
            split.cmd.words.append(_Word(at, past, op, op, redirect=op))
        else:
            word = _read_word(command, at)
            word.joined, joined = joined and bool(split.cmd.words), False
            split.cmd.words.append(word)
            past = word.end
        at = past
    split.close_statement()
    return split.statements


def _separator(command: str, at: int) -> tuple[str, int]:
    """What stands here between words, and where it ends: "statement", "pipe", "join" (`,`),
    "space" (blanks, a comment, a line continuation), or "" for the start of a word."""
    char = command[at]
    if char in " \t\r" or char == "`" and command[at + 1:at + 2] == "\n":
        return "space", at + (2 if char == "`" else 1)
    if char == "#":
        stop = command.find("\n", at)
        return "space", len(command) if stop < 0 else stop
    if command.startswith(("&&", "||"), at):
        return "statement", at + 2
    if char in ";{}\n":
        return "statement", at + 1
    return {"|": ("pipe", at + 1), ",": ("join", at + 1)}.get(char, ("", at))


def _redirect_at(command: str, at: int) -> str:
    """The redirection operator at this place, `2>&1` and `*>&1` with their `&`; "" for none."""
    found = re.match(r"(?:[1-6*])?>>?(?:&[1-6])?", command[at:])
    if not found or (command[at] != ">" and at and command[at - 1] not in " \t;|&(){}"):
        return ""
    op = found.group(0)
    return op[:-1] if op[-1].isdigit() and "&" in op else op


def _read_word(command: str, at: int) -> _Word:
    """One word from here: quoted spans, here-strings and groups read whole, joined to what stands
    against them, as PowerShell joins `a'b'c`."""
    word = _Word(at)
    parts: list[str] = []
    readable = True
    while at < len(command) and not _ends_the_word(command, at, at > word.start):
        text, at = _piece(command, at)
        readable = readable and text is not None
        parts.append(text or "")
    at = max(at, word.start + 1)
    word.end, word.raw = at, command[word.start:at]
    word.value = "".join(parts) if readable else None
    return word


def _ends_the_word(command: str, at: int, begun: bool) -> bool:
    char = command[at]
    if _quote_at(command, at) or char == "(" or command.startswith(("$(", "@(", "@{"), at):
        return False
    return char in _BREAKS or begun and bool(_redirect_at(command, at))


def _quote_at(command: str, at: int) -> str:
    """The quote that opens here: `'`, `"`, `@'` or `@"` (a here-string, at a line's end), or ""."""
    if command[at] in "'\"":
        return command[at]
    if command.startswith(("@'", '@"'), at) and command[at + 2:at + 3] in ("\r", "\n"):
        return command[at:at + 2]
    return ""


def _piece(command: str, at: int) -> tuple[str | None, int]:
    """The next piece of a word and where it ends; None for text only PowerShell knows."""
    quote = _quote_at(command, at)
    if len(quote) == 2:
        return _here_string(command, at, quote[1])
    if quote:
        return _quoted(command, at, quote)
    if command[at] == "(" or command.startswith(("$(", "@(", "@{"), at):
        return None, _past_the_group(command, at)
    if command[at] == "`" and at + 1 < len(command):
        return command[at + 1], at + 2
    return (None if command[at] == "$" else command[at]), at + 1


def _here_string(command: str, at: int, quote: str) -> tuple[str | None, int]:
    """A here-string from its `@'` or `@"`: its lines, and where its closing `'@` ends."""
    opened = command.index("\n", at) + 1
    close = command.find("\n" + quote + "@", opened - 1)
    stop = len(command) if close < 0 else close
    body = command[opened:stop].rstrip("\r") if opened <= stop else ""
    expands = quote == '"' and "$" in body
    return (None if expands else body), (len(command) if close < 0 else close + 3)


_SINGLE = re.compile(r"'((?:[^']|'')*)'?", re.S)
_DOUBLE = re.compile(r'"((?:[^"`]|""|`.)*)"?', re.S)


def _quoted(command: str, at: int, quote: str) -> tuple[str | None, int]:
    """A quoted span from its opening quote, and where it ends; None where a `$` expands in it."""
    found = (_SINGLE if quote == "'" else _DOUBLE).match(command, at)
    body = found.group(1)
    if quote == "'":
        return body.replace("''", "'"), found.end()
    if "$" in body:
        return None, found.end()
    return re.sub(r'`(.)|""', lambda m: m.group(1) or '"', body, flags=re.S), found.end()


def _past_the_group(command: str, at: int) -> int:
    """Past the bracket that closes the one opening here, quoted spans skipped."""
    depth = 0
    while at < len(command):
        if command[at] in "'\"":
            at = _quoted(command, at, command[at])[1]
            continue
        depth += (command[at] in "({") - (command[at] in ")}")
        at += 1
        if depth == 0:
            return at
    return at
