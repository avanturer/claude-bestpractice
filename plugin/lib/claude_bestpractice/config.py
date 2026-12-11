"""Configuration: detected, not asked for.

Every value here has a working default derived from the repository. A founder who
never writes a config file gets correct behaviour; the file exists only to override a
detection that got it wrong.

Config lives in Tier A (committed) so all worktrees and all sessions agree. Eight
sessions reading different settings is the contradictory-instruction failure this
plugin exists to prevent — which is why every tree reads the MAIN checkout's copy
(`founders_tree`) rather than its own.
"""

from __future__ import annotations

import json
import math
import os
import re
import shlex
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

from . import MARKETPLACE, PLUGIN, hostos, store
from .gitctx import GitContext

CONFIG_NAME = "config.json"

# Ordered by specificity: the first runner whose marker file exists wins.
_TEST_RUNNERS: list[tuple[str, str, list[str]]] = [
    ("pytest.ini", "pytest", ["python3", "-m", "pytest", "-q"]),
    ("pyproject.toml", "pytest", ["python3", "-m", "pytest", "-q"]),
    ("tox.ini", "pytest", ["python3", "-m", "pytest", "-q"]),
    ("Cargo.toml", "cargo", ["cargo", "test", "--quiet"]),
    ("go.mod", "go", ["go", "test", "./..."]),
    ("package.json", "npm", ["npm", "test", "--silent"]),
    ("Makefile", "make", ["make", "test"]),
]

# How much the founder is in the loop. Advisory by construction — no matcher can tell
# "asked a necessary question" from "asked because asking is easier than finding out" —
# so this is injected as context rather than enforced, and it is labelled as such.
#
#   vibecode  the agent does everything it can do itself: finds credentials in the
#             environment, reads the PR, searches the web, decides. The founder is shown
#             outcomes — numbers, a preview, a working feature — and never the diff.
#   pair      the agent proposes before acting on anything structural.
AUTONOMY = ("vibecode", "pair")

@dataclass
class Config:
    # Whether this plugin enforces anything at all here. Off and every gate stands down —
    # the blocking ones silently, on the same turn, without waiting for a restart.
    #
    # It exists because "off" has to mean off. A founder who had asked for the plugin to be
    # switched off for a project watched the worktree gate keep refusing writes and keep
    # provisioning trees for the rest of the session, with `claude-bp set require_worktree
    # off` refusing them from inside the session that was being blocked (#215). A gate with
    # no reachable door is one that gets uninstalled, and an uninstalled gate enforces
    # nothing at all — which is strictly worse than one the founder can silence in a line.
    #
    # Their word, never the session's: this file is on `PROTECTED_STATE`, so the party being
    # gated cannot write it, and `claude-bp set` refuses until they have said the line.
    enabled: bool = True
    test_command: list[str] = field(default_factory=list)
    # One suite per PATH, for the repositories that have more than one. A mobile app and a
    # backend in one tree are two suites, and the backend's says nothing about the app: a
    # branch touching nothing under `backend/` was refused four times over a backend test
    # that failed for the state of a local database, while the jest run that did cover the
    # change was invisible because the gate knew exactly one command (#206).
    #
    #   "test_commands": {"mobile/": "npx jest --ci", "backend/": "make test"}
    #
    # `test_command` above stays what answers for everything no entry here claims.
    test_commands: dict[str, Any] = field(default_factory=dict)
    # Whether a subproject carrying a runner AND test declarations of its own counts as a
    # suite without being named above. On, because this file exists to correct a detection
    # rather than to have one — but it is an inference about somebody's repository layout,
    # and an inference the founder cannot switch off is one they have to live with.
    #
    # Off is the STRICTER setting: the repository-wide command then answers for everything,
    # which is what happened before suites existed. That direction is why this is not an
    # evidence key — a session has nothing to gain by asking for it.
    detect_suites: bool = True
    # Paths the gate's own run skips. Lives HERE, not in pytest.ini: this file is refused
    # to the session by `pre-tool`, so the list is the founder's, while `addopts` in a
    # runner config is one line the gated party can write (#158).
    witness_exclude: list[str] = field(default_factory=list)
    # How many CPUs a suite the Stop gate starts may use, 0 for all of them. A runner sizes its
    # pool by the CPUs it is allowed, so on a 24-thread machine one Stop started 23 jest
    # workers of up to 0.9 GB each, beside six to twelve other sessions doing the same (#267).
    # Four is a gate's share of a machine several sessions finish on at once, not a build's.
    witness_cpus: int = 4
    # A long successful test, build or install output reaches the model as a digest, the
    # whole of it kept on disk where the session can read it (decision 0048). Off hands every
    # output over as Claude Code would.
    compress_output: bool = True
    # An `Edit`, `Write` or `MultiEdit` is followed by the project's own linter on that file, and
    # its findings on the lines the edit wrote reach the session with the result (decision
    # 0112). Off leaves an edit's result as Claude Code made it.
    lint_on_edit: bool = True
    # The least a subagent runs on: a spawn naming a lower tier runs on this one (decision
    # 0051). Haiku's answers to a research question were not good enough to act on, and the
    # founder said so. Empty or `off` lets every spawn run on what it names.
    subagent_min_model: str = "sonnet"
    # No two live sessions on one database. Worktrees isolate files and nothing else, so
    # one session's open transaction blocks every sibling's tests on its locks (#164).
    isolate_databases: bool = True
    # How THIS project brings a database into existence. Empty for the many stacks whose
    # migrations create it on first use. Cannot be guessed: `createdb` is Postgres, and a
    # plugin that hardcodes it breaks on the first repository that is not.
    worktree_setup: list[str] = field(default_factory=list)
    leases_enabled: bool = True
    lease_ttl_seconds: float = 1800.0
    # Off. A ceiling on tool calls catches DURATION, and a runaway is a SHAPE. By count alone an
    # eleven-hour measuring session is indistinguishable from a loop, so the ceiling only ever
    # fired on the wrong one, and when it fired it refused everything including the read that
    # would have shown the result.
    #
    # Kept as a key rather than deleted: somebody may want a ceiling, and a number they
    # chose is a different thing from a number this plugin invented. Any value above zero
    # enforces again.
    max_tool_calls: int = 0
    require_worktree: bool = True
    # A tree whose work is in the trunk and whose cards are all closed removes itself, on
    # the turn that finishes it. On, because the founder asked for it in those terms — "так
    # ничего мы не теряем и меня не будет тыркать она с разрешением" — and because the rule
    # that said to do it by hand was already written and still left fifteen of thirty-eight
    # trees standing over a merged pull request (#220). Off leaves the tree and the naming
    # line that reports it.
    remove_finished_trees: bool = True
    # A background session of this repository that is done, or never got a prompt, two hours
    # after it finished is handed to `claude rm` at a session start. That keeps the conversation
    # in `claude --resume` and refuses what is unsafe (card 0217, #532). fuddy held nine in the
    # Sessions pane until each was removed by hand. Off leaves them listed; `claude-bp sweep`
    # still removes them when asked. Its own switch: a founder who keeps trees is not assumed to
    # want the Sessions list full.
    remove_finished_background_sessions: bool = True
    # Hours a branch may carry commits with no pull request before the board names it. Half
    # a day: long enough that work in progress is not nagged about, short enough that it is
    # still the same day somebody could say what the branch was for. A branch found at 126
    # commits behind the trunk, fixing something that had since been fixed twice, is what
    # this exists to prevent (#220). Zero switches the line off.
    branch_without_pr_hours: float = 12.0
    # Days an open pull request may go without movement before the board names it. Seven,
    # because three sat for a month on the reporting repository and nothing anywhere said
    # so. Zero switches it off.
    pull_request_idle_days: float = 7.0
    # Hours a claimed task may sit untouched before it goes back to the queue. The board's
    # whole claim is that it says what is in flight; a row nobody is working on is that
    # claim being false. Zero switches the sweep off.
    task_idle_hours: float = 24.0
    task_queue_stale_days: float = 21.0
    # Work that changed files while the ledger says nothing is in flight. Same shape as
    # every other Stop demand: satisfied once per session, then never seen again.
    require_task: bool = True
    # Tool calls a session may make before the Stop gate asks it, once, for what only
    # this window knows — the dead end it ruled out, the thing it learned that the diff
    # does not say. Counted on our own record rather than estimated from the transcript,
    # whose format is documented as internal. Forty is a judgement and says so: below it
    # a session has nothing to hand forward and being asked anyway teaches it that this
    # plugin is noise; far above it the ask arrives after the compaction it exists to
    # beat. The cost of the wrong number is one turn, once, and never a failed record —
    # the ask is feedback, not a refusal. Zero switches it off.
    notes_after_calls: int = 40
    block_unfinished_work: bool = True
    autonomy: str = "vibecode"
    protect_trunk: bool = True
    manage_pull_requests: bool = True
    # "local" captures and holds, "auto" also files, "off" does not capture. Not `auto`
    # by default: filing uses the installer's own credentials and posts publicly under
    # their name in a repository they do not own.
    report_defects: str = "local"
    # Test directories are exempt because THIS PLUGIN demands the test. Without them the
    # scope-drift check and the evidence gate deadlock on the most ordinary task there is:
    # "fix the discount handling in src/billing.py" — the agent fixes it, writes the test
    # the Stop gate requires, and is blocked for touching a file the task did not name.
    # Four blocks, then an UNVERIFIED finish, then a permanent `outcome: failed` attempt
    # filed against work that was correct, tested and green. On a first task, unprompted.
    #
    # An earlier round exempted the ARTIFACT (junit.xml) and not the test SOURCE that
    # produces it, which is why the README already boasts of fixing this deadlock while
    # the deadlock was still there.
    #
    # From scope drift ONLY. Read as "cannot break anything" too, this list let a turn
    # whose whole diff was a failing test finish without the suite being run at all;
    # `evidence.material_changes` now never lets a test directory hide a change.
    exempt_paths: list[str] = field(
        default_factory=lambda: [
            ".claude/", "docs/", "README.md", "CHANGELOG.md",
            "tests/", "test/", "spec/", "__tests__/",
        ]
    )
    # This project's own ways to ship to production, by the name a line runs them under: a
    # make target, a script, a package script. Each needs the founder's `+release` as
    # `vercel --prod` does. A name is all a gate can read about a project's script, and
    # `make mobile-ota` and `deploy_standalone.sh` name neither a deploy tool nor
    # production, so both shipped to every user with no word asked.
    release_commands: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "test_command": self.test_command,
            "test_commands": self.test_commands,
            "detect_suites": self.detect_suites,
            "witness_exclude": self.witness_exclude,
            "witness_cpus": self.witness_cpus,
            "compress_output": self.compress_output,
            "lint_on_edit": self.lint_on_edit,
            "subagent_min_model": self.subagent_min_model,
            "isolate_databases": self.isolate_databases,
            "worktree_setup": self.worktree_setup,
            "leases_enabled": self.leases_enabled,
            "lease_ttl_seconds": self.lease_ttl_seconds,
            "max_tool_calls": self.max_tool_calls,
            "require_worktree": self.require_worktree,
            "remove_finished_trees": self.remove_finished_trees,
            "remove_finished_background_sessions": self.remove_finished_background_sessions,
            "branch_without_pr_hours": self.branch_without_pr_hours,
            "pull_request_idle_days": self.pull_request_idle_days,
            "task_idle_hours": self.task_idle_hours,
            "task_queue_stale_days": self.task_queue_stale_days,
            "require_task": self.require_task,
            "notes_after_calls": self.notes_after_calls,
            "block_unfinished_work": self.block_unfinished_work,
            "autonomy": self.autonomy,
            "protect_trunk": self.protect_trunk,
            "manage_pull_requests": self.manage_pull_requests,
            "report_defects": self.report_defects,
            "exempt_paths": self.exempt_paths,
            "release_commands": self.release_commands,
        }


def detect_test_command(root: Path) -> list[str]:
    """Infer how this project runs its tests. Returns [] when nothing is detectable."""
    for marker, runner, command in _TEST_RUNNERS:
        if not hostos.exists(root / marker):
            continue
        if runner == "npm" and not _npm_has_test(root):
            continue
        if runner == "pytest" and marker == "pyproject.toml" and not _has_tests(root):
            continue
        if runner == "make" and not _make_has_test(root):
            continue
        return _in_its_environment(root, list(command))
    if _has_tests(root):
        return _in_its_environment(root, ["python3", "-m", "pytest", "-q"])
    return []


# A uv project's tests run in its own environment, which `python3` is not: `backend/` with a
# `uv.lock` was given `python3 -m pytest -q`, and every test file failed to import its
# dependencies (#282). The lockfile is the project's, so the command never rewrites it.
_UV_PYTHON = ["uv", "run", "--frozen", "python"]


def _in_its_environment(root: Path, command: list[str]) -> list[str]:
    """`command`, started through `uv run` where `root` is a uv project and uv is installed.

    A virtual environment's own interpreter is not named here: this command is baked into a
    hook every worktree of the clone shares, and a path into one tree's `.venv` is wrong in
    every other. The Stop gate's own run, which happens in one tree, uses it (`witness`).
    """
    if command[:1] != ["python3"] or not hostos.is_file(root / "uv.lock") or not shutil.which("uv"):
        return command
    return [*_UV_PYTHON, *command[1:]]


def _npm_has_test(root: Path) -> bool:
    """A package.json with a test script in it — not absent, and not npm's placeholder.

    A package.json without a test script, or with the placeholder that exits 1, is not a
    test command. Its SHAPE is checked rather than assumed, because the file is the
    project's and not ours: `"scripts": ["test"]` and `"test": 1` each raised inside the
    config reader every gate calls first, so one malformed manifest refused every tool
    call in the repository and crashed the command that switches this plugin off.
    """
    try:
        pkg = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    scripts = pkg.get("scripts") if isinstance(pkg, dict) else None
    script = scripts.get("test") if isinstance(scripts, dict) else None
    return isinstance(script, str) and bool(script) and "no test specified" not in script


def _has_tests(root: Path) -> bool:
    """Python test FILES, not merely a directory named `test`.

    A directory called `test` or `tests` says nothing about language. Jekyll, gson and
    guzzle each have one and none of them is Python, and matching on the name alone baked
    `python3 -m pytest -q` into a Ruby project's pre-push hook. pytest exits 5 for "no
    tests ran", so every push out of that repository was refused — permanently, over a
    command naming no file in it. Found by installing into eleven real repositories and
    pushing from each.

    A Python test is what its runners collect (`testcount.a_test_path`) declaring a test.
    """
    from . import testcount

    return testcount.declares(root, ".py")


def _make_has_test(root: Path) -> bool:
    try:
        text = (root / "Makefile").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return any(line.startswith("test:") for line in text.splitlines())


# The type each key must end up as. Kept beside the dataclass rather than derived from
# its annotations, because `str | None` and `list[str]` do not survive introspection on
# 3.9 with postponed evaluation, and a schema that only works on new Pythons is worse
# than one written out.
_EXPECTED: dict[str, type] = {
    "enabled": bool,
    "test_command": list,
    "test_commands": dict,
    "detect_suites": bool,
    "witness_exclude": list,
    "witness_cpus": int,
    "compress_output": bool,
    "lint_on_edit": bool,
    "subagent_min_model": str,
    "isolate_databases": bool,
    "worktree_setup": list,
    "leases_enabled": bool,
    "lease_ttl_seconds": float,
    "max_tool_calls": int,
    "require_worktree": bool,
    "remove_finished_trees": bool,
    "remove_finished_background_sessions": bool,
    "branch_without_pr_hours": float,
    "pull_request_idle_days": float,
    "task_idle_hours": float,
    "task_queue_stale_days": float,
    "require_task": bool,
    "notes_after_calls": int,
    "block_unfinished_work": bool,
    "autonomy": str,
    "protect_trunk": bool,
    "manage_pull_requests": bool,
    "report_defects": str,
    "exempt_paths": list,
    "release_commands": list,
}

_BOOL_WORDS = {
    "true": True, "false": False, "yes": True, "no": False, "1": True, "0": False,
    # The spelling the gates print for the founder to repeat back, because "off" is the
    # word a person uses about a switch and `false` is the word a config file uses.
    "on": True, "off": False,
}

# Keys that decide whether a finish is verifiable, which is the one thing a blocked
# session has a motive to change. No command writes them: `test_command` is detected from
# the project, and where detection is wrong the founder edits `config.json`, which is on
# `PROTECTED_STATE` and therefore theirs alone.
#
# This comment used to name `claude-bp ci` as their owner. That command cannot set them —
# its verbs are fixed and none of them writes config — and the claim had been copied into
# two refusals, so a session told to make finishing verifiable was handed a command that
# errors, by three different messages. Say what is true or say nothing.
EVIDENCE_KEYS = {"test_command", "test_commands"}

# The founder's own words, captured by the hook that reads them and stored where no
# session can write. Tier B by decision 0001: bookkeeping about this clone, not a fact
# about the repository.
SWITCH_REQUESTS = "switch-requests.json"

# A switch with no key in `config.json`. Whether this clone's pushes are gated is a fact
# about the clone — the hook is per-clone and never committed, and so is the decision to be
# rid of it (`ci.declined`) — so its door is `claude-bp-ci off` rather than `claude-bp set`,
# and its key is the founder's word, read here like every other one (decision 0006).
PUSH_GATE = "pre_push"

# The other one: `claude-bp settings rollback` puts the founder's global defaults back and
# stops every apply after it (decision 0117), so only `global_defaults off` from them opens it.
GLOBAL_DEFAULTS = "global_defaults"

# The clone's profile (decision 0197): `full`, everything this plugin does, or `lite`, its
# orchestration without what costs time on every call and every Stop. In Tier B, one file for every
# tree of the clone, so a branch checkout cannot flip it and an older plugin, which never reads it,
# works as full. Switched by `claude-bp profile lite|full` on the founder's line `profile lite` or
# `profile full`, read by `_stand_ins` as one more switch.
PROFILE_FILE = "profile.json"
PROFILE = "profile"
LITE = "lite"
FULL = "full"
PROFILES = (LITE, FULL)

# `leases_enabled off`, `require_worktree: false`, `task_idle_hours = 4`. Deliberately
# narrow: the key is a literal this plugin printed for them to repeat, so there is no
# prose to interpret and no way for an agent to phrase its way into a match.
_SWITCH = re.compile(
    r"\b(?P<key>[a-z][a-z_]{3,31})\s*(?::|=|\s)\s*"
    r"(?P<value>on|off|true|false|yes|no|-?\d+(?:\.\d+)?)\b",
    re.I,
)


# The half for keys whose value is neither a word nor a number: a list of paths, or one
# name out of an enumerated set. Six settable keys are of those types, and for every one
# of them the refusal printed a line this reader could not read back. The founder wrote
# `worktree_setup ['bash', 'infra/scripts/worktree_db_init.sh']` verbatim, restarted the
# window, wrote it again — and the gate asked a third time, with the same line (#166).
#
# Anchored to a whole line, because there is no closed set of values to recognise here:
# the value is whatever the founder was asked to repeat, so it is the LINE that has to be
# theirs. That looseness costs nothing, because recording a request is not the switch —
# `claude-bp set` still refuses unless the value it is being asked to write is the value
# on that line. A stray sentence therefore authorises a change nobody would attempt.
#
# The key has to START the line, after nothing but the marks a list wraps a line in. Our
# own refusal quotes the line mid-sentence ("Ask them, and one line back is enough: …"),
# and a founder pasting that refusal back is showing it, not saying it. The marks that end a
# sentence are left after the value, where the founder's reader sees them: `report_defects
# auto?` asks.
_SWITCH_LINE = re.compile(
    r"(?im)^(?P<lead>[ \t*\-]*)(?P<key>[a-z][a-z_]{3,31})[ \t]*(?::|=|[ \t])[ \t]*"
    r"(?P<value>\S[^\n]*?)(?P<end>[.!?…;\s]*)$"
)


# What a value is wrapped in when it travels through a chat and a shell: backticks from
# our own message, quotes from the `claude-bp set` line the founder copied.
_WRAPPERS = "`\"' \t"

_SPOKEN_TYPES = (list, str)


def _spoken_value(key: str, value: str) -> str:
    """The founder's typing, reduced to what `coerce` will be handed."""
    text = value.strip().rstrip(".!").strip(_WRAPPERS)
    if _EXPECTED.get(key) is not list:
        return text
    if text.startswith("[") and text.endswith("]"):
        # The spelling that shipped before this reader existed, and the one still sitting
        # in the founder's scrollback. Read too, so an upgrade does not answer a line
        # they have already written twice by asking for a third variant of it.
        text = text[1:-1].replace(",", " ")
    return " ".join(word.strip(_WRAPPERS) for word in text.split())


# A switch the founder may have typed, held as one mark while their sentences are read: like
# `+merge`, the literal is one unit, so a dot in a path, the commas of a list or the value
# `no` is not taken for their punctuation or their refusal.
_STAND_IN = "\ue000{}\ue001"
_STOOD_IN = re.compile("\ue000(\\d+)\ue001")
# A clause that is the switch and nothing else, once the marks a line is wrapped in are gone.
_ONLY_A_STAND_IN = re.compile(r"^[\s*\-]*\ue000(\d+)\ue001[\s*.!…;]*$")
# What is left of a message that is nothing but switches: the marks around them.
_ONLY_MARKS = re.compile(r"[\s`>*\-.!…;,]*")


def _stand_ins(text: str) -> tuple[str, list[tuple[str, str]]]:
    """`text` with every switch literal in it stood in for (`_STAND_IN`), and the literals."""
    literals: list[tuple[str, str]] = []

    def stand_in(key: str, value: str) -> str:
        literals.append((key, value))
        return _STAND_IN.format(len(literals) - 1)

    def a_line(found: "re.Match[str]") -> str:
        key = found["key"].lower()
        if key == PROFILE:
            named = _spoken_value(key, found["value"]).lower()
            return found["lead"] + stand_in(key, named) + found["end"] if named in PROFILES \
                else found.group(0)
        if _EXPECTED.get(key) not in _SPOKEN_TYPES or key in EVIDENCE_KEYS:
            return found.group(0)
        return found["lead"] + stand_in(key, _spoken_value(key, found["value"])) + found["end"]

    def a_word(found: "re.Match[str]") -> str:
        key = found["key"].lower()
        return stand_in(key, found["value"].lower()) if _a_switch(key) else found.group(0)

    return _SWITCH.sub(a_word, _SWITCH_LINE.sub(a_line, text or "")), literals


def switches_in(text: str) -> dict[str, str]:
    """Config switches the founder asked for IN THEIR OWN MESSAGE. Usually empty.

    Read by the reader a grant is read by (`approvals_in`): outside anything quoted, in a
    sentence that does not ask, in a clause that does not withhold it. And the switch has to
    BE that clause. Unlike `+merge` it carries no mark of its own — `enabled off` is two
    words of prose as well — so inside a sentence it is a sentence about the switch («I think
    enabled off would be bad»), and our own refusals, which print it mid-sentence, are read
    as what they are (decision 0006: the literal, never their prose).

    The caller hands this the founder's words and nothing else (`founder.switches_said`).
    """
    stood, literals = _stand_ins(text)
    found: dict[str, str] = {}
    for clause in _clauses_said(_unquoted(stood)):
        alone = _ONLY_A_STAND_IN.match(clause)
        if alone:
            key, value = literals[int(alone.group(1))]
            found[key] = value
    return found


def _a_switch(key: str) -> bool:
    """A key the founder throws by saying it: a settable config key, the push gate, or the
    global defaults."""
    return key in (PUSH_GATE, GLOBAL_DEFAULTS) or (key in _EXPECTED and key not in EVIDENCE_KEYS)


# The founder's acceptance of work, in the same store and on the same terms as a switch:
# a literal this plugin printed for them to repeat, recorded from THEIR message where no
# session can write it, and consumed on use.
#
# Four of them, because they authorise different things. `+merge` says a branch has been
# looked at and may land — the assistant then opens, checks and merges on its own, which
# is the whole point. `+release` says one promotion to production may happen, `+migration`
# one destructive statement. Each is spent immediately, so none can become a standing grant.
# A change to a frozen test needs no word: a reviewer judges it (decision 0165). `+nopr` grants
# nothing: it stands down the Stop gate's demand for a pull request on the branch the chat
# was on when it was said, and is kept by that chat (decision 0128).
#
# Read where the founder writes it, in a sentence of theirs as on a line of its own, and as
# many of them as they send in one message (decision 0047). Nothing the model writes reaches
# this: only the founder's own turns pass through `prompt-capture`, and only their own answer
# to a dialog through `pr-opened` (decision 0094).
APPROVE_MERGE = "approve:merge"
APPROVE_RELEASE = "approve:release"
APPROVE_MIGRATION = "approve:migration"
# No pull request for this chat's branch: tokens `branch:chat` (`pullrequest.decline`).
APPROVE_NOPR = "approve:nopr"
# The pull requests one `+merge` accepted when the session it was said to had some open:
# each of them, once, rather than whichever merge came next (`pullrequest.accept_merges`).
MERGE_POOL = "approve:merge:pool"

# A SYMBOL, not the word "ok". The literal was `merge ok`, and the founder of this
# repository writes Russian — so the most natural thing they could say, «мерджи», opened
# nothing, and the refusal answered by asking them to say it in English instead. Adding
# Russian words was the obvious repair and is the wrong one: мерж, мердж, смержи, мержим,
# and every form missed is a refusal in the face of somebody who is certain they allowed
# it (#147). `+` carries no language. The nouns stay because they are already the words
# spoken in both — «мерж», «релиз», «миграция» are these words.
#
# A token of its own: `+merge` and not `+merged`, `a+merge` or `C++merge`. And not the end of
# a name the session chose: «удали ветку feat/+merge» granted a merge, and so did `PATH=+merge`
# and a file called `docs/+merge` in a line of this plugin's the founder pasted back. A colon
# or a full stop in front ends a clause before this is asked, and «итог: +merge» is the word.
#
# The words, each after its `+`, and what each allows: the one list every reader of them is built
# from (`_TOKEN`, `_ONLY_TOKENS`, the transcript's `founder._A_LITERAL`). Spelled again in each,
# a word added to one reader would be heard as a turn and missed when sent mid-turn (#453).
_APPROVAL_KEYS = {
    "merge": APPROVE_MERGE,
    "release": APPROVE_RELEASE,
    "deploy": APPROVE_RELEASE,
    "migration": APPROVE_MIGRATION,
    "nopr": APPROVE_NOPR,
}
APPROVAL_WORDS = tuple(_APPROVAL_KEYS)
# Any one of them, as the alternation a pattern of them is built with.
ANY_APPROVAL_WORD = "|".join(APPROVAL_WORDS)

_TOKEN = re.compile(
    rf"(?<![\w+/\\=@#~-])\+(?P<subject>{ANY_APPROVAL_WORD})(?![\w-])", re.I)

# What the founder quotes rather than says: code, a quotation, a quoted line, something pasted.
# This plugin's own messages put every literal in backticks, so one pasted back is code here.
_QUOTED = re.compile(
    r"```.*?```|`[^`\n]*`|«[^»\n]*»|“[^”\n]*”|„[^“”\n]*[“”]|\"[^\"\n]*\"|^[ \t]*>[^\n]*"
    r"|<pasted_content\b.*?</pasted_content\b[^>]*>",
    re.S | re.M,
)

# A sentence, with the mark that ends it: one ending in `?` asks rather than allows.
_SENTENCE = re.compile(r"[^.!?…;\n]+[.!?…;]*")
# Where a sentence turns from one thing to another, so that «+merge, но релиз не надо» is a
# merge allowed and a release not asked for, rather than both withheld.
_CLAUSE = re.compile(r"[,:—–]|\s(?:но|а|однако|зато|but|however|though|although)\s", re.I)

# The words that keep a token in their clause from being a grant: a refusal, a condition or a
# later time, and a question. «пока не вливай, я не говорил +merge» withheld the merge while it
# ended with the token, and read by the line it allowed one: two unapproved changes reached the
# trunk, one of them nearly shipped beside a neighbouring session's OTA publish (#192).
_WITHHELD = re.compile(
    r"(?<!\w)(?:не|нет|ни|нельзя|рано|стоп|погоди|подожди|отмен\w*|если|когда|после|потом"
    r"|позже|завтра|сначала|ли|зачем|почему|not|no|never|don'?t|doesn'?t|isn'?t|stop|wait"
    r"|hold|cancel\w*|if|when|after|later|once|until|unless|before|tomorrow|why|whether)(?!\w)"
    r"|n't(?!\w)",
    re.I,
)

# The word alone on its lines, as the founder types it under something pasted.
_ONLY_TOKENS = re.compile(rf"^\s*(?:\+(?:{ANY_APPROVAL_WORD})[\s,;.!/]*)+$", re.I)


def approvals_in(text: str) -> dict[str, str]:
    """Acceptances the founder gave IN THEIR OWN MESSAGE. Usually empty.

    Each token counts in a clause of theirs that does not withhold it (`_WITHHELD`), in a
    sentence that does not end in a question, outside anything quoted (`_QUOTED`).

    The caller is responsible for handing this the founder's words and nothing else. A
    grant is the one thing in this plugin that the gated party must never be able to
    write, and the plugin's own voice reaches the prompt reader as an ordinary user turn
    — that road produced #106, #118, #166 and v1.52.0, each time on the task statement.
    Here it lands on the grant, which is decision 0008 inverted by the plugin itself.
    """
    found: dict[str, str] = {}
    for clause in _clauses_said(_unquoted(text)):
        for token in _TOKEN.finditer(clause):
            found[_APPROVAL_KEYS[token["subject"].lower()]] = "yes"
    return found


def _unquoted(text: str) -> str:
    """`text` with what the founder quotes rather than says (`_QUOTED`) blanked, in place."""
    return _QUOTED.sub(lambda quoted: " " * len(quoted.group()), text or "")


def _clauses_said(said: str) -> Iterator[str]:
    """Each clause of `said` the founder says outright: in a sentence that does not end in a
    question, and not withheld (`_WITHHELD`)."""
    for sentence in _SENTENCE.finditer(said):
        if sentence.group().rstrip().endswith("?"):
            continue
        for clause in _CLAUSE.split(sentence.group()):
            if not _WITHHELD.search(clause):
                yield clause


def only_approvals(line: str) -> bool:
    """Whether `line` holds the founder's grant and nothing else."""
    return bool(_ONLY_TOKENS.match(line or ""))


def only_the_founders_word(line: str) -> bool:
    """Whether `line` holds the founder's word, a grant or a switch, and nothing else."""
    return only_approvals(line) or is_only_a_switch(line)


def approved(ctx: GitContext, key: str) -> bool:
    """Has the founder authorised this, in a message of their own? For a word kept by its chat
    (`CHATS_WORDS`), in any chat: a gate asks `holds_word` of the chat in front of it."""
    if key in CHATS_WORDS:
        return holds_word(ctx, key)
    return asked_for(ctx, key) is not None


# How long a gate lets the founder's word land before refusing without it. Their message can
# reach the session before `prompt-capture` has recorded it: twice in a row the first merge
# after `+merge` was refused as unaccepted and the same merge seconds later went through,
# with nothing said in between, and each time the session asked the founder for the word
# again (#232). Only a call that would otherwise be refused pays it, and it stays well inside
# the fifteen seconds the harness gives `pre-tool`, past which the call would go through
# unjudged.
ACCEPTANCE_GRACE = 5.0

# Shortens that wait, and cannot lengthen it. A refusal the suite provokes paid the full
# five seconds for a word nobody was going to send: about four of the fourteen minutes of
# `make check`, and five seconds of every `claude-bp doctor`. Shorter only ever refuses
# sooner, so a session that set it would gain nothing; longer would run `pre-tool` past the
# harness's timeout, where the call goes through unjudged, so it is not accepted.
GRACE_ENV = "CLAUDE_BESTPRACTICE_ACCEPTANCE_GRACE"


def acceptance_grace() -> float:
    """`ACCEPTANCE_GRACE`, or less where `GRACE_ENV` asks for less. Never more."""
    try:
        asked = float(os.environ.get(GRACE_ENV, ACCEPTANCE_GRACE))
    except ValueError:
        return ACCEPTANCE_GRACE
    return min(ACCEPTANCE_GRACE, max(0.0, asked))


def within_grace(check: Callable[[], Any]) -> Any:
    """`check()`, asked again for up to `acceptance_grace()` seconds until it answers."""
    until = time.monotonic() + acceptance_grace()
    while True:
        found = check()
        if found or time.monotonic() >= until:
            return found
        time.sleep(0.2)


def record_switches(ctx: GitContext, asked: dict[str, str]) -> None:
    """Add what the founder asked for to the record every gate reads their word from.

    Read and written under one lock. The file holds every chat's words, and each chat's
    `prompt-capture` wrote back the copy it had read: of 240 switches asked for by six chats
    at once, between 41 and 48 were kept, and the founder is asked again for one that is not.
    """
    if not asked:
        return
    with store.guarded_json(store.tier_b(ctx, SWITCH_REQUESTS), default={}) as box:
        record = box[0] if isinstance(box[0], dict) else {}
        record.update(asked)
        box[0] = record


def asked_for(ctx: GitContext, key: str) -> str | None:
    """The value the founder asked for on this key, or None if they never did."""
    record = store.read_json(store.tier_b(ctx, SWITCH_REQUESTS), default={})
    if not isinstance(record, dict):
        return None
    found = record.get(key)
    return str(found) if found is not None else None


def clear_switch(ctx: GitContext, key: str) -> None:
    """One word authorises one change. Consumed, so it cannot be spent twice."""
    if asked_for(ctx, key) is None:
        return
    with store.guarded_json(store.tier_b(ctx, SWITCH_REQUESTS), default={}) as box:
        if isinstance(box[0], dict):
            box[0].pop(key, None)


# A word kept by the chat it was said to (`pool_word`) where no chat was known: one recorded
# before words were kept so, or from a hook that could not name its chat. Any chat may spend it
# as a `+nopr`. A `+merge`, `+release` or `+migration` with no chat on it is the clone-wide
# one-use word of before 3.0.0, and covers nothing (decision 0201).
ANY_CHAT = "yes"

# The words one chat holds and spends, each a token per chat in its value (`pool_word`): a word
# said to one chat is spent by that chat and by no other (decision 0201, card 0241).
CHATS_WORDS = (APPROVE_MERGE, APPROVE_RELEASE, APPROVE_MIGRATION)
# Where each of them is kept: keys no version before 3.0.0 reads. A session still running one in
# the same clone took any value under the old key for the clone-wide word, merged on another
# chat's, and its `clear_switch` spent every chat's at once. The old keys hold only what those
# versions write, which covers nothing here.
_KEPT_UNDER = {key: f"{key}:chats" for key in CHATS_WORDS}


def _kept_under(key: str) -> str:
    return _KEPT_UNDER.get(key, key)


def pool_word(ctx: GitContext, key: str, chat: str) -> None:
    """Record the founder's word on `key` as said to `chat` (a harness id, or `ANY_CHAT`), beside
    the same word said to other chats: one chat spending its word leaves theirs standing."""
    key = _kept_under(key)
    with store.guarded_json(store.tier_b(ctx, SWITCH_REQUESTS), default={}) as box:
        record = box[0] if isinstance(box[0], dict) else {}
        record[key] = " ".join(sorted(set(str(record.get(key) or "").split()) | {chat}))
        box[0] = record


def holds_word(ctx: GitContext, key: str, chat: str | None = None) -> bool:
    """Does `chat` hold the founder's word on `key` (`pool_word`)? With no chat given, does any
    chat: what a reader that judges no one merge asks. A token naming no chat (`ANY_CHAT`) is
    nobody's."""
    held = set((asked_for(ctx, _kept_under(key)) or "").split()) - {ANY_CHAT}
    return bool(held) if chat is None else bool(chat) and chat in held


def spend_word(ctx: GitContext, key: str, chat: str) -> None:
    """Take `chat`'s word on `key` off the record, and leave every other chat's standing."""
    drop_tokens(ctx, _kept_under(key), {chat})


def drop_tokens(ctx: GitContext, key: str, tokens: set[str]) -> bool:
    """Take `tokens` out of `key`'s value, the key gone with the last of them. Whether any was."""
    if asked_for(ctx, key) is None:
        return False
    with store.guarded_json(store.tier_b(ctx, SWITCH_REQUESTS), default={}) as box:
        record = box[0] if isinstance(box[0], dict) else {}
        held = str(record.get(key) or "").split()
        left = [token for token in held if token not in tokens]
        if len(left) == len(held):
            return False
        if left:
            record[key] = " ".join(left)
        else:
            record.pop(key, None)
        box[0] = record
    return True


def spell(value: Any) -> str:
    """A value written the way the founder is asked to say it back.

    A list used to be spelled with `str()`, so the line the refusal printed was a Python
    repr — `['bash', 'infra/scripts/worktree_db_init.sh']` — which nothing here could read
    back and no shell would carry unquoted (#166).
    """
    if value is True:
        return "on"
    if value is False:
        return "off"
    if isinstance(value, (list, tuple)):
        # An empty list still has to be written as something. The key alone on a line is a
        # sentence about the key, not a value, and neither reader would take it as one.
        return " ".join(str(item) for item in value) or '""'
    return str(value)


def is_only_a_switch(text: str) -> bool:
    """Is this message nothing but the founder's word on a gate?

    `worktree_setup bash infra/scripts/worktree_db_init.sh` is a key and a value. It is
    not a statement of work in any project — but it is long enough and it names a path,
    so it became the session's task, the title of a board card, and the sentence every
    scope-drift refusal quoted back (#166). Both readers see the line; only one keeps it.

    Only recognised keys are struck out. Every English instruction begins with a word and
    continues with others — "update the parser first" has the shape exactly — so a rule
    that blanked any key-shaped line would swallow the statements it exists to protect.
    """
    stood, literals = _stand_ins(text)
    return bool(literals) and not _ONLY_MARKS.sub("", _STOOD_IN.sub("", stood))


def switch_advice(key: str, value: Any) -> str:
    """The one line every gate says instead of naming a file the session cannot write.

    A remedy the session cannot perform is worse than no remedy: the founder is told by
    the assistant that the assistant cannot do it, which reads as the assistant being
    unhelpful rather than the plugin contradicting itself (#108). And a remedy the session
    CAN perform on its own is worse still — this is the switch on a gate, and a session
    that has been blocked four times has every motive to reach for it.

    So the door exists, and the key is the founder's word.
    """
    spelled = spell(value)
    return (
        f"This gate is switched by the founder, not by the session it is enforcing. If they "
        f"want it off, one line from them — `{key} {spelled}` — is the whole of it, and then: "
        f"claude-bp set {key} {shlex.quote(spelled)}"
    )


def coerce(key: str, value: Any) -> tuple[Any, str]:
    """Force a hand-edited value into the shape the code expects, or reject it.

    Returns (value, complaint); an empty complaint means it was accepted. This file is
    edited by a human in a text editor, so the realistic inputs are `"false"` for false,
    `"2000"` for a number, and a bare string where a list belongs. Every one of those
    used to be copied raw onto the dataclass. `"false"` is truthy, so a founder who
    switched leases off still had them on; `"2000"` reached an int comparison inside a
    fail-closed gate and turned one typo into "every tool call in this repository is
    blocked" for every session.
    """
    want = _EXPECTED.get(key)
    if want is None:
        return value, f"unknown key {key!r}"
    coerced = _COERCERS[want](value)
    return (coerced, "") if coerced is not None else (None, f"{key}: expected {_NAMES[want]}, got {value!r}")


def _as_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return _BOOL_WORDS.get(value.strip().lower())
    return None


def _as_number(value: Any) -> float | None:
    # `isinstance(True, int)` is True in Python, so booleans are excluded explicitly:
    # `"max_tool_calls": true` is a mistake, not a request for a ceiling of one.
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    # Finite, or not a number at all. `"inf"`, `"nan"` and `1e999` all parse as floats, and
    # the first whole-number key handed one raised — `int(inf)` is an OverflowError — inside
    # the reader every gate calls first, so every tool call was refused. Where nothing
    # raised it was quieter and no better: an infinite lease never expires, and NaN
    # compares false with everything, so a sweep asked "is this above zero" read it as off.
    return number if math.isfinite(number) else None


def _as_int(value: Any) -> int | None:
    number = _as_number(value)
    return None if number is None else int(number)


def _as_list(value: Any) -> list[str] | None:
    if isinstance(value, list):
        return [str(v) for v in value]
    # A bare string iterates as characters, so `"exempt_paths": "docs/"` silently became
    # five single-letter path prefixes that matched most of the tree.
    if not isinstance(value, str):
        return None
    # Wrappers come off here for the same reason they come off in the reader: this is the
    # end of a line that travelled through a chat and a shell. `""` is how an empty list
    # is written, and it has to arrive as one from both directions.
    return [word for word in (w.strip(_WRAPPERS) for w in value.split()) if word]


def _as_text(value: Any) -> str | None:
    return str(value) if isinstance(value, (str, int, float)) else None


def _as_map(value: Any) -> dict[str, Any] | None:
    """A path-to-command map, with every entry that cannot be one dropped.

    Dropped rather than rejected, because this key is a list of independent statements and
    one malformed entry is not a reason to lose the others — a typo in the third suite must
    not silently take the first two down with it, which is what returning None would do.
    """
    if not isinstance(value, dict):
        return None
    out: dict[str, Any] = {}
    for where, command in value.items():
        if isinstance(where, str) and where.strip() and isinstance(command, (str, list)):
            out[where.strip()] = command
    return out


_COERCERS = {bool: _as_bool, float: _as_number, int: _as_int, list: _as_list, str: _as_text,
             dict: _as_map}
_NAMES = {bool: "true or false", float: "a number", int: "a whole number", list: "a list",
          str: "text", dict: "a map of path to test command"}


def founders_test_command(ctx: GitContext) -> list[str]:
    """`test_command` as the founder wrote it in config.json, or [] where they wrote none.

    Never the detected one `load` fills in for an absent key: that is this plugin's guess
    about the repository, and only the founder's own line speaks for the whole suite.
    """
    raw, _ = _read_config(config_path(ctx))
    value = raw.get("test_command") if isinstance(raw, dict) else None
    coerced, complaint = coerce("test_command", value) if value is not None else (None, "")
    return list(coerced) if coerced and not complaint else []


def load(ctx: GitContext) -> Config:
    """Read the config, repairing what can be repaired and ignoring what cannot.

    A bad value falls back to the default; it never propagates into a gate. Use
    `load_checked` where the complaints should be shown to a human.
    """
    cfg, _complaints = load_checked(ctx)
    return cfg


# One lookup per process and clone. Every gate asks on every tool call, and the answer is a
# `git worktree list` that cannot change while the process lives: the main checkout of a
# clone is wherever its `.git` directory is. None where the clone has no main checkout.
_MAIN_CHECKOUT: dict[str, Path | None] = {}


def founders_tree(ctx: GitContext) -> Path:
    """The checkout whose config and settings speak for every tree of this clone.

    The main one, from whichever tree is asking, as `plan.plan_dir` already resolves it.
    A worktree's copy of `config.json` is its branch's snapshot, and `settings.local.json`
    is in no branch at all, so the founder's word — an edit not yet committed, a `claude-bp
    set`, the local switch — is only ever in the main checkout. Read per tree, `enabled off`
    stood the plugin down there and nowhere a session was working, because sessions work
    in worktrees by default, and the founder's `test_command` gave way to a detected one
    in the Stop gate the same way. The harness reads the local settings file from the main
    checkout for the same reason.

    `git worktree list` names the git directory itself as the main tree of a bare clone and
    of one made with `--separate-git-dir`. Neither is a checkout, so there the tree asking
    is the tree that answers.
    """
    # The main checkout asking is its own answer: no subprocess, and the right answer even
    # where the listing would name a separate git directory instead of it.
    if not ctx.is_worktree:
        return ctx.worktree_root
    key = str(ctx.common_dir)
    if key not in _MAIN_CHECKOUT:
        from . import worktree

        try:
            main: Path | None = worktree.main_checkout(ctx)
        except Exception:  # noqa: BLE001 - an unlistable clone still has its own tree
            main = None
        # A linked worktree is never the main tree; hearing that it is means git could not
        # list the trees, and that answer is this tree's alone, not the clone's.
        if main == ctx.worktree_root:
            return ctx.worktree_root
        _MAIN_CHECKOUT[key] = main if main is not None and hostos.exists(main / ".git") else None
    return _MAIN_CHECKOUT[key] or ctx.worktree_root


def config_path(ctx: GitContext) -> Path:
    """The `config.json` every tree reads — and the one `claude-bp set` writes."""
    return founders_tree(ctx) / store.TIER_A_DIRNAME / CONFIG_NAME


def _shown(ctx: GitContext, path: Path) -> str:
    """A path as a session standing in this tree should read it."""
    try:
        return path.relative_to(ctx.worktree_root).as_posix()
    except ValueError:
        return str(path)


def _read_config(path: Path) -> tuple[Any, str]:
    """The founder's file as it parses, and what is wrong with it when it does not.

    `read_json` answers its default for a missing file and a broken one alike, and here
    those are opposite facts: no file is a founder content with every default, and a broken
    one is a founder whose every key — `enabled` among them — is being ignored in silence.
    A trailing comma was enough, and nothing anywhere said so.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}, ""
    except (OSError, ValueError) as exc:
        return {}, f"{CONFIG_NAME} cannot be read ({exc})"
    try:
        return json.loads(text), ""
    except ValueError as exc:
        return {}, f"{CONFIG_NAME} does not parse ({exc})"


def is_set(ctx: GitContext, key: str) -> bool:
    """Whether the founder wrote `key` at all, where a default and their word mean different
    things: `report_defects` unwritten is decided by who owns the reports' repository."""
    raw, _broken = _read_config(config_path(ctx))
    return isinstance(raw, dict) and key in raw


# Keys of a feature that is gone, read past in silence: an old config.json still holds them, and
# the file is the founder's, committed, so no repair rewrites it (a rewrite left it ` M` in every
# tree). `loop_detect` went with the cycle detector (card 0107), `artifact_globs` with reports
# read as runs (card 0104), `witness_timeout_seconds` with the configurable ceiling (#158), the
# Stop refusals' switches with decision 0144, the stage's with 0143, the cut gates' with 0145.
RETIRED_KEYS = frozenset({
    "loop_detect", "artifact_globs", "witness_timeout_seconds",
    "compare_dependencies", "scope_drift_block",
    "stage_override", "clean_rerun",
    "rules_in_context", "route_search", "commit_conventions", "max_repeat_signature",
    "subagent_fanout", "research_fanout",
})


def load_checked(ctx: GitContext) -> tuple[Config, list[str]]:
    """The config, and every complaint about it a human should be shown.

    Shown on the board and by `claude-bp status`, because a complaint only this function
    could see was one nobody saw.
    """
    raw, broken = _read_config(config_path(ctx))
    raw = raw or {}
    complaints: list[str] = [f"{broken}, so every key is at its default"] if broken else []
    if not isinstance(raw, dict):
        raw = {}
        complaints.append(f"{CONFIG_NAME} is not a JSON object; every value defaulted")

    cfg = Config()
    known = cfg.to_dict()
    for key, value in raw.items():
        if key not in known:
            if key in RETIRED_KEYS:
                continue
            # `$comment` and its kind are notes: JSON has no comments, and this plugin's
            # own hooks.json uses the same convention. Theirs to keep, not to hear about.
            if not key.startswith("$"):
                complaints.append(f"unknown key {key!r} ignored")
            continue
        if value is None:
            continue
        coerced, complaint = coerce(key, value)
        if complaint:
            complaints.append(f"{complaint} — using the default {known[key]!r}")
            continue
        setattr(cfg, key, coerced)

    if cfg.autonomy not in AUTONOMY:
        complaints.append(f"autonomy {cfg.autonomy!r} is not one of {', '.join(AUTONOMY)}; using vibecode")
        cfg.autonomy = "vibecode"

    if not cfg.test_command:
        cfg.test_command = detect_test_command(ctx.worktree_root)
    if profile(ctx) == LITE:
        for key, value in _LITE_TAKES_OFF.items():
            setattr(cfg, key, value)
    return cfg, complaints


# What the harness calls this plugin where enablement is recorded. The plugin name and the
# marketplace name, which is the spelling `enabledPlugins` uses.
PLUGIN_KEY = f"{PLUGIN}@{MARKETPLACE}"

# Every key this plugin has been enabled under. Until 2.0.0 it was `claude-bestpractice`,
# and Claude Code rewrites that key to the current one through the marketplace's `renames`
# map in user, project and local settings, but never in managed settings, and never in a
# file committed on a branch nobody has opened since. A `false` under the old key is still
# the founder's switch, so it still switches the plugin off (decision 0029).
PLUGIN_KEYS = (PLUGIN_KEY, f"{MARKETPLACE}@{MARKETPLACE}")


def switched_off(enabled_plugins: Any) -> bool:
    """Whether an `enabledPlugins` mapping switches this plugin off, under any key it has had."""
    return isinstance(enabled_plugins, dict) and any(
        enabled_plugins.get(key) is False for key in PLUGIN_KEYS
    )


# Where a project records which plugins it wants. Read and never written: this is the
# founder's file and the harness's schema, and a gate that edits the settings deciding
# whether it runs is a gate that decides for itself.
PROJECT_SETTINGS = (".claude/settings.json", ".claude/settings.local.json")


def disabled_for_project(ctx: GitContext) -> str:
    """The project settings file that switches this plugin off, or "" when none does.

    The harness reads `enabledPlugins` when a session starts and keeps running the hooks it
    already loaded, so a founder who switches the plugin off mid-session is refused by it
    for the rest of that session — worktrees provisioned, writes blocked, and the switch
    they just threw having no effect until they restart (#215). Nothing here can unload a
    hook; what it can do is stand down when the answer is written down.

    Asked of the main checkout first, where the founder throws it, and then of the tree
    asking: a copy there is one the harness also reads for a session started in it.
    """
    for root in dict.fromkeys((founders_tree(ctx), ctx.worktree_root)):
        for rel in PROJECT_SETTINGS:
            raw = store.read_json(root / rel, default={})
            if isinstance(raw, dict) and switched_off(raw.get("enabledPlugins")):
                return _shown(ctx, root / rel)
    return ""


def profile(ctx: GitContext) -> str:
    """The clone's profile, `lite` or `full`, read from its file at every call so a running
    session follows a switch at its next one. No file, one that does not parse, or any other name
    is full: what every clone was before profiles existed."""
    kept = store.read_json(store.tier_b(ctx, PROFILE_FILE), default={})
    named = kept.get(PROFILE) if isinstance(kept, dict) else None
    return LITE if named == LITE else FULL


# The built-in agents the hooks module runs on Sonnet when the call names no model, by profile
# (`claude-bp-mod settings`). Under lite a general-purpose agent runs on the founder's own model:
# lite's main session hands its errands out rather than doing them, so they are the work itself.
ON_SONNET = {FULL: ["Explore", "general-purpose"], LITE: ["Explore"]}


# What lite takes off, whatever config.json pins: fuddy's file, written by an older `claude-bp set`
# that saved the whole defaulted view, pins every one of these to its default, so a key the file
# names could not outrank the profile without lite doing nothing there (decision 0197). The rest of
# the file — test_command, release_commands, subagent_min_model — governs lite as it governs full.
_LITE_TAKES_OFF = {"require_worktree": False, "protect_trunk": False, "leases_enabled": False,
                   "block_unfinished_work": False, "compress_output": False,
                   "notes_after_calls": 0, "max_tool_calls": 0}


def enforcing(ctx: GitContext) -> tuple[bool, str]:
    """Whether the gates run here at all, and what switched them off when they do not.

    One answer for every gate, because "off" meaning off in three gates and not in the
    fourth is the shape this is fixing rather than a smaller version of it.
    """
    if not load(ctx).enabled:
        return False, f"`enabled off` in {_shown(ctx, config_path(ctx))}"
    off = disabled_for_project(ctx)
    if off:
        return False, f"{off} switches this plugin off for this project"
    return True, ""


def save(ctx: GitContext, cfg: Config) -> Path:
    path = config_path(ctx)
    store.write_json(path, cfg.to_dict(), mode=0o644)
    return path


def set_key(ctx: GitContext, key: str, value: Any) -> Path:
    """Write one key into the founder's file, and leave every other key as they wrote it.

    `claude-bp set` used to `save` the whole defaulted view: their `$comment` and every key
    this version does not know were deleted, every default was pinned into a committed file
    (`RETIRED_KEYS` reads past what it left), and the DETECTED `test_command` was
    written in as if the founder had chosen it — an evidence key no command may set. On a
    file that did not parse it wrote the defaults over it.

    Raises ValueError, saying what is wrong, rather than write over a file it cannot read.
    Their keys keep their order and a new one goes last, so the change reads as the one
    they asked for.
    """
    path = config_path(ctx)
    raw, broken = _read_config(path)
    if broken:
        raise ValueError(broken)
    if not isinstance(raw, dict):
        raise ValueError(f"{CONFIG_NAME} is not a JSON object")
    raw[key] = value
    store.atomic_write(path, store.dumps(raw, indent=2) + "\n", mode=0o644)
    return path
