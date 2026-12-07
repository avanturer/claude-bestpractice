"""Where a shell line writes: the paths it writes or deletes, resolved as the shell would, and the
part of its text that lands in them. pre-tool's reading, kept here so `hookio.acted_in` places a
call in the transcript by the same reading the gate judged it by (card 0231)."""

from __future__ import annotations

import functools
import re
from pathlib import Path

from . import hostos, shellcmd


# `> f`, `>> f`, `tee f`, `sed -i … f`, `cat … > f`. Deliberately generous: a path this
# misses costs a missed lease, and a path it invents costs one spurious claim on a file
# nobody else wanted.
#
# Quoted the way bash quotes: a backslash escapes the next character outside quotes and inside
# double quotes, and nothing inside single ones. A double-quoted span ended at its first `"`,
# escaped or not, so `ssh host "psql -c \"SELECT 1 WHERE x > now() - interval '40 minutes'\""`
# read as a write to `now`, and a session querying production was asked for a card for it.
QUOTED = re.compile(r"""\\.|'[^']*'|"(?:[^"\\]|\\.)*\"""", re.S)


# A `>` that is half of an OPERATOR is not a redirect, and reading it as one invented a
# write target out of a query. `select … where data @> '{"k":1}'` sent to psql was read as
# a redirect and the board gate refused the call for "working on @" — a path nobody named,
# in a command that writes no file at all (#205). Every language this founder ships has
# one: `@>` and `<@` in SQL, `->` and `->>` in jsonb and C, `=>` in JS, `<>` in SQL, `|>`
# in pipelines, `%>%` in R.
#
# `&>` is deliberately NOT in the exclusion: it is a real bash redirect of both streams.
# The cost, stated: `--flag>out.txt` and `path/>out.txt` stop being read as writes. Both
# are forms nobody writes, against a false target that blocked a real command.
BASH_WRITE_TARGETS = re.compile(
    r"(?P<op>(?<![@<>=!~^|+:*%/-])>>?|\btee\s+(?:-a\s+)?)\s*(?P<path>[\"']?[\w./@+~${}-]+[\"']?)"
)


# `sed -i` writes its LAST argument; everything before it is the script, which looks
# path-shaped enough (`s/x/y/`) to fool a single pattern.
#
# Only for a line the tokeniser declines. Otherwise `-i` is read from sed's own arguments:
# `" -i" in segment` fired on any `-i` in a pipeline that ran sed anywhere, so
# `sed -n '1,20p' f | grep -in split` was a write — refused in the main checkout, where it
# provisioned a worktree for every session that ran it, and a lease on a file it only read.
SED_IN_PLACE = re.compile(r"\bsed\s+(?:-\S+\s+|'[^']*'\s+|\"[^\"]*\"\s+)*(?P<path>[\w./@+-]+)")


# What stands in front of a program without changing what it does: sed's files are still
# sed's under `sudo`, and `uv run python -c …` is still Python running inline code.
# Package runners that run a program named later among their words (`uv run X`, `npx X`). What
# stands in front of a program (`sudo`, `xargs`, `exec`) is `shellcmd.unwrapped`'s.
_LAUNCHERS = {"uv", "poetry", "pipenv", "pdm", "hatch", "rye", "npx", "pnpx", "bunx"}


# A verb writes only when it is the command being RUN, and `\b` matched it as an ARGUMENT
# too. `install` is a subcommand of nearly every package manager there is, so `pip install
# pdfminer.six` was read as `install`'s destination, resolved to `<cwd>/pdfminer.six`, and
# refused by the main-checkout rule as a write INTO the repository — for a package name
# that is not a path at all. Every `pip`, `npm`, `cargo`, `go`, `apt` and `brew` install
# run from the main checkout was blocked that way, and `docker rm <container>` with it.
# Reported as #203 by a session that gave up on a local PDF extractor and read seventy-two
# pages into the model context instead.
#
# The wrappers are let through because the verb after them still names files: `git rm
# secrets.env`, `sudo rm -rf /etc/x` and `xargs -0 rm` all write, and dropping them would
# take the leases and the protected-state refusal with them. Segments arrive already split
# on `&&`, `||`, `;` and newline, so what is left to recognise here is the start of one and
# the separators that survive inside it.
_RUNS = (
    r"(?:^|[|(`{&])\s*"
    r"(?:\w+=\S*\s+)*"
    r"(?:(?:sudo|env|command|nohup|time|timeout|xargs|git)\s+(?:-\S+\s+|\d+\s+|\w+=\S*\s+)*)*"
)


# DESTRUCTION is not a redirect, and the write scanner only ever looked for redirects.
# So every rule keyed on "which paths does this command write" — the credential scan, the
# leases, and the protected-state refusal — was bypassable with `rm`. Deleting the record
# of a failing suite is not a write to it, and one `rm` ended an argument the rest of this
# gate spends hundreds of lines having.
#
# Every path-shaped argument of these verbs counts, because `rm -rf a b c` names three.
BASH_REMOVES = re.compile(
    _RUNS + r"(?P<verb>rm|unlink|shred|truncate)\b(?P<args>(?:\s+(?:-\S+|[\w./@+~${}-]+))+)"
)


# `cp`, `mv`, `install` and `ln` write their LAST argument and READ the rest. Taking every
# path-shaped argument meant a source was judged as a write: `cp <main>/.env .env` from a
# worktree was refused for touching the main checkout, when the main checkout is where the
# bytes came FROM and the destination was inside our own tree. Reading a sibling checkout —
# an `.env`, a shared key, a diff — is routine. Reported as issue #42.
BASH_COPIES = re.compile(
    _RUNS + r"(?P<verb>mv|cp|install|ln)\b(?P<args>(?:\s+(?:-\S+|[\w./@+~${}-]+))*)"
)


# An operand of those verbs, which may carry a variable. Stopping at `$` read `cp a $SP/b`
# as a copy onto `a`, the one file it only reads.
_OPERAND = re.compile(r"[\w./@+~${}-]+")


def blanked(command: str) -> str:
    """The command with heredoc bodies and quoted spans turned to spaces, its length kept, and
    a line break after a pipe a space: bash reads the next line as the rest of the pipeline, and
    cut there, a command ending on a pipe was unreadable and judged as raw text, quotes and all."""
    blanked = QUOTED.sub(lambda m: " " * len(m.group(0)), _without_documents(command))
    return _PIPED_ON.sub(lambda m: m.group(1) + " ", blanked)


_PIPED_ON = re.compile(r"(\|&?[ \t]*)\n")


def _without_documents(command: str) -> str:
    """The command with each heredoc's operator and document, and each comment, turned to spaces,
    its length kept, where bash reads them (`shellcmd.heredocs`, `shellcmd.comments`). The rest of
    the operator's line stays, and the line break after the last delimiter, so the document is in
    the segment of its command.

    A pattern over the raw text took `echo '<<EOF'` for a heredoc and hid the commands after it,
    hid `> .claude/claude-bestpractice/config.json` after a real one's operator, and ended one on
    a delimiter with a space before it, where bash reads on."""
    blank = shellcmd.comments(command)
    for opened, closed, at, after in shellcmd.heredocs(command):
        resumed = after - 1 if command[after - 1:after] == "\n" else after
        blank += [(opened, closed), (at - 1, resumed)]
    if not blank:
        return command
    text = list(command)
    for start, end in blank:
        text[start:end] = " " * (end - start)
    return "".join(text)


# `cd x && …` moves what a relative redirect means, and nothing here was reading it. A
# command that wrote `/tmp/t9/a.py` was resolved against the repository root instead and
# refused as a write to `<repo>/a.py` — a file it never touched. Reported from a real
# machine, alongside the opposite error: an absolute path outside the repository raised
# ValueError and was dropped entirely, so the same write went through unexamined.
# A leading `(` is part of the segment, because `_SEGMENTS` splits on operators and not on
# brackets. Without it `(cd /tmp/scratch && rm -rf work)` had its `cd` unread and `work`
# resolved against the repository root — refused as a write into the main checkout, for a
# directory in /tmp. Which is the shape this gate RECOMMENDS: `strands_the_shell` answers
# with "`(cd … && ...)` leaves this shell where it is", so taking the advice was what
# triggered the refusal (#203). A subshell's `cd` moves the commands inside it; it is only
# the PARENT shell's final directory that it leaves alone, and that is asked elsewhere.
#
# The directory is read from the words the shell will see, never from the copy with quoted
# spans blanked: that copy has no directory left in `cd "/tmp/dir with space"`, so the `cd`
# went unread and `cd "/tmp/dir with space" && echo hi > out.txt` from the main checkout was
# refused as a write into the checkout it had just left. This only says a segment MAY be one.
_CD = re.compile(r"^[\s({]*cd\b")


_SEGMENTS = re.compile(r"&&|\|\||;|\n")


# A subshell's brackets, at the edges of a segment. `_SEGMENTS` cuts on `&&` and `;` and
# never on brackets, so `(cd x && git pull)` arrives as `(cd x ` and ` git pull)` — and a
# bracket is the one piece of shell `shellcmd` declines outright. Trimmed at the edges only:
# one anywhere else still makes it decline, which every caller here falls back from.
# A group's brace only where bash reads one, set apart by a space or closing after `;`: a brace
# against the word is that word's own, and `rm -rf <state>/{stage,config.json}` lost its closing
# one here, so the expansion it spells could not be read (#417).
_EDGE_BRACKETS = re.compile(r"^(?:\s|\(|\{(?=\s))+|(?:\s|\)|(?<=[\s;])\})+$")


# A path can be a variable the line itself set: `SP=/tmp/…/scratchpad; sed -i … $SP/x.py`.
# Joined to the working directory unexpanded, that was refused as a write to
# `backend/$SP/x.py`, a file of the repository nobody had named (#244). A variable the line
# did not set is the shell's to fill in — the environment, a `$(…)`, `${X:-default}` — and a
# path carrying one is not a place this gate can name. `$PWD` is where the line stands.
#
# Set, it is set for the rest of the line; `NAME=value` in front of a command is only that
# command's environment, because the shell has expanded the line before it takes effect.
_VARIABLE = re.compile(r"\$(?:\{(?P<braced>[A-Za-z_]\w*)\}|(?P<bare>[A-Za-z_]\w*))")


_ASSIGNMENT = re.compile(r"(?P<name>[A-Za-z_]\w*)=(?P<value>.*)", re.S)


_DECLARES = frozenset({"export", "readonly", "declare", "typeset", "local"})


# What a segment the tokeniser declines may still be assigning — `SP=$(mktemp -d)` — which
# has to put the name out of reach rather than leave an earlier value standing for it.
_ASSIGNS_AT_START = re.compile(
    r"^[\s({]*(?:(?:export|readonly|declare|typeset|local)\s+(?:-\w+\s+)*)?"
    r"(?P<name>[A-Za-z_]\w*)="
)


def _expanded(word: str, here: Path | None, known: dict[str, str | None]) -> str | None:
    """`word` with the variables this line set put in. None where only the shell knows one."""
    unknown = False

    def value(found: re.Match) -> str:
        nonlocal unknown
        name = found.group("braced") or found.group("bare")
        got = str(here) if name == "PWD" and name not in known and here else known.get(name)
        if got is None:
            unknown = True
            return ""
        return got

    out = _VARIABLE.sub(value, word)
    return None if unknown or "$" in out or "`" in out else out


def _assigned(piece: str, here: Path | None, known: dict[str, str | None]) -> dict[str, str | None]:
    """The variables a segment sets for the rest of the line, and to what; None if unknowable."""
    if "=" not in piece:
        return {}
    commands = shellcmd.segments(_EDGE_BRACKETS.sub("", _without_documents(piece)))
    if not commands:
        found = _ASSIGNS_AT_START.match(piece)
        return {found.group("name"): None} if found else {}
    out: dict[str, str | None] = {}
    for argv in commands:
        for pair in _assignments_of(argv):
            out[pair.group("name")] = _expanded(pair.group("value"), here, {**known, **out})
    return out


def _assignments_of(argv: list[str]) -> list[re.Match[str]]:
    """The `NAME=value` words of one command that set a variable for the rest of the line."""
    declared = argv[0] in _DECLARES
    words = [word for word in argv[1:] if not word.startswith("-")] if declared else argv
    pairs = [_ASSIGNMENT.fullmatch(word) for word in words]
    # A command runs here, and what stands in front of it is only its environment.
    if not declared and not all(pairs):
        return []
    return [pair for pair in pairs if pair]


# An interpreter is not statically analysable in general and this does not pretend to be.
# It matches the literal one-liner form only — the shape actually used to reach around a
# path rule — and misses anything computed, which is stated rather than implied.
_INTERPRETER_WRITE = re.compile(
    r"""writeFileSync\s*\(\s*['"](?P<a>[^'"]+)['"]"""
    r"""|(?:^|\W)open\s*\(\s*['"](?P<b>[^'"]+)['"]\s*,\s*['"][wax]""",
    re.M,
)


# ...and only where an interpreter RUNS the code: handed it with `-c` or `-e`, told `-` to
# read it, or given no script at all so a heredoc or a pipe feeds it. Scanned in every
# segment, `open('x', 'w')` anywhere in a command was a write whatever program ran — so
# `grep -rn "open('config.json', 'w')" src/` was one, and a pull request body describing
# the change, and a heredoc writing a script to /tmp. Reading taken for doing: #76, one
# rule over, and each provisioned a worktree when run from the main checkout.
INTERPRETER = re.compile(r"^(?:python[\d.]*|pypy[\d.]*|node|nodejs|deno|bun|ruby|perl|php|"
                          r"sh|bash|zsh)$")


_INLINE_CODE = {"-c", "-e", "-E", "-p", "-r", "--eval", "--print", "-", "eval"}


def segments_with_cwd(scannable: str, cwd: Path, literal: str = "",
                       variables: dict[str, str | None] | None = None, unplaced: bool = False):
    """Each shell segment paired with the directory it would actually run in.

    Both copies of the segment come back: the blanked one, which is the only copy a path
    scan can be trusted on, and the raw one, which is the only copy where an interpreter's
    quoted path survives at all. Blanking preserves LENGTH, so one set of offsets cuts
    both, and the raw half is no longer scanned whole against a cwd the `cd`s have moved.
    The offset comes back too, for a caller cutting the same span out of a third copy.

    `variables`, when given, is kept up to date with what the line has set by the time each
    segment is handed back, for a caller that expands the paths in it.

    `unplaced`: past a `cd` to where only the shell knows (`cd $CLAUDE_JOB_DIR/tmp`, `cd -`), the
    directory handed back is None rather than the one the line stood in before it, for a caller
    that names only what it can place. Read as no `cd` at all, `cd $CLAUDE_JOB_DIR/tmp; cat >
    show.py` from the main checkout was a write to the checkout's `show.py`, refused, and a
    worktree and a branch were made for it (#529).
    """
    here: Path | None = cwd
    raw = literal or scannable
    known = {} if variables is None else variables
    edges = [0]
    for match in _SEGMENTS.finditer(scannable):
        edges += [match.start(), match.end()]
    edges.append(len(scannable))
    for start, end in zip(edges[0::2], edges[1::2]):
        segment = scannable[start:end]
        moved = _moves_to(raw[start:end], here, known)
        if moved is not None:
            # Tracked, never executed. `cd` into a path that does not exist still changes
            # what the rest of the line means to this scanner, and guessing wrong here
            # only costs a target that lands outside every tree, which is ignored anyway.
            # Through `resolve`, because `here / "~/x"` is `<here>/~/x` and `.expanduser()`
            # does not touch it — the #37 rewrite of a home path into a repository one,
            # still live in this half of the file long after the other half was fixed.
            moved_to = resolve(here, moved)
            here = moved_to if moved_to is not None else here
            continue
        if unplaced and _cd_operands(raw[start:end]) is not None:
            here = None
            continue
        known.update(_assigned(raw[start:end], here, known))
        yield segment, raw[start:end], here, start


@functools.lru_cache(maxsize=256)
def commands_in(segment: str) -> list[list[str]]:
    """What one segment runs, split the way the shell splits it; empty where it cannot be.

    A heredoc body is blanked first, for the reason it is everywhere in this file: it is
    data handed to the command, not words of the command.

    Cached for the one call this process judges, because several rules ask about the same
    segment and a long quoted argument costs the tokeniser more than linear time. The lists
    are therefore shared: read them, never change them.
    """
    return shellcmd.commands(_EDGE_BRACKETS.sub("", _without_documents(segment)))


def _cd_operands(segment: str) -> list[str] | None:
    """The operands of a segment that is nothing but a `cd`, or None for any other segment."""
    if not _CD.match(segment):
        return None
    commands = commands_in(segment)
    if len(commands) != 1 or commands[0][0] != "cd":
        return None
    return [word for word in commands[0][1:] if not word.startswith("-")]


def _moves_to(segment: str, here: Path | None, known: dict[str, str | None]) -> str | None:
    """The directory a segment that is nothing but a `cd` names, or None for any other."""
    named = _cd_operands(segment)
    if named is None:
        return None
    # One directory, and one this line can name. `cd` alone and `cd -` go where only the
    # shell knows, and so does a `$DIR` the line did not set: none of them is a place.
    if len(named) != 1 or "`" in named[0]:
        return None
    return _expanded(named[0], here, known) if "$" in named[0] else named[0]


def resolve(base: Path | None, raw: str) -> Path | None:
    """Where a path argument actually points, expanding `~` BEFORE joining.

    `base / "~/x"` is `<base>/~/x`, and `.expanduser()` only expands a path that STARTS
    with `~` — so a home-relative path was rewritten into one inside the repository and
    then refused by the main-checkout rule, for a file the command never went near.
    Reported as issue #37: deleting stray files under `~/.claude/projects/` came back as
    "this is the main checkout, not a worktree".

    None, too, for a path no filesystem call can take: a NUL byte raises ValueError rather
    than OSError, and a Write naming one crashed this gate — which fails closed — instead
    of reaching the tool that refuses the path itself. A lone surrogate raised the same
    way, and is judged as the name it becomes on disk: the harness encodes it as U+FFFD.
    """
    try:
        name = raw.strip("\"'").encode("utf-16", "surrogatepass").decode("utf-16", "replace")
        candidate = Path(name).expanduser()
        if not candidate.is_absolute():
            if base is None:
                return None
            candidate = base / candidate
        return hostos.resolve(candidate)
    except (OSError, RuntimeError, ValueError):
        return None


def launched(argv: list[str], *programs: str) -> list[str]:
    """`argv` from the first of `programs` on, run directly or behind one of `_LAUNCHERS`;
    nothing when it runs none of them."""
    argv = shellcmd.unwrapped(argv)
    names = [shellcmd.program_name(word) for word in argv]
    if not names:
        return []
    if names[0] in programs:
        return argv
    if names[0] in _LAUNCHERS:
        for index, name in enumerate(names):
            if name in programs:
                return argv[index:]
    return []


def _runs_inline_code(literal: str) -> bool:
    """Does this segment hand an interpreter code written on the line itself?

    A line the tokeniser declines answers yes: the text is all there is, as before.
    """
    commands = commands_in(literal)
    return not commands or any(_inline(argv) for argv in commands)


def _inline(argv: list[str]) -> bool:
    """Is this one command an interpreter running code it was given here, not a script?"""
    argv = shellcmd.unwrapped(argv)
    names = [shellcmd.program_name(word) for word in argv]
    if not names:
        return False
    at = next((index for index, name in enumerate(names) if INTERPRETER.match(name)), None)
    if at is None or (at > 0 and names[0] not in _LAUNCHERS):
        return False
    given = argv[at + 1:]
    return bool(_INLINE_CODE.intersection(given)) or all(word.startswith("-") for word in given)


def _edited_in_place(segment: str, literal: str) -> list[str]:
    """The files a `sed -i` in this segment rewrites, as the segment names them."""
    commands = commands_in(literal)
    if commands:
        return [path for argv in commands for path in sed_in_place(argv)]
    # Declined by the tokeniser, so the text is all there is — and generous is the
    # direction this whole scanner errs in.
    if "sed" in segment and " -i" in segment:
        return [m.group("path") for m in SED_IN_PLACE.finditer(segment)]
    return []


def sed_in_place(argv: list[str]) -> list[str]:
    """The files one `sed` rewrites in place, and nothing when it only reads them.

    GNU and BSD spellings both: `-i`, `-i.bak`, `-i ''`, `--in-place[=.bak]`, and an `i`
    inside a cluster such as `-ni`. The first operand is the script unless `-e` or `-f`
    gave it, and every operand after that is a file sed rewrites.
    """
    argv = launched(argv, "sed", "gsed")
    if not argv:
        return []
    in_place, scripted, operands = _sed_options(argv)
    if not in_place:
        return []
    return operands if scripted else operands[1:]


def _sed_options(argv: list[str]) -> tuple[bool, bool, list[str]]:
    """(whether this `sed` rewrites in place, whether `-e` or `-f` gave its script, its operands)."""
    in_place, scripted, operands = False, False, []
    at = 1
    while at < len(argv):
        word, at = argv[at], at + 1
        if word == "--":
            operands += argv[at:]
            break
        if word == "-" or not word.startswith("-"):
            operands.append(word)
            continue
        found_in_place, found_script, at = \
            _sed_long(word, at) if word.startswith("--") else _sed_cluster(word, argv, at)
        in_place, scripted = in_place or found_in_place, scripted or found_script
    return in_place, scripted, operands


def _sed_long(word: str, at: int) -> tuple[bool, bool, int]:
    """A long option of sed's: (in place, gives the script, the next word's index)."""
    # GNU takes any prefix of a long option that is no other's: `--in`, `--i`.
    return (shellcmd.is_door(word, ("--in-place",)),
            word.split("=")[0] in ("--expression", "--file"),
            at + (1 if word in ("--expression", "--file", "--line-length") else 0))


def _sed_cluster(word: str, argv: list[str], at: int) -> tuple[bool, bool, int]:
    """A cluster of sed's short options: (in place, gives the script, the next word's index)."""
    for position, flag in enumerate(word[1:], start=2):
        last = position == len(word)
        if flag in "iI":
            # A backup suffix is glued on, or, in BSD's spelling, its own empty word.
            return True, False, at + (1 if last and at < len(argv) and argv[at] == "" else 0)
        if flag in "efl":
            return False, flag != "l", at + (1 if last else 0)
    return False, False, at


def writes(command: str, cwd: Path) -> tuple[list[Path], str]:
    """Where a shell command writes, and the part of its text that lands there.

    The text is the command with everything blanked but the segments that write their own
    words into a file — a redirect or `tee`, `sed -i`, an interpreter's inline `open` — and,
    in those, the environment set in front of each command. Length and line breaks are
    kept, so a line a caller reports from it is the command's own line.
    """
    # Blank out quoted spans first. `echo "a > b"` and `grep -q "x>y" f` contain no
    # redirect, but a naive scan read one and claimed a lease on a path that does not
    # exist — which denies a sibling session for a file nobody is editing.
    scannable = blanked(command)

    out: list[Path] = []
    written = [char if char == "\n" else " " for char in command]

    known: dict[str, str | None] = {}
    for segment, literal, here, start in segments_with_cwd(scannable, cwd, command, known,
                                                            unplaced=True):
        carried = _writes_its_words(segment, literal, here, known)
        for path in carried + _writes_by_moving(segment, literal, here, known):
            if path not in out:
                out.append(path)
        if carried:
            written[start:start + len(literal)] = _without_environment(literal, segment)
    return out, "".join(written)


def _writes_its_words(segment: str, literal: str, here: Path | None,
                      known: dict[str, str | None]) -> list[Path]:
    """The files this segment writes its own text into."""
    # On the RAW segment, because `QUOTED` blanks quoted spans and an interpreter's
    # path is always quoted — scanning the blanked copy would find nothing, every time.
    # Per SEGMENT rather than over the whole line, because the whole line carries no
    # `cd`: `cd /tmp/scratch && python3 -c "open('out.txt','w')…"` was resolved against
    # the repository root and refused as a write into the main checkout, for a file in
    # /tmp the command never went near (#203).
    run = _INTERPRETER_WRITE.finditer(literal) if _runs_inline_code(literal) else ()
    coded = [_placed(here, match.group("a") or match.group("b") or "", known) for match in run]
    raws = [_target(literal, m) for m in BASH_WRITE_TARGETS.finditer(segment)]
    raws += _edited_in_place(segment, literal)
    return [path for path in coded + [_named(raw, here, known) for raw in raws]
            if path is not None]


def _target(literal: str, match: re.Match) -> str:
    """The word a redirect or `tee` writes. Where it opens with a quote, the scan of the blanked
    text read what was left after the quoted span: `> 'dir'/'f'.txt` was `/`, refused as the
    parent of the plugin's state. That word is read as the shell reads it."""
    rest = literal[match.end("op"):].lstrip()
    if rest[:1] not in ("'", '"'):
        return match.group("path")
    words = shellcmd.segments(rest)
    return words[0][0] if words and words[0] else match.group("path")


def _writes_by_moving(segment: str, literal: str, here: Path | None,
                      known: dict[str, str | None]) -> list[Path]:
    """The files this segment removes, or copies and moves others onto."""
    raws: list[str] = []
    # ...and every path a destructive verb names. `rm` is not a redirect, so none of
    # these commands produced a target at all, and every rule keyed on "what does this
    # write" was one `rm` away from irrelevant.
    # Read off the words the shell hands it, as below: off the blanked text `rm -f '<dir>'/x`
    # named `/x` (card 0109).
    for match in BASH_REMOVES.finditer(segment):
        words = shellcmd.segments(literal[match.start("verb"):])
        named = shellcmd.without_redirections(words[0])[1:] if words else \
            _OPERAND.findall(match.group("args"))
        raws += [a for a in named if not a.startswith("-")]

    # Destination only, and a move's sources, which it takes away. The other sources are
    # reads, and refusing a read is how a guard stops being about safety and starts being
    # about obedience. Read off the words the shell hands the command: off the text with
    # quoted spans blanked, `cp <state> "$W/copy/"` lost its destination and was refused
    # as a write to the state it copies, and `cp -t <state> x` wrote there unseen.
    for match in BASH_COPIES.finditer(segment):
        words = shellcmd.segments(literal[match.start("verb"):])
        if words:
            raws += _copied_onto(shellcmd.without_redirections(words[0]))
            continue
        operands = [a for a in _OPERAND.findall(match.group("args")) if not a.startswith("-")]
        raws += operands[-1:]
    return [path for path in (_named(raw, here, known) for raw in raws) if path is not None]


def _copied_onto(argv: list[str]) -> list[str]:
    """What a `cp`, `mv`, `install` or `ln` writes: where `-t` points, or its last operand,
    and for `mv` the sources it takes away. Nothing for any other command."""
    if not argv:
        return []
    into, operands = _copy_words(argv)
    if not into and operands:
        into = operands.pop()
    taken = operands if shellcmd.program_name(argv[0]) == "mv" else []
    return [into, *taken] if into else taken


def _copy_words(argv: list[str]) -> tuple[str, list[str]]:
    """(where a copy's `-t` points, "" for none; its operands)."""
    operands: list[str] = []
    into = ""
    words = iter(argv[1:])
    for word in words:
        if word == "--":
            operands += list(words)
        elif word in ("-t", "--target-directory") or _a_target_cluster(word):
            into = next(words, "")
        elif word.startswith("--target-directory="):
            into = word.split("=", 1)[1]
        elif not word.startswith("-"):
            operands.append(word)
    return into, operands


def _a_target_cluster(word: str) -> bool:
    """A cluster of short options ending in `t`, which takes the next word as the target."""
    return word[:1] == "-" and word[-1:] == "t" and word[1:2] != "-"


def _named(raw: str, here: Path | None, known: dict[str, str | None]) -> Path | None:
    """The file a scanned token names, or None for a token that names no file."""
    token = raw.strip("\"'")
    # `2>&1`, `> 0`, `>1`: file descriptors and comparisons, never filenames.
    if not token or token.startswith("/dev/") or token.isdigit():
        return None
    # A token with no name in it is not a file. The arg pattern accepts `@`, `~`,
    # `+` and `-` so that real names carrying them survive, and on their own they
    # are what is left of an operator some scan read through — the refusal that
    # named `@` as the file this session was working on came out here (#205).
    if not token.strip("@+~-."):
        return None
    return _placed(here, raw, known)


def _placed(here: Path | None, raw: str, known: dict[str, str | None]) -> Path | None:
    """`resolve`, once the variables this line set are put in; None where one is not."""
    word = raw.strip("\"'")
    if "$" in word or "`" in word:
        word = _expanded(word, here, known)
        if word is None:
            return None
    return resolve(here, word)


# `NAME=value` in front of a command is the environment it runs with, not words it writes
# anywhere: `JWT_SECRET=testsecret npm test 2>&1 | tee test.log` puts npm's output in the
# log, and the assignment was what the credential scan refused it for.
_ENVIRONMENT = re.compile(
    r"""\s*(?:env\s+)?(?:[A-Za-z_]\w*=(?:"[^"]*"|'[^']*'|[^\s"'|;&<>])*\s+)+"""
)


def _without_environment(literal: str, segment: str) -> str:
    """This segment with the assignments in front of each of its commands blanked out."""
    out = list(literal)
    for start in [0] + [match.end() for match in re.finditer(r"\|", segment)]:
        found = _ENVIRONMENT.match(literal, start)
        if found:
            out[found.start():found.end()] = " " * (found.end() - found.start())
    return "".join(out)


def git_directories(command: str, cwd: Path) -> list[Path]:
    """Where git's own `-C`s move each git command of this line (`gitpolicy.directory_moves`),
    from the directory its `cd`s leave it in; none for a git command with no `-C`."""
    from . import gitpolicy

    out: list[Path] = []
    for _segment, literal, here, _start in segments_with_cwd(blanked(command), cwd, command):
        for argv in commands_in(literal):
            moves = gitpolicy.directory_moves(launched(argv, "git"))
            place = here
            for move in moves:
                place = resolve(place, move)
            if moves and place is not None:
                out.append(place)
    return out
