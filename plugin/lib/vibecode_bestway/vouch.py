"""Calls this plugin ORDERED or already governs, decided by parse rather than by string.

`allow_tool` ends the permission pipeline, so nothing here may run before the gates: every
function is consulted at the very end of `pre-tool`, after every refusal has had its say. A
vouch is the last word on a call the plugin was going to allow anyway — never a way past
one of its own rules.

Measured on one machine over three days: 35 classifier prompts, three of which were worth
asking about (ssh to production, a catalogue push, a merge). The other 32 were reading,
this project's own checks, and writes inside the tree the session was standing in. v1.11.0
vouched for three literal strings, so `make test` passed and `ruff check src/` did not, and
the founder went back to hand-writing prose into `autoMode.allow` — prose describing which
tree the session owns and what this project's checks are, both of which the plugin computes
on every hook call. This module answers by predicate instead (#102).

Prefix rules cannot see inside `cd backend && ruff check && pytest -q`; the classifier can
parse it but does not know which tree this session owns. The plugin is the only layer with
both, which is the argument that produced `allow_tool` in the first place.

Three rules keep a predicate from becoming a bypass:

- **Whitelist, never blacklist.** A program not named here is not vouched for. Production
  is therefore out by construction rather than by a list of things to remember, and every
  new attack surface arrives silent rather than approved.
- **The line, whole.** `segments`, not `commands`: no env assignment stripped, no wrapper
  unwrapped, no `$(…)` or backtick, no redirection. Anything this cannot account for ends
  the vouch for the entire line.
- **Every segment, independently.** One unqualified segment takes the line with it, because
  `allow_tool` approves the line and there is no half of it to approve.
"""

from __future__ import annotations

import functools
import glob
import re
from pathlib import Path
from typing import NamedTuple

from . import ci, formerly, hostos, shellcmd
from .gitctx import GitContext, _run, trunk

WORKTREE = (
    "vibecode-bestway: this gate orders a worktree and names `git worktree` for making "
    "one, so the CLI spelling of the move needs no further permission — `EnterWorktree` "
    "already has none."
)
SUITE = (
    "vibecode-bestway: the evidence gate refuses a finish without a run of this "
    "project's checks. Demanding a suite and then interrogating the suite is the plugin "
    "arguing with itself."
)
READ = (
    "vibecode-bestway: this reads inside the repository and writes nothing — no target, "
    "no redirection, no substitution. Nothing it can do needs authorising."
)
WRITE = (
    "vibecode-bestway: this is the working tree this session occupies. Refusing writes "
    "into every OTHER tree is this plugin's own rule; the same answer, inverted, is a "
    "vouch rather than a prompt."
)
MOVE = (
    "vibecode-bestway: this only moves around inside the repository, or does nothing at "
    "all. A session asked to work in its own worktree has to be able to walk back into it, "
    "and a rule that makes `cd` a question is a rule that strands the session it directs."
)
EXIT = (
    "vibecode-bestway: one tree per session is this gate's rule, and leaving is the last "
    "step of the convention it publishes. Approving the way in and asking about the way out "
    "is the same interruption, one call later."
)
PULL_REQUEST = (
    "vibecode-bestway: this plugin refuses a finish that leaves committed work with no "
    "pull request, so opening one is its own instruction being followed. Asking the founder "
    "whether to open it is the formality the obligation exists to remove."
)
FETCH = (
    "vibecode-bestway: this fetches from a remote this clone names, with no refspec and no flag: "
    "it updates the remote's branches as this clone tracks them and touches no branch or file here."
)
BRANCH = (
    "vibecode-bestway: this starts a new branch in the linked worktree this session stands in, "
    "with nothing forced or discarded: the tree is the session's own, and so is the branch."
)
PUSH = (
    "vibecode-bestway: this pushes a branch of this clone, never the trunk, to a remote it "
    "names. Work reaches the trunk through a pull request, and a pull request needs its branch "
    "pushed first: asking about the push is asking about the instruction this plugin gave."
)
MERGE = (
    "vibecode-bestway: this merge was judged by this gate one step ago and nothing was "
    "found standing against it. Refusing a merge with blockers and then asking about one "
    "without any leaves the founder to re-decide what was already decided."
)

# Moving around is not doing anything, and the founder's real commands are compound:
# `cd <tree> && ruff check` is the shape the measurements are full of.
_NAVIGATION = {"cd", "pwd", "pushd", "popd", "true", ":"}
# The navigation that changes the directory; PowerShell's Set-Location and Push-Location read as cd.
_MOVES = {"cd", "pushd", "popd"}

_WORKTREE_VERBS = {"add", "remove", "list"}

# Checks, by family rather than by the one string the detector happened to produce.
_CHECKERS = {
    "pytest", "ruff", "mypy", "tsc", "jest", "vitest", "eslint", "flake8", "pylint",
    "phpunit", "rspec", "tox", "nox", "shellcheck", "hadolint", "black", "isort",
}
_CHECK_SUBCOMMANDS = {
    "go": {"test", "vet"},
    "cargo": {"test", "check", "clippy", "fmt"},
    "dotnet": {"test"},
    "mvn": {"test", "verify"},
    "gradle": {"test", "check"},
}
# `bundle exec rspec` is a check; `bundle exec rm -rf /` is not, and they differ only in a
# word this has to actually read. Runners that take a whole command are handled by looking
# at the command they take, never by the runner's name.
_DELEGATING = {"bundle": "exec", "uv": "run", "poetry": "run", "pipenv": "run", "npx": ""}
# `python -m pytest` is the detector's own answer for most repositories.
_CHECK_MODULES = {"pytest", "ruff", "mypy", "unittest", "tox", "flake8", "pylint", "black"}
# A script name is the project's, so this is a name the founder chose — kept to the ones
# that mean "check", because `npm run deploy` is a script too.
_CHECK_SCRIPTS = {
    "test", "tests", "lint", "typecheck", "type-check", "check", "checks", "verify",
    "unit", "ci", "fmt-check", "format-check", "audit",
}
_SCRIPT_RUNNERS = {"npm", "pnpm", "yarn", "bun"}

# A formatter REWRITES what it is pointed at unless it is told to check instead, and the
# families above named black and isort as though running one were running a test. `black
# src/` and `ruff check --fix src/` in the main checkout on the trunk were vouched as "this
# project's checks", while `sed -i` there was refused — the same edit to a checkout every
# session shares, approved for being spelled as a tool. So a formatter is a check only with
# its own non-writing flag on the line...
_CHECK_MODE = {
    "black": {"--check", "--diff"},
    "isort": {"--check-only", "--check", "-c", "--diff", "--df"},
    "ruff format": {"--check", "--diff"},
    "cargo fmt": {"--check"},
    # Not a formatter, and the same act: without `--noEmit` the compiler writes its output
    # beside the sources or into `outDir`, which in the shared checkout is a write like any
    # other. `tsc --noEmit` is the type check the families above meant.
    "tsc": {"--noEmit"},
}
# ...and a linter, or a runner that rewrites expectations, is one only WITHOUT the flag that
# makes it fix: `--fix`, a snapshot update, Go's golden-file `-update`. Matched whole, never
# by prefix: `--fix-dry-run` and `--no-fix` are the reports they sound like.
_FIXES = {"--fix", "--fix-only", "--add-noqa", "-u", "--update", "-update", "--updateSnapshot"}

# A reader that descends into a directory it is given, by its flags; `tree` always does. `rg`
# descends too, but skips what git ignores unless told not to (its own `--no-ignore`, `-u`),
# and `git grep` reads only what git tracks.
_DESCENDS = {"grep": ("-r", "-R", "--recursive", "--dereference-recursive", "-d"),
             "egrep": ("-r", "-R", "--recursive"), "fgrep": ("-r", "-R", "--recursive"),
             "ls": ("-R", "--recursive"), "rg": ("-u", "--no-ignore", "--no-ignore-vcs")}

# Tokens that mean the shell is doing something this cannot see: a redirection, a
# substitution, an expansion. Their presence ends the vouch rather than being interpreted.
_REDIRECTS = shellcmd.REDIRECTING
_INDIRECTION = re.compile(r"[$`]|\$\(|<\(")


def _without_duplications(argv: list[str]) -> list[str]:
    """`argv` less each `N>&M` that only joins one descriptor onto another, which writes no
    file: `python3 -m pytest -q 2>&1 | tail -3` was declined as a redirection, though
    `vbw status` says this project's checks are vouched in any spelling. `>&word` with a
    word that is not a descriptor number writes that file, and stays."""
    out: list[str] = []
    skip = False
    for index, token in enumerate(argv):
        if skip:
            skip = False
            continue
        target = argv[index + 1] if index + 1 < len(argv) else ""
        if token == ">&" and not isinstance(token, shellcmd._Quoted) and target in ("1", "2"):
            if out and isinstance(out[-1], shellcmd._Descriptor) and out[-1] in ("1", "2"):
                out.pop()
            skip = True
            continue
        out.append(token)
    return out


def _accountable(argv: list[str]) -> bool:
    """Is every token of this segment something the rules below actually looked at?

    `FOO=bar cmd` and `timeout 30 cmd` need no clause of their own: `segments` leaves the
    assignment and the wrapper in place, so the program this reads is `FOO=bar` or
    `timeout`, and neither is on any whitelist. Stripping them — which is what `commands`
    does for the refusals — would have handed back the vouchable half and dropped the half
    that runs.
    """
    if not argv:
        return False
    return not any(t in _REDIRECTS or _INDIRECTION.search(t) for t in argv)


def _program(argv: list[str]) -> str:
    return shellcmd.program_name(argv[0])


def _resolve(here: Path, token: str) -> Path | None:
    """Where a path-shaped argument points, or None when it cannot be reasoned about: a home
    to expand, or a word no file can be named (`hostos.nameable`)."""
    if token.startswith("~") or not hostos.nameable(token):
        return None
    # A glob is answered by its fixed prefix: `/etc/*` is outside the repository whether or
    # not anything matches it, and the alternative — treating an unmatched glob as a
    # harmless pattern — approves exactly that read.
    fixed = re.split(r"[*?\[]", token, maxsplit=1)[0]
    if fixed != token:
        fixed = fixed.rsplit("/", 1)[0] if "/" in fixed else "."
    return hostos.resolve(Path(fixed) if fixed.startswith("/") else here / fixed)


def _inside(root: Path, path: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _arguments(argv: list[str]) -> list[str]:
    return [t for t in argv[1:] if not t.startswith("-")]


def _option_values(argv: list[str]) -> list[str]:
    """`--basetemp=/elsewhere` names a path as surely as `/elsewhere` does.

    Only the positional arguments used to be resolved, so a value joined to its option was
    never looked at: `python3 -m pytest -q --basetemp=<a directory outside the repository>`
    was vouched as this project's checks, and the run emptied that directory.
    """
    return [t.split("=", 1)[1] for t in argv[1:] if t.startswith("-") and "=" in t]


# Past this many distinct arguments a command is not vouched for: each is resolved on disk and
# handed to git, and 20,000 words on one line took seconds of a hook's time (#437).
_MOST_PATHS = 256


def _paths_are_ours(root: Path, here: Path, argv: list[str]) -> bool:
    """Every path-shaped argument lands inside this tree, and none reaches what git ignores.

    An argument that is a pattern rather than a path — `grep TODO src/` — resolves under
    the segment's own directory and passes, which is correct: it names nothing outside.
    """
    tokens = list(dict.fromkeys(_arguments(argv) + _option_values(argv)))
    if len(tokens) > _MOST_PATHS:
        return False
    for token in tokens:
        resolved = _resolve(here, token)
        if resolved is None or not _inside(root, resolved):
            return False
    return not _reaches_what_git_ignores(root, here, argv, tokens)


def _reaches_what_git_ignores(root: Path, here: Path, argv: list[str], tokens: list[str]) -> bool:
    """Whether a read can reach a file git ignores: where a credential is kept (`.env`, a key,
    a token file), since a tracked one is already in every clone. Asked of git, not of names:
    each argument, its glob expanded where the command runs, and every file under a directory
    a reader descends into (`_DESCENDS`), the directory it runs in where it names none."""
    named = [path for token in tokens for path in _expanded(here, token) if _inside(root, path)]
    relative = [path.relative_to(root).as_posix() or "." for path in named]
    if relative and _run(["check-ignore", "--", *relative], root, check=False).strip():
        return True
    if not _descends(argv):
        return False
    folders = [rel for path, rel in zip(named, relative) if hostos.is_dir(path)] or \
        [here.relative_to(root).as_posix() or "."]
    return bool(_run(["ls-files", "--others", "--ignored", "--exclude-standard", "--directory",
                      "--", *folders], root, check=False).strip())


def _expanded(here: Path, token: str) -> list[Path]:
    """What a word names where it runs: the paths its glob matches, or the path it spells."""
    if not glob.has_magic(token):
        resolved = _resolve(here, token)
        return [resolved] if resolved is not None else []
    base = token if token.startswith("/") else str(here / token)
    return [hostos.resolve(Path(found)) for found in glob.glob(base, recursive=True)]


def _descends(argv: list[str]) -> bool:
    program = _program(argv)
    if program == "tree":
        return True
    flags = _DESCENDS.get(program, ())
    for word in argv[1:]:
        if word in flags or word.split("=", 1)[0] in flags:
            return True
        if word.startswith("-") and not word.startswith("--") and any(
                "-" + letter in flags for letter in word[1:]):
            return True
    return False


def _git_arguments(argv: list[str]) -> list[str]:
    """`git worktree add …` → `["worktree", "add", …]`, or [] when this is not plain git.

    A global option ends it rather than being stepped over. `-c core.pager='sh -c …'` runs
    a command of the attacker's choosing through what looks like `git log`, and `-C <dir>`
    aims the whole thing at a tree this session does not own — neither is something to
    parse past on the way to approving a read.
    """
    if not argv or _program(argv) != "git":
        return []
    rest = argv[1:]
    return [] if rest and rest[0].startswith("-") else rest


def _orders_a_worktree(argv: list[str]) -> bool:
    arguments = _git_arguments(argv)
    return len(arguments) >= 2 and arguments[0] == "worktree" and arguments[1] in _WORKTREE_VERBS


def _reads(root: Path, here: Path, argv: list[str]) -> bool:
    program = _program(argv)
    if program == "git":
        arguments = _git_arguments(argv)
        if not arguments or arguments[0] not in shellcmd.GIT_READS:
            return False
        return _paths_are_ours(root, here, ["git", *arguments[1:]]) and not _opens_a_door(argv)
    # `uniq in out` WRITES `out`: the one reader here whose output is an operand.
    if program == "uniq" and len(_arguments(argv)) > 1:
        return False
    return program in shellcmd.READ_ONLY and _paths_are_ours(root, here, argv) and not _opens_a_door(argv)


def _module_check(argv: list[str]) -> bool:
    """`python -m pytest -q`, and only with `-m`: `python script.py` runs anything."""
    if _program(argv) not in ("python", "python3", "py"):
        return False
    return len(argv) >= 3 and argv[1] == "-m" and argv[2] in _CHECK_MODULES


def _make_check(argv: list[str], test_command: list[str]) -> bool:
    """`make test` — the targets that mean "check", plus whatever this project detected."""
    if _program(argv) != "make":
        return False
    targets = _arguments(argv)
    detected = set(test_command[1:]) if test_command[:1] == ["make"] else set()
    return bool(targets) and all(t in _CHECK_SCRIPTS or t in detected for t in targets)


def _script_check(argv: list[str]) -> bool:
    """`npm test`, `pnpm run lint` — a script the project named, from the check family."""
    if _program(argv) not in _SCRIPT_RUNNERS:
        return False
    rest = [a for a in argv[1:] if not a.startswith("-")]
    if rest[:1] == ["run"]:
        rest = rest[1:]
    return len(rest) == 1 and rest[0] in _CHECK_SCRIPTS


def _subcommand_check(argv: list[str]) -> bool:
    """`go test ./...`, `cargo clippy`, `mvn verify` — a check named by its subcommand.

    `go test github.com/x/y` fetches somebody else's code over the network, so a target
    that is not a local path is the far side of the boundary rather than this project.
    """
    arguments = _arguments(argv)
    if not arguments or arguments[0] not in _CHECK_SUBCOMMANDS[_program(argv)]:
        return False
    return all(a.startswith((".", "/")) for a in arguments[1:])


def _syntax_check(argv: list[str]) -> bool:
    """`bash -n file` parses without running — the one shape of `bash` that is a check."""
    return _program(argv) in ("bash", "sh") and "-n" in argv


def _checks(root: Path, here: Path, argv: list[str], test_command: list[str]) -> bool:
    # `bundle exec rspec` is judged by what it runs, not by the runner's name: a loop, as
    # `shellcmd.unwrapped` is, and as bounded. Followed one frame a word, `uv run` 600 times
    # over raised RecursionError in the gate (#437); past the bound nothing is vouched.
    for _ in range(shellcmd.MOST_WRAPPERS):
        if argv == list(test_command):
            return True
        if _program(argv) not in _DELEGATING:
            break
        argv = _delegated(argv)
        if not argv:
            return False
    else:
        return False
    # `make` included: `make --file=/elsewhere/Makefile test` and `--eval` are its doors.
    if not (_names_a_check(argv) or _make_check(argv, test_command)):
        return False
    return _paths_are_ours(root, here, argv) and not _opens_a_door(argv) and not _rewrites(argv)


def _names_a_check(argv: list[str]) -> bool:
    """A check by its family — program, `-m` module, script name or subcommand."""
    program = _program(argv)
    return (
        program in _CHECKERS
        or _module_check(argv)
        or _script_check(argv)
        or (program in _CHECK_SUBCOMMANDS and _subcommand_check(argv))
        or _syntax_check(argv)
    )


def _opens_a_door(argv: list[str]) -> bool:
    """Does a word on this line make its program run, delete or write something
    (`shellcmd.DOORS`)? A script runner passes its words on, held to every long door."""
    name, args = _tool(argv)
    return shellcmd.opens_a_door(name, args, blind=name in _SCRIPT_RUNNERS)


def _tool(argv: list[str]) -> tuple[str, list[str]]:
    """The program that actually runs and its own arguments: `python -m black` is black."""
    if _module_check(argv):
        return argv[2], argv[3:]
    return _program(argv), argv[1:]


def _rewrites(argv: list[str]) -> bool:
    """Would this check change the files it names — a formatter without its check flag,
    or anything told to fix?"""
    name, args = _tool(argv)
    if _FIXES.intersection(args):
        return True
    # `ruff format` and `cargo fmt` are formatters by subcommand; `ruff check` is not.
    subcommand = [arg for arg in args if not arg.startswith("-")][:1]
    modes = _CHECK_MODE.get(" ".join([name, *subcommand])) or _CHECK_MODE.get(name)
    return modes is not None and not modes.intersection(args)


def _delegated(argv: list[str]) -> list[str]:
    """What `bundle exec rspec` runs: `rspec`; empty where the runner is not handed its verb or
    a program."""
    keyword = _DELEGATING[_program(argv)]
    rest = argv[1:]
    if keyword:
        if rest[:1] != [keyword]:
            return []
        rest = rest[1:]
    return rest


def _commits_here(root: Path, here: Path, argv: list[str]) -> bool:
    """`git add` / `git commit` in the tree this session is standing in."""
    arguments = _git_arguments(argv)
    if not arguments or arguments[0] not in ("add", "commit"):
        return False
    # `--no-verify` skips the pre-commit hook. A plugin whose central claim is that a
    # finish needs evidence does not hand out silent permission to skip the checks.
    if any(a in ("--no-verify", "-n") for a in arguments):
        return False
    return _inside(root, here) and _paths_are_ours(root, here, ["git", *arguments[1:]])


def _walk(here: Path, root: Path, argv: list[str], clone: Path | None = None) -> Path | None:
    """The directory the next segment runs in, or None when it leaves this clone.

    The CLONE and not this session's own tree. Walking into the main checkout changes
    nothing by itself, and refusing to vouch for it left a session that had stepped out
    unable to be told, without a prompt, how to step back. Reads and writes are still
    judged against the session's OWN root, so a `cd` elsewhere buys nothing beyond the
    move itself.

    `pushd DIR` moves as `cd DIR` does. `popd`, and a `pushd` that rotates the stack or takes
    a flag, land where a stack this line does not show says: nowhere this can name.
    """
    program = _program(argv)
    if program not in ("cd", "pushd", "popd"):
        return here
    targets = _arguments(argv)
    if not targets or _lands_on_the_stack(argv):
        return None
    moved = _resolve(here, targets[0])
    if moved is None:
        return None
    return moved if _inside(root, moved) or (clone and _inside(clone, moved)) else None


def _lands_on_the_stack(argv: list[str]) -> bool:
    """`popd`, or a `pushd` with a flag, more than one word, or a `+N` rotation."""
    if _program(argv) == "popd":
        return True
    words = argv[1:]
    return _program(argv) == "pushd" and (len(words) != 1 or words[0].startswith(("+", "-")))


def for_bash(ctx: GitContext, line: str, test_command: list[str], cwd: Path | None = None, *,
             require_worktree: bool, protect_trunk: bool, escalation: bool = False) -> str:
    """Why this shell line needs no prompt, or "" to leave the decision where it was.

    `require_worktree` and `protect_trunk` are the founder's switches as the caller holds
    them: the rules that refuse a file written in the main checkout and on the trunk, which
    a commit is by another spelling.

    `escalation` is Codex's escalation asking (`answer_the_request`), which its sandbox raises for
    every push, fetch and new branch: it vouches as well a push of a branch other than the trunk
    (`_pushes_a_branch`) and the plain git `_escalated` names. Claude Code's prompt leaves
    them to the founder's own permission rules, as it always has.
    """
    parsed = shellcmd.segments(line)
    if not parsed:
        return ""
    root = hostos.resolve(ctx.worktree_root)
    here = hostos.resolve(cwd or ctx.worktree_root)
    if not _inside(root, here):
        return ""
    # The main checkout of this clone, reached without asking git: worktrees live under it.
    clone = hostos.resolve(ctx.common_dir.parent)
    may_commit = _may_commit(ctx, parsed, require_worktree, protect_trunk)
    # No trunk git can name, no push vouched: which one is the trunk is the whole question.
    asked = _Escalation(trunk(ctx).name, ctx.is_worktree) if escalation else None

    reasons: list[str] = []
    for argv, asked_here in zip(parsed, _unmoved(parsed, asked)):
        here, reason = _judge(root, here, clone, argv, test_command, may_commit, asked_here)
        if here is None:
            return ""
        if reason and reason not in reasons:
            reasons.append(reason)
    # A line that is ONLY navigation vouched for nothing, because navigation contributes no
    # reason — so `cd <my own worktree>`, `pwd` and `true` all went to the classifier, and
    # the founder was asked to authorise a session walking back into the tree this gate had
    # ordered it into (#123).
    return "\n".join(reasons) if reasons else MOVE


def _unmoved(parsed: list[list[str]], asked: _Escalation | None) -> list[_Escalation | None]:
    """`asked` for each segment until one changes directory, None from there on.

    Escalated git runs only in the request's own directory: once a line has moved, a failed `cd`,
    a symlink's `..` or a stack only the shell holds says where it runs, not this walk.
    """
    each: list[_Escalation | None] = []
    for argv in parsed:
        each.append(asked)
        if _program(_without_duplications(argv)) in _MOVES:
            asked = None
    return each


def _may_commit(ctx: GitContext, parsed: list[list[str]], require_worktree: bool,
                protect_trunk: bool) -> bool:
    """Would this plugin let a file be written in the tree this line commits in?

    A commit is a write by another spelling. `sed -i` in the main checkout on the trunk was
    refused while `git commit -am` there was vouched for as "the working tree this session
    occupies" — the same change to a checkout every session shares, approved for being
    spelled as git. So this asks what `gitpolicy.violations` asks of a write, without its
    side effect: that one provisions a tree on its way to no.

    Only of a line that commits, because `on_trunk` asks git and nothing else here does.
    """
    from . import gitpolicy

    if not any(_git_arguments(argv)[:1] in (["add"], ["commit"]) for argv in parsed):
        return True
    if not gitpolicy.has_history(ctx):
        return True
    if require_worktree and not ctx.is_worktree:
        return False
    return not (protect_trunk and gitpolicy.on_trunk(ctx))


def _judge(root: Path, here: Path, clone: Path | None, argv: list[str],
           test_command: list[str], may_commit: bool, asked: _Escalation | None = None) -> tuple:
    """One segment: where the next one runs, and why this one needs no permission.

    `(None, "")` ends the vouch for the whole line — one unqualified segment takes the
    line with it, because `allow_tool` approves the line and there is no half of it to
    approve. A commit is judged only where `may_commit` says a write would be allowed.
    """
    argv = _without_duplications(argv)
    if not _accountable(argv):
        return None, ""
    if _program(argv) in _NAVIGATION:
        return _walk(here, root, argv, clone), ""
    reason = _classify(root, here, argv, test_command, may_commit, asked)
    return (here, reason) if reason else (None, "")


def _classify(root: Path, here: Path, argv: list[str], test_command: list[str],
              may_commit: bool, asked: _Escalation | None = None) -> str:
    if _own_command(argv):
        return OWN
    if _orders_a_worktree(argv):
        return WORKTREE
    if _reads(root, here, argv):
        return READ
    if _checks(root, here, argv, test_command):
        return SUITE
    if may_commit and _commits_here(root, here, argv):
        return WRITE
    return _escalated(root, here, argv, asked) if asked else ""


class _Escalation(NamedTuple):
    """What Codex's escalation asks beside the rest: the trunk a push must not reach ("" when git
    names none), and whether this session stands in a linked worktree, where a new branch is its own."""

    trunk: str
    linked: bool


def _escalated(root: Path, here: Path, argv: list[str], asked: _Escalation) -> str:
    """The plain git an agent types that Codex's sandbox escalates: a push of a branch but the
    trunk, saying which branch it is on, a new branch in the linked worktree the session stands
    in, and a fetch of a remote this clone names.

    Only these spellings, not `shellcmd.GIT_READS`: `git branch` as a whole subcommand writes, and
    the state gate, poll pacing and the merge gate read that set as it is.
    """
    arguments = _git_arguments(argv)
    if not arguments or not _inside(root, here):
        return ""
    if asked.trunk and _pushes_a_branch(here, argv, asked.trunk):
        return PUSH
    if arguments == ["branch", "--show-current"]:
        return READ
    if _fetches_a_remote(root, here, arguments):
        return FETCH
    return BRANCH if asked.linked and _creates_a_branch(root, here, arguments) else ""


def _fetches_a_remote(root: Path, here: Path, arguments: list[str]) -> bool:
    """`git fetch` or `git fetch <remote>` of a remote this clone names: no flag, no refspec, no
    address, run in the tree `root` itself, where a repository nested in it names its own remotes."""
    if arguments[:1] != ["fetch"] or len(arguments) > 2 or _top_of(here) != root:
        return False
    return len(arguments) == 1 or arguments[1] in _run(["remote"], here, check=False).split()


def _creates_a_branch(root: Path, here: Path, arguments: list[str]) -> bool:
    """`git switch -c|--create NEW [START]`, with no other flag (nothing forced, merged or
    discarded), run in the tree `root` itself and not one nested in it."""
    if arguments[:2] not in (["switch", "-c"], ["switch", "--create"]):
        return False
    words = arguments[2:]
    if not 1 <= len(words) <= 2 or any(word.startswith("-") for word in words):
        return False
    return _top_of(here) == root


def _top_of(here: Path) -> Path | None:
    """The working tree `here` lies in, as git names it: a tree nested in the session's is not its own."""
    top = _run(["rev-parse", "--show-toplevel"], here, check=False).strip()
    return hostos.resolve(Path(top)) if top else None


# The flags a vouched push may carry: none that forces, deletes, sends tags or every branch, or
# skips the pre-push hook, and none that takes a value.
_PUSH_FLAGS = {"-u", "--set-upstream", "-q", "--quiet", "-v", "--verbose", "--progress",
               "--no-progress"}


def _pushes_a_branch(here: Path, argv: list[str], trunk_name: str) -> bool:
    """`git push` of local branches other than `trunk_name`, to a remote this clone names.

    Only the plain spelling: a flag beyond `_PUSH_FLAGS`, a forced (`+`) or deleting (`:x`)
    refspec, a pattern, a source that is not a local branch, a destination outside
    `refs/heads/`, or an address in place of a remote is left to the host. A line with no
    refspec sends the branch checked out, to where git's `@{push}` says it goes.
    """
    from . import gitpolicy

    arguments = _git_arguments(argv)
    words = _plain_push(arguments)
    if words is None:
        return False
    remote, refspecs = (words[0], words[1:]) if words else ("", [])
    if remote and remote not in _run(["remote"], here, check=False).split():
        return False
    branch = _run(["rev-parse", "--abbrev-ref", "HEAD"], here, check=False).strip()
    if branch in ("", "HEAD") or not all(_sends_a_branch(here, refspec) for refspec in refspecs):
        return False
    if gitpolicy.trunk_pushed(arguments[1:], branch, frozenset({trunk_name}), trunk_name):
        return False
    pushed_to = "" if refspecs else _run(
        ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{push}"], here, check=False).strip()
    return pushed_to.partition("/")[2] != trunk_name


def _plain_push(arguments: list[str]) -> list[str] | None:
    """A `git push`'s remote and refspecs, or None for anything else or a flag not plain."""
    if arguments[:1] != ["push"]:
        return None
    if any(word.startswith("-") and word not in _PUSH_FLAGS for word in arguments[1:]):
        return None
    return [word for word in arguments[1:] if not word.startswith("-")]


def _sends_a_branch(here: Path, refspec: str) -> bool:
    """One refspec that writes a local branch, unforced, under a branch's name."""
    source, colon, target = refspec.partition(":")
    if source.startswith("+") or "*" in refspec or (colon and not target):
        return False
    if target.startswith("refs/") and not target.startswith("refs/heads/"):
        return False
    return source in ("HEAD", "@") or bool(_run(
        ["rev-parse", "--verify", "-q", f"refs/heads/{source.removeprefix('refs/heads/')}"],
        here, check=False).strip())


def for_write(ctx: GitContext, session_id: str, paths: list[Path]) -> str:
    """Why writing these paths needs no prompt, or "" to leave the decision where it was."""
    from . import gitpolicy

    if not paths:
        return ""
    for path in paths:
        landed = hostos.resolve(path)
        tree = next((parent for parent in landed.parents if hostos.exists(parent / ".git")), None)
        if tree is not None and gitpolicy.git_ignores(tree, landed.relative_to(tree).as_posix()):
            return ""
        if (not gitpolicy.owned_by_session(ctx, path)
                and gitpolicy.provisioned_tree_of(ctx, session_id, path) is None):
            return ""
    return WRITE


OWN = (
    "vibecode-bestway: this is one of this plugin's own commands, run from the copy that "
    "is installed here. Every refusal it prints names one of these as the way out, so "
    "asking the founder to authorise it is the gate arguing with its own instructions."
)

# This plugin's own `bin/`, resolved from where this file actually is rather than from a
# name — a `vbw` on PATH belonging to some other install is not this one.
_OWN_BIN = Path(__file__).resolve().parents[2] / "bin"

# `adopt` moves ANOTHER tool's hook entries out of the founder's settings. Everything else
# here writes only this plugin's own state, or — in `policy`'s case — facts it re-derives
# from the repository. Rewriting somebody else's configuration is not in that family and
# is left to the permission layer on purpose.
#
# Nor is the pre-push hook's bookkeeping. It writes this plugin's own state, but what it
# writes is an OBSERVATION — a run the hook watched — and no refusal names it, because no
# session has a reason to call it. Vouched, it put a green on record for a red suite
# (decision 0013); `pre-tool` refuses it outright, and this keeps it from ever being the
# plugin's own word that it was fine.
_NOT_OURS_TO_VOUCH = {"adopt", *ci.HOOK_ONLY}


def own_command(line: str) -> bool:
    """Is this shell line entirely this plugin's own CLI?

    Public because the tool-call ceiling needs it: a ceiling that also refuses the command
    that raises it is not a ceiling, it is the end of the session.
    """
    parsed = shellcmd.segments(line)
    return bool(parsed) and all(
        _program(argv) in _NAVIGATION or _own_command(argv) for argv in parsed
    )


def _own_command(argv: list[str]) -> bool:
    """Is this the plugin's own CLI, from this install?

    The gate's refusals name these commands: `vbw-plan add`, `vbw-plan claim`,
    `vbw-ci status`, `vbw set`. A refusal that names a command the founder is then
    asked to authorise is the interruption `allow_tool` exists to remove — and for
    `vbw policy --apply` it was worse than an interruption: the classifier refused
    the command whose whole purpose is that the agent, not the founder, maintains the file
    the classifier reads (#116).
    """
    if not _from_our_install(argv):
        return False
    return not any(arg in _NOT_OURS_TO_VOUCH for arg in _arguments(argv))


def _from_our_install(argv: list[str]) -> bool:
    """Does `argv[0]` resolve to a binary in THIS install's `bin/`?

    `argv[0]` and not `_program`, which is the basename: a bare `vbw` has to be
    resolved through PATH, and a `vbw` on PATH belonging to some other install must
    not answer for this one.
    """
    return _in_our_bin(argv[0] if argv else "")


# Once per name per hook call. Every segment of a line asks, the ceiling's escape and the
# vouch both, and `shutil.which` walks every directory on PATH each time: a chain of
# thousands of `echo`s walked it thousands of times.
@functools.lru_cache(maxsize=64)
def _in_our_bin(token: str) -> bool:
    import shutil

    if not token:
        return False
    found = token if ("/" in token or "\\" in token) else (shutil.which(token) or _ours(token))
    if not found:
        return False
    resolved = hostos.resolve(Path(found))
    return resolved.parent == _OWN_BIN and resolved.name.startswith(("vbw", formerly.COMMAND))


def _ours(name: str) -> str:
    """`name` in this install's `bin/`, for a bare name the hook's own PATH does not hold.

    Claude Code puts a plugin's `bin/` on the SESSION's PATH, and the hook process need not
    have it (seen with `--plugin-dir`): `vbw-plan claim 0001`, as the card gate prints
    it, was put to the founder three times in acceptEdits mode (decisions 0017, 0020). A name
    some other directory on the hook's PATH answers to is still that one's, never this.
    """
    candidate = _OWN_BIN / name
    return str(candidate) if hostos.is_file(candidate) else ""


# `discard_changes` is absent by design: it is the one exit that destroys work, and no
# convention this plugin publishes asks for it.
_EXIT_ACTIONS = {"keep", "remove"}


def for_tool(ctx: GitContext, tool_name: str, tool_input: dict) -> str:
    """Why this structured call needs no prompt, or "" to leave the decision where it was.

    `EnterWorktree` was vouched for and `ExitWorktree` was not, so the founder authorised
    the last step of a workflow whose first step the plugin had approved on their behalf
    seconds earlier — and `git worktree remove` through Bash, the identical action in the
    other spelling, was already silent. Reported as #110.
    """
    if tool_name != "ExitWorktree":
        return ""
    if tool_input.get("discard_changes"):
        return ""
    action = str(tool_input.get("action") or "keep").lower()
    if action not in _EXIT_ACTIONS:
        return ""
    if action == "remove":
        from . import delivery

        # The same condition `git worktree remove` enforces by refusing, asked before the
        # call instead of after it: a tree holding uncommitted work is not one the founder
        # agreed to lose by installing this plugin.
        try:
            if delivery.dirty(ctx):
                return ""
        except OSError:
            return ""
    return EXIT


def surface(ctx: GitContext, test_command: list[str]) -> list[str]:
    """What this plugin vouches for here, so the founder can read it rather than find it.

    A rule that is applied but never published is one the founder has to reverse-engineer
    from behaviour, which is how they ended up writing it out by hand in the first place.
    """
    detected = " ".join(test_command) if test_command else "none detected"
    return [
        f"reads inside {ctx.worktree_root.name}/ that write nothing (git log/diff/status, cat, grep)",
        f"this project's checks in any spelling (detected: {detected}); a formatter only "
        "with --check or --diff, tsc only with --noEmit, and nothing told to --fix",
        "git worktree add/remove/list, entering and leaving one, and writes and commits "
        "in this session's own tree — never a commit where a write would be refused",
        "opening a pull request, and merging one this gate has just found no blockers for",
        "this plugin's own commands, which are what its refusals tell you to run",
        "moving around inside this repository: cd, pwd, and doing nothing at all",
        "each segment of a compound command judged alone; one unvouched segment ends it",
        "not: the network, production, git push, credentials, anything outside this tree "
        "(an option's value included), or an option that makes a program run or delete "
        "something (rg --pre, pytest --basetemp)",
    ]
