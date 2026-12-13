"""The evidence gate: completion is accepted only when the gate itself ran the test suite
against the code as it stands and saw it exit zero. The agent's prose is discarded.

No artifact is trusted: a hand-written JUnit file, an artifact from another project, and
`touch junit.xml` all passed an artifact-based gate. A file saying tests passed is prose.
No model judges: self-report and LLM judges were measured no better than chance-adjacent,
while an independent verifier cut false success to 3%.
No pass cache: every way of keying one answered "the tests pass" without them passing.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any

from . import __version__, freeze, hookio, hostos, plan, redact, store, suites, testcount, witness
from .gitctx import GitContext, quiet_env

# Consecutive Stop blocks before we stop blocking and leave a durable marker instead.
# The platform overrides the hook after 8, so escalating past that just burns turns.
MAX_CONSECUTIVE_BLOCKS = 4


@dataclass
class Artifact:
    path: Path
    mtime: float
    passed: bool
    total: int
    failed: int
    detail: str
    skipped: int = 0
    bound: bool = False
    # The source files the failing tests live in, when the report says. A count answers
    # "is it red"; this answers "red about what", which is what decides whether the
    # failure is the session's change or the tree it is standing in (#220).
    failures: tuple[str, ...] = ()
    # How many of `failed` are ERRORs — a test's setup, teardown or collection broke — rather
    # than assertions that failed, and the first broken test with its message. A count of 37
    # "failing" that were all `psycopg.OperationalError` at setup said nothing about which it
    # was, and the report that did was deleted with the gate's temp directory (#266).
    errors: int = 0
    first: str = ""
    # How many of `failed` broke because a connection to a server the test uses was lost or
    # refused, as the driver or the socket said it (`DISCONNECTED`): the database or service
    # before any of the code under test answered (#289). At setup or in the test's body alike,
    # since pytest's phase says where the connection was first used, not who broke it (#339).
    disconnected: int = 0
    # How many of `failed` FAILED on anything but a lost connection: an assertion, or an
    # exception the code under test raised. The code answered there, so the gate never runs
    # those a second time (decision 0034), and one of them makes the run a verdict (#339).
    answered: int = 0
    # The seconds the report's cases took, by the file it says each lives in (`file=`, which
    # pytest writes under `junit_family=xunit1`): where a heavy suite spends.
    seconds: dict[str, float] = field(default_factory=dict)


@dataclass
class Verdict:
    ok: bool
    reason: str
    artifact: Artifact | None = None
    # Allowed, but the gate witnessed no run: no runner and no command, or a suite longer than
    # the hook lives. Neither block (the founder could never finish) nor pretend: the turn
    # ends saying so, and a merge still asks for a green on its head (card 0104).
    unverified: bool = False
    # The gate's own run this verdict judged (`witness.Witnessed`), where it drove one.
    ran: Any = None
    # Whether that run was the card's tests alone (`the_cards_tests`), which nothing records.
    cards_tests: bool = False


# The reports a run commonly leaves where it runs. Read for the detail of a run this gate made
# (`_judge_green_run`) and to send a failure back to be run (`_passed_since`), never as a run
# itself; and no work of the session's, wherever they appear (`material_changes`).
RUN_REPORTS = (
    "junit.xml",
    "report.xml",
    "test-results.xml",
    "pytest-report.json",
    "test-results/**/*.xml",
    "reports/**/*.xml",
    "target/nextest/**/*.xml",
)


def find_artifacts(root: Path) -> list[Path]:
    seen: dict[Path, None] = {}
    for pattern in RUN_REPORTS:
        for path in root.glob(pattern):
            if hostos.is_file(path):
                seen[hostos.resolve(path)] = None
    return sorted(seen, key=lambda p: p.stat().st_mtime, reverse=True)


def parse_artifact(path: Path) -> Artifact | None:
    """Understand JUnit XML, pytest's JSON report and jest's. Unknown formats are not evidence."""
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None

    if path.suffix == ".json":
        return _parse_json(path, mtime)
    return _parse_junit(path, mtime)


def _parse_junit(path: Path, mtime: float) -> Artifact | None:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return None

    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    if not suites and root.tag != "testsuites":
        return None

    total = failed = skipped = errors = 0
    for suite in suites or [root]:
        errored = int(suite.get("errors", 0) or 0)
        errors += errored
        total += int(suite.get("tests", 0) or 0)
        failed += int(suite.get("failures", 0) or 0) + errored
        skipped += int(suite.get("skipped", 0) or 0)

    # Zero EXECUTED tests is not a pass. Collected-minus-skipped, not collected: one
    # `skipif` on a missing DATABASE_URL turns a whole suite into "2/2 passed" over a
    # run that asserted nothing, and that is an ordinary accident rather than an attack.
    executed = max(total - skipped, 0)
    passed = executed > 0 and failed == 0
    detail = _detail(executed, failed, skipped)
    disconnected, answered = _junit_broken_by(root)
    return Artifact(path, mtime, passed, total, failed, detail, skipped,
                    failures=_junit_failures(root), errors=errors, first=_junit_first(root),
                    disconnected=disconnected, answered=answered, seconds=_junit_seconds(root))


def _junit_seconds(root: "ET.Element") -> dict[str, float]:
    """The seconds the cases took, by the `file` each names; {} where the writer names none."""
    found: dict[str, float] = {}
    for case in root.iter("testcase"):
        where = (case.get("file") or "").strip()
        if not where:
            continue
        try:
            spent = float(case.get("time") or 0)
        except ValueError:
            spent = 0.0
        found[where] = found.get(where, 0.0) + spent
    return found


# What a database driver or a socket says when the connection a test was given is lost or never
# made: libpq's words (psycopg, asyncpg's server messages, SQLAlchemy wrapping either), MySQL's,
# and the OS's. Behind Docker's proxy on WSL the shared database at 5432 dropped connections, and
# 146 tests ERRORed at setup with the first of these, in different files on every run (#289).
DISCONNECTED = re.compile(
    r"(?i)server closed the connection unexpectedly|connection refused|could not connect to server"
    r"|connection reset by peer|SSL SYSCALL error: EOF detected"
    r"|connection to server (?:at|on socket) .{1,200}? failed"
    r"|lost connection to MySQL server|MySQL server has gone away"
    r"|\bConnection(?:Refused|Reset)Error\b")


# What a failed assertion's message starts with as pytest writes it: `AssertionError: ...`, or
# `assert ...` where pytest took the name off a rewritten assert, and `Failed: ...` for
# `pytest.fail`, the test's own verdict. After `failed on setup with "` where a fixture asserted.
# Whatever such a message quotes, the code answered: `assert "Connection refused" not in log` is
# a test about connections, not one that lost its own.
_ASSERTED = re.compile(r'(?:failed on \w+ with ")?(?:(?:AssertionError|Failed)\b|assert\b)')


def _junit_broken_by(root: "ET.Element") -> tuple[int, int]:
    """How many of the run's ERRORs and FAILUREs broke on a lost or refused connection
    (`DISCONNECTED`), and how many FAILUREs on anything else (`Artifact.answered`).

    By what the exception said, never by pytest's phase: a connection opened in a test body
    fails as FAILURE, one opened in a fixture as ERROR (#355). An assertion never counts,
    whatever it quotes (`_ASSERTED`). Read off the message, or the text's last line where a
    writer omits the message; never the traceback, whose source lines may say anything.
    Per element, as the suite's `failures` and `errors` count them.
    """
    disconnected = answered = 0
    for case in root.iter("testcase"):
        for broke in case:
            if broke.tag not in ("failure", "error"):
                continue
            said = broke.get("message") or (broke.text or "").strip().rsplit("\n", 1)[-1]
            if DISCONNECTED.search(said) and not _ASSERTED.match(said):
                disconnected += 1
            elif broke.tag == "failure":
                answered += 1
    return disconnected, answered


def _junit_failures(root: "ET.Element") -> tuple[str, ...]:
    """The files of the failing test cases, from the `file` attribute JUnit writers set.

    Absent in some writers, and then this is empty rather than guessed: a classname is a
    module path in Python, a suite name in Go and a describe block in Jest, and turning one
    into a filename is the kind of inference this plugin does not make about somebody's
    repository.
    """
    out: list[str] = []
    for case in root.iter("testcase"):
        # Found or not, never the element's truth value: an element is falsy when it has
        # no children, which a `<failure>` holding only its message and traceback does not
        # have, so every failing case read as passing and this returned nothing.
        if case.find(".//failure") is None and case.find(".//error") is None:
            continue
        where = (case.get("file") or "").strip()
        if where and where not in out:
            out.append(where)
    return tuple(out)


# How much of the first broken test's message a verdict carries: enough for the exception and
# what it said, never a traceback.
FIRST_CHARS = 300


def _junit_first(root: "ET.Element") -> str:
    """The first broken test case and what broke it, as `classname::name — message`. "" when
    every case passed.

    The message attribute, not the element's text: pytest puts the one line that says what
    happened there ("failed on setup with ...") and the traceback in the text.
    """
    for case in root.iter("testcase"):
        broke = case.find("failure")
        broke = case.find("error") if broke is None else broke
        if broke is None:
            continue
        name = "::".join(part for part in (case.get("classname"), case.get("name")) if part)
        said = " ".join((broke.get("message") or broke.text or "").split())
        return f"{name} — {said}"[:FIRST_CHARS] if said else name[:FIRST_CHARS]
    return ""


def _detail(executed: int, failed: int, skipped: int) -> str:
    if not executed:
        return f"no tests executed ({skipped} skipped)" if skipped else "no tests collected"
    out = f"{executed - failed}/{executed} passed"
    return f"{out}, {skipped} skipped" if skipped else out


def _parse_json(path: Path, mtime: float) -> Artifact | None:
    """pytest's JSON report (`pytest-json-report`), which carries a `summary`, or jest's own."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    summary = data.get("summary")
    if not isinstance(summary, dict):
        return _parse_jest_json(path, mtime, data)
    total = int(summary.get("total") or summary.get("collected") or 0)
    errors = int(summary.get("error", 0))
    failed = int(summary.get("failed", 0)) + errors
    skipped = int(summary.get("skipped", 0)) + int(summary.get("deselected", 0))
    executed = max(total - skipped, 0)
    passed = executed > 0 and failed == 0 and data.get("exitcode", 0) == 0
    return Artifact(path, mtime, passed, total, failed, _detail(executed, failed, skipped), skipped,
                    failures=_json_failures(data), errors=errors)


def _parse_jest_json(path: Path, mtime: float, data: dict) -> Artifact | None:
    """jest's own report, which `jest --json --outputFile=<path>` writes with nothing installed.
    None for JSON that is not one.

    Fields as jest's `formatTestResults` writes them (jest 29.7): a test file that could not
    run has no test and is counted only in `numRuntimeErrorTestSuites`, with `numFailedTests`
    0. Counted here as one broken test each, as pytest counts a collection error, so such a run
    never reads "1/1 passed". `success` is jest's verdict; nothing passes without it.
    """
    try:
        broken = int(data.get("numRuntimeErrorTestSuites") or 0)
        total = int(data["numTotalTests"]) + broken
        failed = int(data.get("numFailedTests") or 0) + broken
        skipped = int(data.get("numPendingTests") or 0) + int(data.get("numTodoTests") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    executed = max(total - skipped, 0)
    passed = executed > 0 and failed == 0 and data.get("success") is True
    return Artifact(path, mtime, passed, total, failed, _detail(executed, failed, skipped), skipped)


def _json_failures(data: dict) -> tuple[str, ...]:
    """The files of the failing tests in a pytest JSON report: the node id up to its `::`."""
    rows = data.get("tests")
    if not isinstance(rows, list):
        return ()
    out: list[str] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("outcome") not in ("failed", "error"):
            continue
        where = str(row.get("nodeid") or "").split("::")[0].strip()
        if where and where not in out:
            out.append(where)
    return tuple(out[:8])


# Where the gate's own runs keep their reports (`witness.KEPT_DIR`), under Tier A and kept out of
# git by `worktree.hide`: a report git can see is uncommitted work to every check that asks git,
# and the merge was refused over one (#261).
REPORTS_DIR = "test-reports"


def _is_exempt(rel: str, exempt: list[str], byproducts: set[str]) -> bool:
    """Whether one changed path can be ignored.

    PREFIX match for exempt paths, never component match (that hid `app/reports/generator.py`).
    A TEST (`testcount.a_test_path`) is exempt from scope drift and nothing else: a change to a
    test is exactly what the suite must answer for.
    A byproduct directory never hides SOURCE: `coverage/` or `reports/` can be a package, and
    only the extension tells them apart; leaning safe costs one extra run.
    A run's report (`RUN_REPORTS`) is matched AS A GLOB, never truncated to a prefix.
    """
    if any(plan.covers(p, rel) for p in exempt) and not testcount.a_test_path(rel):
        return True
    if byproducts & set(rel.split("/")) and not rel.endswith(SOURCE_SUFFIXES):
        return True
    return any(PurePosixPath(rel).match(pattern) for pattern in RUN_REPORTS)


def material_changes(changed: list[str], exempt: list[str]) -> list[str]:
    """Drop paths that cannot break anything.

    The plugin's own state files land in the working tree untracked, so without this
    the gate demands a test run to justify its own bookkeeping — which trains the
    agent that the gate is noise.
    """
    byproducts = {p.rstrip("/") for p in RUN_BYPRODUCTS}
    return [rel for rel in changed if not _is_exempt(rel, exempt, byproducts)]



# POSIX shells report "command not found" this way, and it is the difference
# between "your tests fail" and "your test runner is not installed".
NOT_EXECUTABLE = 127

# Set on every child this gate spawns, and checked before spawning one. The VALUE is a
# per-run nonce, not a flag: a bare `export CLAUDE_BESTPRACTICE_VERIFYING=1` in a shell profile
# would otherwise switch the whole evidence gate off for every session on the machine,
# which is a recursion guard doubling as an off switch.
VERIFYING_ENV = "CLAUDE_BESTPRACTICE_VERIFYING"
NONCE_DIR = "verifying"
_NONCE = re.compile(r"^[0-9a-f]{32}$")


def _issue_nonce(ctx: GitContext) -> str:
    """Mint a token for one verification run and leave it where a child can check it.

    Per-process values never match the child; a bare env flag in a shell profile would switch
    the gate off everywhere. So the token is unguessable, shared, and on disk only while a run
    this gate started is in flight. One file per run, named by its token: one file per clone
    (Tier B is shared by every worktree) let sibling runs overwrite and delete each other's.
    """
    nonce = hashlib.sha256(os.urandom(32)).hexdigest()[:32]
    store.atomic_write(store.tier_b(ctx, NONCE_DIR, nonce), "", mode=0o600)
    retire_stale_nonces(ctx)
    return nonce


def _retire_nonce(ctx: GitContext, nonce: str) -> None:
    store.tier_b(ctx, NONCE_DIR, nonce).unlink(missing_ok=True)


# Past this a token names no run in flight: a Stop hook's whole budget is an hour.
NONCE_LIFETIME = 2 * 3600


def retire_stale_nonces(ctx: GitContext) -> int:
    """Remove the tokens of runs killed before they could retire their own. Returns how many.

    A run killed with its Stop hook never reaches its `finally`, and since decision 0046 that
    is how a run the founder interrupts ends: one machine kept 170 of them.
    """
    now = time.time()
    gone = 0
    for token in store.tier_b(ctx, NONCE_DIR).glob("*"):
        try:
            if now - token.stat().st_mtime > NONCE_LIFETIME:
                token.unlink()
                gone += 1
        except OSError:
            continue
    return gone


def _inside_our_own_run(ctx: GitContext) -> bool:
    """True only for a process this gate spawned, not for anything that set the name."""
    seen = os.environ.get(VERIFYING_ENV, "")
    return bool(_NONCE.match(seen)) and hostos.is_file(store.tier_b(ctx, NONCE_DIR, seen))

# What running a test suite leaves behind. The gate runs the suite itself now, so
# without this the gate creates these files and then reports them to the agent as its
# own scope drift on the next Stop — turning genuinely green work into a durable
# UNVERIFIED record for a mess the gate made.
RUN_BYPRODUCTS = (
    "__pycache__/", ".pytest_cache/", ".mypy_cache/", ".ruff_cache/", ".tox/",
    ".coverage", "htmlcov/", ".nyc_output/", "coverage/", ".gradle/",
)

# Extensions a byproduct directory is not allowed to hide. Not exhaustive by intent —
# every entry here is a language something in this repository is likely to be written in,
# and an extension missing from the list only costs an unnecessary suite run.
SOURCE_SUFFIXES = (
    ".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs",
    ".java", ".kt", ".kts", ".rb", ".php", ".cs", ".swift", ".c", ".h", ".cc",
    ".cpp", ".hpp", ".m", ".mm", ".scala", ".ex", ".exs", ".sql", ".sh",
)


def run_suite(ctx: GitContext, command: list[str], where: Path | None = None,
              seconds: float | None = None) -> tuple[int, str]:
    """Run the tests and record what happened. The gate's own execution IS the evidence.

    `seconds` is what the Stop hook has left and is the only limit: a fixed cap killed a
    five-minute `make test` and reported a missing JUnit file. Running out raises
    `witness.RanOutOfTime`, which the caller turns into the same verdict as a witnessed run
    that outlasted the hook.
    """
    env = dict(os.environ)
    env[VERIFYING_ENV] = _issue_nonce(ctx)
    limit = witness.timeout_for() if seconds is None else max(1.0, seconds)
    try:
        proc = witness.run_bounded(command, where or ctx.worktree_root, env, limit,
                                   witness.cpus_for(ctx), witness.places_for(ctx))
    except FileNotFoundError:
        return -1, f"test command not found: {command[0]}"
    except OSError as exc:
        return -1, f"could not run the test command: {exc}"
    finally:
        _retire_nonce(ctx, env[VERIFYING_ENV])

    tail = hookio.tail_of(proc.stdout + proc.stderr)
    if proc.returncode == NOT_EXECUTABLE:
        # The shell's "command not found". `npm test` exists and exits 127 because
        # vitest is not installed — the suite did not fail, it never ran, and calling
        # that a test failure sends the agent hunting for a bug that is not there.
        return -1, tail
    return proc.returncode, tail


def verify(ctx: GitContext, changed: list[str], command: list[str] | None = None,
           plan: list | None = None, deadline: float | None = None,
           only: list[str] | None = None) -> Verdict:
    """Tier 1: the suite must have actually run, here, on this code, and passed.

    `changed` is passed in so the caller decides what is material and one git call serves the
    gate. With no runner and no `command` nothing is verified, and the verdict says so (card
    0104). `plan` (`suites.for_changes`) is tried first; `command` answers for what it could
    not, so a guessed runner that will not start leaves things no worse (#206).
    `deadline` is the Stop's one clock, shared by the plan and the command; left out, the plan
    starts its own. `only` is the card's tests (`the_cards_tests`): run alone in the covering
    suites of `plan`, recording nothing (decision 0159); where impossible, the whole suite runs.
    The Stop gate alone passes it; `claude-bp verify` (`verify_now`) never does.
    """
    if not changed:
        return Verdict(True, "no changes to verify")

    wide = list(command or ())
    if plan:
        settled = _settled_by_the_plan(ctx, plan, deadline, bool(wide), only)
        if settled is not None:
            return settled
        if any(not suite.path for suite in plan):
            # Already attempted as part of the plan. Running it a second time costs the
            # hook's remaining budget to learn what it just learned.
            wide = []

    if wide:
        bound = _verify_by_running(ctx, wide, deadline)
        if bound is not None:
            return bound

    return Verdict(True, NOTHING_TO_RUN, unverified=True)


# What a finish with no runner to drive and no command to run is told: nothing was verified, and
# the one setting that changes that. No refusal: nothing the session can do here would answer it.
NOTHING_TO_RUN = ("no test runner was found and no `test_command` is set, so nothing was verified: "
                  "`test_command` in .claude/claude-bestpractice/config.json, the founder's to set, "
                  "makes a finish verifiable")


# What every test's run leans on whatever file is named: a lockfile is the environment itself.
LOCKFILES = ("uv.lock", "poetry.lock")
# Files whose pytest section bends every test (`[tool.pytest.ini_options]`, `[tool:pytest]`,
# `[pytest]`): any change to one owes the whole suite, whatever part of it changed.
SHARED_CONFIGS = ("pyproject.toml", "setup.cfg", "tox.ini")


class CardsTestsStopped(witness.FounderSpoke):
    """The founder wrote while the card's tests ran, and the run was stopped: no run of the
    suite, so not one a merge should read as cut short. A whole run the card's tests fell back
    to raises `witness.FounderSpoke` itself, and is recorded as cut short (decision 0044)."""


def the_cards_tests(ctx: GitContext, changed: list[str], plan: list,
                    session_id: str = "") -> list[str]:
    """The files a Stop over uncommitted work runs in place of the whole suite, from the top of the
    tree and sorted; [] where the whole suite is owed (decision 0159).

    The acceptance tests frozen for any card of this tree, or in any tree for a card
    `session_id` holds (`freeze.applying`), plus test files changed since the baseline: still
    on disk, run by the gate's pytest (`witness.SUFFIX`), covered by a suite of `plan` and not
    left out by it (`witness.left_out`). Only over a dirty tree with no red record of this
    branch, every suite driven by the gate's own pytest, and nothing changed that bends every
    test (conftest, test support, runner file, lockfile). No such test: the whole suite runs.
    """
    if _owes_the_whole_suite(ctx, changed, plan):
        return []
    candidates = _tests_of_the_card(ctx, changed, session_id)
    if not candidates:
        return []
    left_out = [witness.left_out(ctx, suite.root(ctx)) for suite in plan]
    picked = sorted(rel for rel in candidates
                    if any(suite.covers(rel) and not _left_out_of(suite, rel, skipped)
                           for suite, skipped in zip(plan, left_out)))
    if _a_suite_left_unrun(plan, changed, picked):
        return []
    return picked


def _a_suite_left_unrun(plan: list, changed: list[str], picked: list[str]) -> bool:
    """Whether a file changed belongs to a suite none of the card's tests is in: `backend/`'s
    test beside an edit to `worker/app.py` would leave the worker's code unrun. A file belongs
    to the deepest suite of `plan` that covers it, and one under none leaves it unrun too."""
    def owner(rel: str) -> str | None:
        return max((suite.path for suite in plan if suite.covers(rel)), key=len, default=None)
    tested = {owner(rel) for rel in picked}
    return any(owner(rel) not in tested for rel in changed)


def _owes_the_whole_suite(ctx: GitContext, changed: list[str], plan: list) -> bool:
    """Whether nothing short of the whole suite answers this Stop: no plan, a clean tree, a red
    record of this branch, a suite another runner answers for, a change that bends every test."""
    if not plan or tree_hash(ctx):
        return True
    entry = red(ctx)
    if entry and _on_this_branch(ctx, entry):
        return True
    if any(witness.detect(suite.root(ctx)) != "pytest" for suite in plan):
        return True
    return any(_bends_every_test(ctx, rel) for rel in changed)


def _bends_every_test(ctx: GitContext, rel: str) -> bool:
    """A conftest or other support file of the tests, a runner's file, a file that may hold the
    runner's section (read by name, not by section: an edit beside it may be to that section),
    a lockfile."""
    support = testcount.a_test_path(rel, ctx) and not testcount.a_test_path(rel, ctx, support=False)
    name = PurePosixPath(rel).name
    return bool(support or freeze.frozen_by_name(rel) or name in LOCKFILES or name in SHARED_CONFIGS)


def _tests_of_the_card(ctx: GitContext, changed: list[str], session_id: str) -> set[str]:
    """The acceptance tests frozen for any card of this tree or held by `session_id`, and the test
    files changed, that the gate's pytest runs and that are still on disk."""
    frozen = [str(rel) for record in freeze.applying(ctx, session_id)
              for rel in record.get("acceptance") or []]
    tests = [rel for rel in changed if testcount.a_test_path(rel, ctx, support=False)]
    return {rel for rel in [*frozen, *tests] if rel.endswith(witness.SUFFIX["pytest"])
            and hostos.is_file(ctx.worktree_root / rel)}



def _left_out_of(suite, rel: str, skipped: list[str]) -> bool:
    """Whether the gate's run of `suite` leaves `rel` out, by what `witness.left_out` named
    (`skipped`, from the suite's directory): `witness_exclude`, or ignored by git."""
    inside = rel[len(suite.path):] if suite.path else rel
    return any(inside == name.strip("/") or inside.startswith(name.strip("/") + "/")
               for name in skipped)


def _settled_by_the_plan(ctx: GitContext, plan: list, deadline: float | None, stand_in: bool,
                         only: list[str] | None) -> Verdict | None:
    """The plan's answer: the card's tests alone where `only` names some and they could be run so,
    and every suite of it otherwise."""
    if only:
        try:
            narrowed = _verify_the_plan(ctx, plan, deadline, False, only)
        except witness.FounderSpoke:
            raise CardsTestsStopped() from None
        if narrowed is not None:
            return narrowed
    return _verify_the_plan(ctx, plan, deadline, stand_in)


def _verify_the_plan(ctx: GitContext, plan: list, deadline: float | None = None,
                     stand_in: bool = False, only: list[str] | None = None) -> Verdict | None:
    """Run the suites this change touched. None when the plan could not answer for them.

    A hard failure settles the turn at once. An unverified answer does not: a later suite may
    be red, and "could not check" vs "broken" is decision 0004. All suites SHARE the Stop's
    deadline; a suite whose turn comes after it is not started (runs are floored at a few
    seconds, which would overrun the hook's kill) but named, and the finish is unverified.
    An unwitnessable suite is weighed by `_plan_answered`; `stand_in` is whether a
    repository-wide command exists to answer for it. With `only`, suites covering none of those
    files are skipped.
    """
    deadline = time.time() + witness.timeout_for() if deadline is None else deadline
    answers: list = []
    unreached: list = []
    unwitnessed: list = []
    for suite in plan:
        mine = _covered_by(suite, only)
        if mine is not None and not mine:
            continue
        if time.time() >= deadline:
            unreached.append(suite)
            continue
        verdict = _verify_one(ctx, suite, deadline, mine)
        if verdict is not None and not verdict.ok:
            return verdict
        (unwitnessed if verdict is None else answers).append((suite, verdict))
    if not _plan_answered(answers, unwitnessed, stand_in):
        return None
    return _plan_verdict(answers, unreached)

def _covered_by(suite, only: list[str] | None) -> list[str] | None:
    """Those of `only` the suite covers; None where the run is not narrowed."""
    return None if only is None else [rel for rel in only if suite.covers(rel)]



def _plan_answered(answers: list, unwitnessed: list, stand_in: bool) -> bool:
    """Whether the suites that ran answer for the plan without the ones that could not start.

    A DETECTED suite that cannot start is a guess and is dropped for the repository-wide command
    (decision 0012): the finish must come out as if nobody had guessed. So when that command has
    already answered here, or none exists, what ran is the answer; only a command not yet run
    is still owed. A DECLARED suite that cannot start is the founder's promise unmet and is
    never dropped: the plan does not answer.
    """
    if not answers or any(suite.declared for suite, _ in unwitnessed):
        return False
    return not unwitnessed or any(not suite.path for suite, _ in answers) or not stand_in


def _plan_verdict(answers: list, unreached: list) -> Verdict:
    """One verdict for a whole plan that passed, as far as it was run.

    An UNVERIFIED answer from any suite carries. A plan of one keeps that suite's own words. A
    suite the deadline left no time for is NAMED with its command: part of a plan passing is
    not the plan passing.
    """
    soft = next((verdict for _, verdict in answers if verdict.unverified), None)
    if unreached:
        missed = "; ".join(f"{suite.label}: `{' '.join(suite.command)}`" for suite in unreached)
        return Verdict(
            True,
            f"NOT RUN — {missed}. The Stop hook's time ran out after {len(answers)} of "
            f"{len(answers) + len(unreached)} suites, so nothing witnessed the files only "
            f"those answer for.\n{(soft or answers[-1][1]).reason[:600]}",
            unverified=True,
        )
    if soft is not None:
        return soft
    if len(answers) == 1:
        return answers[0][1]
    return Verdict(True, "; ".join(f"{suite.label}: {v.reason[:300]}" for suite, v in answers),
                   ran=_runs_together([v.ran for _, v in answers if v.ran is not None]),
                   cards_tests=any(v.cards_tests for _, v in answers))


def _runs_together(runs: list) -> Any:
    """The gate's own runs of several suites as one: their tests and their files' seconds added
    up. None where it drove none."""
    if not runs:
        return None
    timed: dict[str, float] = {}
    for one in runs:
        for rel, seconds in one.timed.items():
            timed[rel] = timed.get(rel, 0.0) + seconds
    return replace(runs[0], executed=sum(one.executed for one in runs), timed=timed)


def _verify_one(ctx: GitContext, suite, deadline: float | None = None,
                only: list[str] | None = None) -> Verdict | None:
    """Witness ONE suite, in its own directory. None when nothing could be witnessed.

    Run every time there is something material: a pass cache was this file's richest source of
    defects, every one a way to say "the tests pass" without them passing. A recorded FAILURE is
    re-asserted instead of re-run, since at worst it refuses an already refused finish; see
    `_standing_failure`.
    """
    if _inside_our_own_run(ctx):
        # Already inside a run this gate started. The suite must never be able to
        # re-enter the gate that launched it: a project whose test command ends in a
        # Stop event would otherwise recurse until something ran out of memory, and the
        # flag was being set on every child without anything ever reading it.
        return None

    tree = tree_hash(ctx)
    standing = None if only is not None else _standing_failure(ctx, suite, tree)
    if standing is not None:
        return standing
    return _run_one(ctx, suite, tree, deadline, only)


def _run_one(ctx: GitContext, suite, tree: str, deadline: float | None = None,
             only: list[str] | None = None) -> Verdict | None:
    """Run ONE suite now, the gate's way, and record what it found. None when nothing could
    be witnessed and the suite has no command of its own to run.

    Apart from `_verify_one` so that a run asked for by name (`verify_now`) is a run, and never
    the failure remembered for `tree` (decision 0013): asking for one is the point, as a report
    of the suite passing already buys one (decision 0034).

    `only` is the card's tests in this suite: pytest is handed those files, and nothing else
    runs in their place — not the suite's own command (None).
    """
    own = _own_code_first(suite.root(ctx), witness.python_for(suite.root(ctx), ctx.worktree_root))
    seconds = None if deadline is None else deadline - time.time()
    # THE RUNNER ITSELF, when one is drivable — not the command the project declares.
    # `make test` and `npm run test` are recipes the agent writes, and every round of
    # verification since round four has forged one. Cutting the wrapper out of the trust
    # path is the only move that ends that, because the count then comes from a report
    # file at a path the recipe has no name for.
    #
    # Under this gate's recursion token like every other run it starts: a suite that fires
    # the Stop gate on this clone — this plugin's own does — would otherwise have the gate
    # it started drive the suite again, one level deeper each time, until the hook's budget
    # ran out. Only the project's own command carried one.
    nonce = _issue_nonce(ctx)
    try:
        seen = (witness.run(ctx, {VERIFYING_ENV: nonce, **own}, suite.root(ctx), seconds)
                if only is None else
                witness.run(ctx, {VERIFYING_ENV: nonce, **own}, suite.root(ctx), seconds, only))
    except witness.RanOutOfTime as killed:
        if only is not None:
            # Nothing is read in place of the card's tests: the whole suite is owed instead.
            return None
        # A suite longer than the hook lives cannot be witnessed here by anyone — the harness
        # kills the process, and no setting can grant time it does not have. Refusing outright
        # left the repository blocked on every turn (#158), so the finish is unverified.
        return _too_long_to_witness(killed.seconds, suite, killed.runner)
    finally:
        _retire_nonce(ctx, nonce)
    if seen is not None:
        return replace(_judge_witnessed(ctx, seen, suite, tree, own, only), ran=seen,
                       cards_tests=only is not None)
    if not suite.command or only is not None:
        # Nothing of its own to start. Only a run asked for by name meets one: a suite the gate
        # plans carries the command it was planned with.
        return None

    try:
        return _verify_by_declared_command(ctx, suite, tree, seconds)
    except witness.RanOutOfTime as killed:
        # The same for the project's own command.
        return _too_long_to_witness(killed.seconds, suite)


# Paths in a failing run's output, by extension. Matched loosely and then checked against
# the filesystem, because the check is what makes it safe: a sentence that happens to read
# like a path is not one if no such file exists. The extension ends at a word boundary, or
# `export.json` was read as a path ending `.js` and `app.tsx` as one ending `.ts`.
_SOURCE_PATH = re.compile(
    r"(?<![\w/.-])((?:[\w.-]+/)*[\w.-]+\.(?:py|js|jsx|mjs|cjs|ts|tsx|go|rb|rs|java|kt|php|cs)\b)"
)


def failing_files(ctx: GitContext, verdict: "Verdict") -> list[str]:
    """The source files a failing verdict is about, repository-relative. Empty if unknown.

    From the report when it said — pytest's JUnit writes `file=` on every case — and
    otherwise from the text of the refusal, which is where a failing run prints them.
    Every candidate has to exist in the tree, so prose is never read as a path.
    """
    found = list(verdict.artifact.failures if verdict.artifact else ())
    found += _SOURCE_PATH.findall(verdict.reason or "")
    out: list[str] = []
    for candidate in dict.fromkeys(found):
        rel = candidate.lstrip("./")
        if rel not in out and hostos.is_file(ctx.worktree_root / rel):
            out.append(rel)
    return out


def not_this_trees_code(ctx: GitContext, failing: list[str], changed: list[str]) -> str:
    """Why a red suite may be nothing to do with this session's change. "" when it is.

    The founder's rule: before blaming the session, check whether the same tests fail on
    origin/main; if not, the tree lags, and that is what to say. Answered by comparing CODE, not
    by running the trunk's suite (a second full run in the longest hook, without dependencies).
    It never claims the trunk is green, which it has not observed. Silent whenever any failing
    file IS in the session's diff: excusing part of a set that includes its own would help ship
    a break. Silent too while any file of the session's diff differs from the trunk.
    """
    from .gitctx import trunk as the_trunk

    trunk = the_trunk(ctx).remote
    files = _none_of_them_mine(failing, changed)
    if not trunk or not files:
        return ""
    differs = _differing_from(ctx, trunk, files)
    moved = [path for path in files if path in differs]
    behind = _behind(ctx, trunk)
    if moved and behind:
        return (
            f"\n  This may not be this session's change: {', '.join(moved[:3])} fails here, is "
            f"not in this session's diff, and differs from {trunk} — and this tree is {behind} "
            f"commit(s) behind it. Bring the tree level before treating the failure as the "
            f"code's: `git merge --ff-only {trunk}` (`git rebase {trunk}` if that is refused), "
            "then run the suite again."
        )
    same = _the_trunks_too(ctx, trunk, [path for path in files if path not in differs], changed)
    if not same:
        return ""
    return (
        f"\n  This may not be this session's change either: {', '.join(same[:3])} fails on code "
        f"identical to {trunk} and is not in this session's diff, so the trunk is red here too. "
        f"Report that rather than chasing it — `git log -1 {trunk} -- {same[0]}` names what last "
        "touched it."
    )


def _the_trunks_too(ctx: GitContext, trunk: str, same: list[str], changed: list[str]) -> list[str]:
    """The failing files identical to the trunk, or none while the session's diff differs from it.

    A test file identical to the trunk fails as easily over code this session changed, and JUnit
    names the test file, never the code it runs, so a red suite over the session's own change was called the trunk's. Only once all of the session's change
    is on the trunk too is such a failure the trunk's.
    """
    mine = [path.replace("\\", "/") for path in changed if path]
    return [] if mine and _differing_from(ctx, trunk, mine) else same


def _none_of_them_mine(failing: list[str], changed: list[str]) -> list[str]:
    """The failing files, or nothing at all when any one of them is the session's own change.

    All or nothing on purpose: excusing one failure out of a set that includes the session's
    would be this gate helping to ship a break.
    """
    mine = {path.replace("\\", "/") for path in changed}
    files = [path for path in dict.fromkeys(failing) if path]
    return [] if any(path in mine for path in files) else files


def _differing_from(ctx: GitContext, trunk: str, files: list[str]) -> set[str]:
    """Which of these files this tree holds differently from the trunk. Empty if unaskable.

    Names read as git writes them with `-z`: whole, unquoted, never split at a space. Split
    on whitespace and quoted, `src/my notes.py` came back as two names and `src/café.py` as
    `"src/caf\\303\\251.py"` — neither matched, and the refusal told the session its failing
    file was "identical to" a trunk it differed from.
    """
    from .gitctx import _run

    try:
        listed = _run(["-c", "core.quotePath=false", "diff", "--name-only", "-z", trunk, "--",
                       *files], ctx.worktree_root, check=False)
    except Exception:  # noqa: BLE001 - a diagnostic line must never fail a verdict
        return set()
    return {name for name in listed.split("\0") if name}


def _behind(ctx: GitContext, trunk: str) -> int:
    """Commits the trunk has that this tree does not. 0 when it cannot be asked."""
    from .gitctx import _run

    try:
        count = _run(["rev-list", "--count", f"HEAD..{trunk}"], ctx.worktree_root, check=False)
    except Exception:  # noqa: BLE001 - see above
        return 0
    return int(count.strip()) if count.strip().isdigit() else 0


def behind_the_trunk(ctx: GitContext) -> str:
    """How far this tree lags the trunk, as a line to add to a failure. "" when it is level.

    A lagging tree runs code the trunk already replaced. Named, not acted on: re-running at the
    trunk is a second full run inside the longest hook, and merging the trunk in is a decision
    about somebody's working tree.
    """
    from .gitctx import trunk as the_trunk

    trunk = the_trunk(ctx).remote
    behind = _behind(ctx, trunk) if trunk else 0
    if not behind:
        return ""
    return (
        f"\n  This tree is {behind} commit(s) behind {trunk}, so some of what just ran is code "
        "the trunk has already replaced. If these tests pass there, the tree is what is stale: "
        f"`git merge --ff-only {trunk}` and run it again before treating the failure as this "
        "session's."
    )


REASSERT_SECONDS = 3600.0

# Which run counts, said wherever the gate says the suite is red. Only a run this plugin makes
# is evidence, and nothing said so: a session refused over the gate's `pytest` in `backend/`
# ran `pytest` there four ways, 10969 passed each time, and the record and the merge refusal
# stood unchanged over every one of them (#287).
WATCHED = ("A run in your own shell is not watched and clears nothing. If the failure is not "
           "the code's — a database, a service, a busy machine — `claude-bp verify` runs it "
           "again where this plugin watches it.")


def _standing_failure(ctx: GitContext, suite, tree: str) -> Verdict | None:
    """The failure already observed for this suite on exactly this tree. None otherwise.

    Not the pass cache this module refuses: a cached failure can only refuse a finish already
    refused on an untouched tree (#206). Bounded so an environmental red cannot be held: a dirty
    tree hashes to nothing; the record must name this suite; past `REASSERT_SECONDS` it runs
    again; the record must be this gate version's own (an upgrade changes the answer, #234); and
    no report of this suite may have passed since (a report clears nothing but buys a run, #266).
    """
    entry = red(ctx)
    if not _the_same_run(entry, suite, tree) or _passed_since(ctx, suite, entry):
        return None
    ran = " ".join(entry.get("command") or ["?"])
    where = "" if not suite.path else f" in {suite.path}"
    return Verdict(
        False,
        f"The suite FAILS on the code as it stands{where}.\n$ {ran}\n"
        f"{str(entry.get('tail') or '').strip()}\n"
        "This is the failure already observed on exactly this tree, so it was not run "
        "again — nothing in the tree has changed since. Change the code and it runs for "
        f"real.\n{WATCHED}",
    )


def _the_same_run(entry: dict | None, suite, tree: str) -> bool:
    """Is this record the same suite, on the same tree, seen recently enough to stand?"""
    if not entry or not tree or not _counted_by_this_gate(entry):
        return False
    if str(entry.get("tree_hash") or "") != tree:
        return False
    if str(entry.get("path") or "") != suite.path:
        return False
    try:
        seen_at = float(entry.get("last_seen") or 0)
    except (TypeError, ValueError):
        return False
    return time.time() - seen_at <= REASSERT_SECONDS


def _passed_since(ctx: GitContext, suite, entry: dict) -> bool:
    """Whether a report this gate reads for `suite`, written after `entry` was last seen,
    says the suite passed."""
    try:
        seen_at = float(entry.get("last_seen") or 0)
    except (TypeError, ValueError):
        return False
    for path in _reports(ctx, suite):
        if _mtime(path) <= seen_at:
            return False
        artifact = parse_artifact(path)
        if artifact is not None:
            return artifact.passed
    return False


def _counted_by_this_gate(entry: dict) -> bool:
    """Whether a record's verdict and counts were reached by the gate that is running now.

    Stamped with the plugin's version, because the version is what an upgrade changes and
    nothing else in a record does. A session started before an upgrade keeps running the
    hooks it started with, so an older gate can write a record after the one-shot repair
    for it has already run; a record with no stamp predates the stamp. Neither is repeated
    as this gate's verdict, and neither holds its own count against this gate's runs.
    """
    return str(entry.get("gate") or "") == __version__


def _too_long_to_witness(seconds: float, suite, runner: str = "") -> Verdict:
    """The suite outran the hook: the finish is unverified, with nothing asked of the session and
    nothing recorded. A green comes from the pre-push hook or `claude-bp verify` (card 0104).

    `runner` is the runner this gate drove, when that is what was stopped. Empty, what was
    stopped is the project's OWN command, `suite.command`, and the lever is different:
    `witness_exclude` only reaches a run the gate builds itself, and naming it for `make test`
    would be naming a switch that is not connected to anything.
    """
    lever = (
        "  `witness_exclude` in .claude/claude-bestpractice/config.json names paths this "
        "gate should skip, if part of the suite is what makes it long."
        if runner else
        f"  `{' '.join(suite.command)}` is the project's own command. `test_commands` in "
        ".claude/claude-bestpractice/config.json can split it into suites by path, so a "
        "change runs only the part it reaches."
    )
    return Verdict(
        True,
        f"This gate's own run was stopped at {int(seconds)}s — longer than the Stop hook "
        "lives, so nothing was verified here. `git push` runs the suite where the pre-push hook "
        "is installed, and so does `claude-bp verify`.\n" + lever,
        unverified=True,
    )


def _reports(ctx: GitContext, suite=None) -> list[Path]:
    """Every report a run left for `suite` (`RUN_REPORTS`), newest first: in the suite's own
    directory — the search follows the suite (decision 0012) — and at the top of the tree."""
    found: list[Path] = []
    for root in dict.fromkeys((_root_of(ctx, suite), ctx.worktree_root)):
        found += find_artifacts(root)
    return sorted(_untracked(ctx, list(dict.fromkeys(found))), key=_mtime, reverse=True)


def _untracked(ctx: GitContext, paths: list[Path]) -> list[Path]:
    """`paths` less the files git tracks: a tracked report is the repository's, not a run's.

    A checkout gives a tracked file a fresh mtime, so a `backend/test-results.xml` committed
    two months earlier, holding one failure, read as the newest report on the suite it was
    about, and a passing one would have read as a run nobody made.
    """
    from .gitctx import _run

    root = hostos.resolve(ctx.worktree_root)
    inside: dict[Path, str] = {}
    for path in paths:
        with contextlib.suppress(ValueError):
            inside[path] = path.relative_to(root).as_posix()
    if not inside:
        return paths
    listed = _run(["--literal-pathspecs", "ls-files", "-z", "--", *inside.values()], root,
                  check=False)
    tracked = set(listed.split("\0"))
    return [path for path in paths if inside.get(path) not in tracked]


def _mtime(path: Path) -> float:
    """When `path` was written, or 0.0 for a file gone since it was found."""
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _declared(ctx: GitContext, root: Path, runner: str = "") -> int:
    """The tests the tree under `root` declares, less what the gate's own run leaves out —
    what the founder excluded and the test files git ignores (`witness.left_out`) — so the
    count expects their absence. Only those `runner` runs where one of the gate's own is
    named (`witness.SUFFIX`), every language otherwise."""
    suffix = witness.SUFFIX.get(runner)
    return testcount.count_tree(root, witness.left_out(ctx, root), {suffix} if suffix else None)


def _verify_by_running(ctx: GitContext, command: list[str],
                       deadline: float | None = None) -> Verdict | None:
    """Witness the REPOSITORY'S OWN command. None when nothing could be witnessed.

    One suite covering everything, which is what a single-project repository has and what
    answers for whatever no scoped suite claimed — by `deadline`, when a plan has already
    spent part of the Stop's time.
    """
    return _verify_one(ctx, suites.Suite("", tuple(command), True), deadline)


def _verify_by_declared_command(
    ctx: GitContext, suite, tree: str = "", seconds: float | None = None
) -> Verdict | None:
    """Fall back to the command the PROJECT declares, when no runner is drivable.

    Weaker by construction and known to be: everything this reads — the exit code, the
    output, any artifact — is written by a process whose recipe the agent controls.
    The count checks downstream are what is left when the wrapper cannot be cut out.
    """
    command = list(suite.command)
    started = time.time()
    code, tail = run_suite(ctx, command, suite.root(ctx), seconds)
    if code == -1:
        # Cannot witness. Say so and fall back rather than wedging the session:
        # an unrunnable command is a setup problem, not evidence of a bug.
        return None

    missing = _missing_runner(code, tail, command)
    if missing:
        # A DETECTED suite is a guess, and a guess whose runner is not installed must not
        # make a finish harder than it was before anybody guessed — the repository-wide
        # command answers for those files instead. A DECLARED one is the founder's promise
        # about how these files are tested, and a broken promise is worth refusing.
        if not suite.declared:
            return None
        # NOT recorded as a red suite: nothing about the code was observed, and filing it
        # as a failure would leave a ledger entry that no amount of fixing the code clears.
        return Verdict(
            False,
            f"Could not run the suite for {suite.label} — {missing}.\n$ {' '.join(command)}\n{tail}\n"
            "This is an environment problem, not a code failure. Fix the runner, then the "
            "gate can judge the code.",
        )

    if code != 0:
        record_red(ctx, command, tail, suite, tree)
        return Verdict(
            False,
            f"The suite FAILS on the code as it stands{'' if not suite.path else f' in {suite.path}'}."
            f"\n$ {' '.join(command)}\n{tail}" + behind_the_trunk(ctx) + f"\n{WATCHED}",
        )
    # Judge FIRST, record after. Exit 0 is not the verdict — a suite where every test
    # skipped, or one whose runner printed "1 failed" behind a swallowed status, both
    # arrive here with code 0. Writing the green record before asking those questions
    # meant the two most common fake greens each cleared the red ledger on their way to
    # being refused, so the refusal was correct and the state it left behind was a lie.
    verdict = _judge_green_run(ctx, command, tail, started, suite)
    if not (verdict.ok and not verdict.unverified):
        return verdict

    # `clear_red` returns whether it accepted this run as covering the recorded failure,
    # and that return value was DISCARDED. So a run judged too narrow to clear the red
    # record still stamped `last-green.json` — the file `claude-bp ship` reads to tell
    # the founder "Tests: green (observed by the gate)". The gate refused and reassured
    # in the same breath, which is what turned a two-step evasion into a one-step one.
    #
    # A green record now means exactly what the red record's absence means, or it is not
    # written at all.
    if clear_red(ctx, command, _executed_from_output(tail), suite) or _no_red_of_this_branch(ctx):
        record_green(ctx, command, suite, tree)
    return verdict


def _judge_witnessed(ctx: GitContext, seen: witness.Witnessed, suite=None, tree: str = "",
                     env: dict[str, str] | None = None, only: list[str] | None = None) -> Verdict:
    """A run this gate drove itself. The only path here that reads no project-authored number.

    `env` is what the run was started with, so that where a package imports from is asked
    of the same environment that imported it. `only` is the card's tests, where the run was of
    those files alone: judged the same way, held to what those files declare, and recorded
    nowhere — a red, a green or a run of part of the suite would be read as the suite's.
    """
    command = [seen.runner]
    root = _root_of(ctx, suite)
    if seen.lost_connection:
        return _lost_its_connection(ctx, seen)
    broke = _red_of(ctx, seen, suite, tree, only)
    if broke is not None:
        return broke
    if seen.executed == 0:
        return Verdict(
            False,
            f"{seen.runner} ran and executed NOTHING — every test skipped, or none "
            f"collected. A run that asserts nothing is not evidence.\n{seen.tail}",
        )
    # Before the count: a run of code that is not this tree's clears no record, and the
    # count may clear one (`_short_of_the_tree`).
    shadow = _shadowed_package(root, env, witness.python_for(root, ctx.worktree_root))
    if shadow:
        name, elsewhere = shadow
        return Verdict(
            True,
            f"{seen.runner} passed {seen.executed} test(s), but `import {name}` resolves to "
            f"{elsewhere} — outside this worktree. The suite ran against code that is not "
            "the code here, so a passing run says nothing about this tree. Usually a stale "
            "editable install: `pip install -e .` from this directory fixes it.",
            unverified=True,
        )
    if only is not None:
        return _the_cards_tests_judged(ctx, seen, only)
    short = _short_of_the_tree(ctx, seen, suite)
    if short is not None:
        return short

    if clear_red(ctx, command, seen.executed, suite) or _no_red_of_this_branch(ctx):
        record_green(ctx, command, suite, tree)
    return Verdict(True, f"{seen.executed} test(s) run by the gate itself via {seen.runner}"
                         + _recovered(seen))

def _red_of(ctx: GitContext, seen: witness.Witnessed, suite, tree: str,
             only: list[str] | None) -> Verdict | None:
    """The refusal of a run that broke, recorded red unless it was of the card's tests alone;
    None where it did not break."""
    if seen.ran_nothing or not (seen.failed or seen.returncode != 0):
        return None
    if only is None:
        record_red(ctx, [seen.runner], seen.tail, suite, tree, executed=seen.executed)
    # What ran, by name: these are the tests changed here as well as a card's, and a chat that
    # held no card was told its card's tests failed (card 0141).
    what = f"The run of {_named(only)} FAILS" if only is not None else "The suite FAILS"
    root = _root_of(ctx, suite)
    return Verdict(
        False,
        f"{what} on the code as it stands — {seen.failed} failing of "
        f"{seen.executed} run by the gate itself with {seen.runner}."
        f"{_what_broke(seen)}\n{seen.tail}" + behind_the_trunk(ctx) + f"\n{WATCHED}",
        artifact=Artifact(ctx.worktree_root / seen.kept if seen.kept else root, 0.0, False,
                          seen.executed, seen.failed, _detail(seen.executed, seen.failed, 0),
                          failures=seen.failures),
    )



def _named(files: list[str]) -> str:
    """Test files as a refusal names them: the first three, and how many more."""
    more = f" and {len(files) - 3} more" if len(files) > 3 else ""
    return ", ".join(files[:3]) + more


def _the_cards_tests_judged(ctx: GitContext, seen: witness.Witnessed, only: list[str]) -> Verdict:
    """A pass of the card's tests alone: UNVERIFIED where the run fell short of what those files
    declare (a skip mark, a declaration deleted after it), as a run of the suite is held to the
    tree. Never held to the ceiling above the count: one parametrised declaration is forty cases,
    and in a file or two that is no forgery but the ordinary case, the count being the gate's own
    report's. Records nothing."""
    declared = testcount.declared_in([ctx.worktree_root / rel for rel in only])
    if declared and testcount.shortfall(declared, seen.executed) >= testcount.NARROW_RUN_SHORTFALL:
        return Verdict(
            True,
            f"{seen.runner} passed {seen.executed} test(s) of the card's tests, but "
            f"{', '.join(only[:8])} declare {declared}. Something skipped or removed them, so "
            f"this is not a witnessed pass of the card's tests.\n{seen.tail}",
            unverified=True,
        )
    return Verdict(True, f"{seen.executed} test(s) of the card's tests run by the gate itself via "
                         f"{seen.runner}" + _recovered(seen))


def _lost_its_connection(ctx: GitContext, seen: witness.Witnessed) -> Verdict:
    """The gate's own run, in which every test that broke lost a connection to a server it uses,
    or had it refused, at setup or in its body, and did again when run on its own: no verdict
    on the code (decisions 0067, 0097).

    Filed red, it held a merge the founder had said `+merge` to, and only a pass on a database
    that kept dropping connections could clear it: three runs of the same tree broke 1, 150 and
    146 times, in different files each time, and the project's own run on its own database
    passed 11162 (#289). Nothing is filed red and nothing green: those tests ran nowhere, so the
    finish is UNVERIFIED, which the founder's `+merge` decides (decision 0010).
    """
    again = (", and broke the same way when the gate ran them again on their own"
             if seen.reproduced else "")
    first = f"\n  first: {seen.first}" if seen.first else ""
    kept = f"\n  the gate's report: {seen.kept}" if seen.kept else ""
    return Verdict(
        True,
        f"{seen.runner} could not judge the code: all {seen.failed} test(s) that broke did so "
        f"before the code answered, because a connection to a server they use was lost or refused"
        f"{again}. {seen.executed - seen.failed} of {seen.executed} passed.{first}{kept}\n"
        "That is the database or service, not the code, so no red record is filed. Those tests "
        "ran nowhere, so this finish is UNVERIFIED and the founder's `+merge` decides it. Once "
        "the server answers, a later finish runs them again."
        + behind_the_trunk(ctx) + f"\n{seen.tail}",
        unverified=True,
    )


def _short_of_the_tree(ctx: GitContext, seen: witness.Witnessed, suite=None) -> Verdict | None:
    """Why a pass of the gate's own run is not a witnessed pass of the suite; None when it is.

    The tree-count floor applies here too: without it `addopts = -k "not price"` passed the
    strongest path. Held to the tests its runner runs: a run short of the tree is narrowed; one
    whole for its runner in a tree that also declares another runner's tests clears its own red
    record (#290) but writes no green, since the other tests ran nowhere and a push would skip
    its run on that green.
    """
    root = _root_of(ctx, suite)
    declared = _declared(ctx, root)
    if not declared or testcount.plausible(declared, seen.executed):
        return None
    own = _declared(ctx, root, seen.runner)
    if not own or not testcount.plausible(own, seen.executed):
        held = f" in {witness.SUFFIX[seen.runner]} files" if own else ""
        return Verdict(
            True,
            f"{seen.runner} passed {seen.executed} test(s), but this tree declares "
            f"{own or declared}{held}. Something narrowed the run — an `addopts` filter, a "
            f"`testpaths` entry, a marker — so this is not a witnessed pass of your suite."
            f"\n{seen.tail}",
            unverified=True,
        )
    cleared = clear_red(ctx, [seen.runner], seen.executed, suite)
    record = (": the run that went red has passed, and its red record is cleared" if cleared
              else "")
    return Verdict(
        True,
        f"{seen.runner} passed {seen.executed} test(s), and this tree declares {own} in "
        f"{witness.SUFFIX[seen.runner]} files{record}. The tree also declares "
        f"{_tests_it_does_not_run(ctx, root, seen.runner)}, which {seen.runner} does not run "
        f"and nothing here witnessed, so this is not a witnessed pass of your suite.\n{seen.tail}",
        unverified=True,
    )


def _tests_it_does_not_run(ctx: GitContext, root: Path, runner: str) -> str:
    """The tests under `root` that `runner` does not run, as a verdict names them: how many, and
    in which files."""
    others = {suffix: count for suffix, count
              in testcount.per_suffix(root, witness.left_out(ctx, root)).items()
              if suffix != witness.SUFFIX.get(runner)}
    if not others:
        return "tests in other languages"
    return f"{sum(others.values())} test(s) in {', '.join(sorted(others))} files"


def _recovered(seen: witness.Witnessed) -> str:
    """What a passing verdict says about the ERRORs its run had and a second run did not."""
    if not seen.recovered:
        return ""
    return (f". {seen.recovered} of them ERRORed in its first run or lost a connection to a "
            "server there, and passed when it ran them again on their own, so they are not "
            f"counted as the code failing. First: {seen.first}")


def _what_broke(seen: witness.Witnessed) -> str:
    """The lines a red verdict of the gate's own run adds before the output: the first test
    that broke, what the errors did when run again, and where the run's report was kept.

    The output's tail was all a refusal carried, and 37 ERRORs in three files the branch never
    touched read there exactly like 37 failed assertions — while the one file that said which
    it was had been deleted with the gate's temp directory (#266).
    """
    lines = [f"  first: {seen.first}"] if seen.first else []
    if seen.errors and seen.errors == seen.failed:
        again = (", and they broke again when the gate ran them a second time on their own"
                 if seen.reproduced else "")
        lines.append(f"  All {seen.failed} are ERRORs — a test's setup, teardown or collection "
                     f"broke — not failed assertions{again}.")
    if seen.kept:
        lines.append(f"  the gate's report: {seen.kept}")
    return "".join(f"\n{line}" for line in lines)


def _root_of(ctx: GitContext, suite=None) -> Path:
    """The directory a suite's numbers are counted in: its own, or the whole worktree."""
    return ctx.worktree_root if suite is None else suite.root(ctx)


def _own_code_first(root: Path, python: list[str] | None = None) -> dict[str, str]:
    """The environment that makes a run import this tree's packages. {} when it already does.

    A virtualenv shared by several worktrees carries one editable install, and it points at
    one of them. The session ran its suite with `PYTHONPATH=<tree>/src`, as the project's own
    recipe does, and 5373 passed; the gate ran bare `pytest` in the same tree, imported the
    other tree's copy, and filed the branch UNVERIFIED over its own run, on every Stop (#246).
    Only where a package here does import from elsewhere: a tree that already imports itself
    is run exactly as before, installed package data and built extensions included.
    """
    if _shadowed_package(root, python=python) is None:
        return {}
    first = [str(home) for home in _package_homes(root)]
    already = os.environ.get("PYTHONPATH", "")
    return {"PYTHONPATH": os.pathsep.join(first + ([already] if already else []))}


def _package_homes(root: Path) -> list[Path]:
    """The directories here that hold importable packages: `root`, `root/src`, or both."""
    return [parent for parent in (root, root / "src") if _packages_in(parent)]


def _packages_in(parent: Path) -> list[str]:
    try:
        entries = sorted(parent.iterdir())
    except OSError:
        return []
    return [entry.name for entry in entries
            if hostos.is_file(entry / "__init__.py") and not entry.name.startswith((".", "_"))
            and not testcount.a_test_path(f"{entry.name}/__init__.py")]


def _shadowed_package(root: Path, env: dict[str, str] | None = None,
                      python: list[str] | None = None) -> tuple[str, str] | None:
    """A package that exists here but imports from somewhere else. Name and where.

    Asked of `python`, the suite's interpreter (`witness.python_for`), where the caller has it;
    the gate's own interpreter answers for a different `sys.path`. A `.pth` from an unrelated
    editable install put another copy first and a real regression pushed green. The gate runs
    only in the working tree, and a library is what gets pip-installed. One interpreter start
    per top-level package, before the gate's run and again on its green path.
    """
    candidates = [name for parent in (root, root / "src") for name in _packages_in(parent)]

    for name in candidates[:3]:
        proc = subprocess.run(
            [*(python or [sys.executable]), "-c",
             f"import {name},os;print(os.path.dirname({name}.__file__))"],
            capture_output=True, encoding="utf-8", errors="surrogateescape",
            cwd=str(root.parent), timeout=60, env={**os.environ, **(env or {})},
        )
        where = proc.stdout.strip()
        if proc.returncode != 0 or not where:
            continue
        try:
            hostos.resolve(Path(where)).relative_to(hostos.resolve(root))
        except ValueError:
            return name, where
    return None


def _first_artifact(root: Path) -> Artifact | None:
    for path in find_artifacts(root):
        artifact = parse_artifact(path)
        if artifact:
            return artifact
    return None


def _judge_by_counts(
    ctx: GitContext, command: list[str], tail: str, executed: int | None = None, suite=None
) -> Verdict:
    """Exit 0 was reported. Did anything actually run?

    Three answers, and the middle one is the one that kept being lost: a countable
    number of tests ran, zero ran, or the output said nothing countable at all.
    """
    if executed is None:
        executed = _executed_from_output(tail)
    if executed == 0:
        return Verdict(
            False,
            "The suite exited 0 but EXECUTED NOTHING — every test was skipped, or none was "
            f"collected.\n$ {' '.join(command)}\n{tail}\n"
            "A run that asserts nothing is not evidence. Make the tests runnable here.",
        )

    # -1 is "the output said nothing I can count", and it was being treated as a pass.
    # That is the same mistake as trusting the exit code, one level down: `go test ./...`
    # prints "[no test files]" and exits 0 after the agent deletes the failing test; a
    # Makefile recipe of `true` exits 0 having run nothing; a recipe that only `printf`s
    # a junit.xml exits 0 having run nothing. All three read as -1, all three were
    # certified green, and all three DELETED the red-suite ledger on the way.
    #
    # Allowed, because plenty of legitimate runners print nothing this can parse and
    # blocking them would make the gate unusable. But `unverified` — so it cannot clear
    # a red record and cannot write a green one, which is what turned "I could not tell"
    # into "I checked and it passed" on every surface the founder reads.
    if executed < 0:
        return Verdict(
            True,
            f"suite run by the gate: exit 0, but its output reported no test counts, so "
            f"nothing here witnesses that any test ran.\n$ {' '.join(command)}\n{tail}",
            unverified=True,
        )
    # Against the SUITE'S OWN subtree — a jest suite for `mobile/` measured against the
    # whole tree looks like a run that missed three thousand backend tests — and not
    # against the run's own account of itself. A run that touched a small fraction of the
    # tests declared where it ran is a narrowed run: the recipe was scoped to one file, a
    # filter was passed, a directory was skipped, and calling that a witnessed green is how
    # a red suite goes quiet. The threshold is loose because runners expand parametrised
    # cases, so `executed` routinely exceeds `declared`; only a large shortfall means anything.
    declared = _declared(ctx, _root_of(ctx, suite))
    if declared and not testcount.plausible(declared, executed):
        # BOTH sides, because the two numbers have different authors. `declared` is read
        # off the test files by this gate; `executed` is a regex over the gated party's
        # stdout. The first cut of this check penalised only executed BELOW declared and
        # blessed overcounting as parametrisation — so the round-six forgery
        # `@echo '2 passed'` became `@echo '9999 passed'` and walked straight through.
        # One keystroke. The counter had raised the cost of the cheapest attack by
        # exactly one character.
        return Verdict(
            True,
            f"suite run by the gate: exit 0, and it reported {executed} test(s) while this "
            f"tree declares {declared}. Those do not match closely enough to be the same "
            f"suite.\n$ {' '.join(command)}",
            unverified=True,
        )
    return Verdict(True, f"suite run by the gate: exit 0, {executed} test(s) executed")


def _judge_green_run(
    ctx: GitContext, command: list[str], tail: str, started: float, suite=None
) -> Verdict:
    """The runner exited 0. Decide whether anything was actually asserted.

    Only an artifact this run wrote is consulted. Anything older is a different run's
    claim about different code: a year-old four-line file from another project satisfied
    the executed>0 check, and a stale FAILING artifact blocked a suite that had just
    genuinely passed. The run is the evidence; the file is at most its detail.
    """
    # The runner's own words outrank its exit code when they disagree, and disagreeing is
    # ordinary rather than exotic: a Makefile recipe prefixed with `-`, a `|| true`, a
    # wrapper that swallows the status, a CI shim that always exits 0. Every one of those
    # printed "1 failed" and handed the gate exit 0, and the gate — whose entire premise
    # is that it watches the run itself — called it green and cleared the red ledger.
    #
    # A runner does not print a failure count for a suite that passed, so this direction
    # has no false positives worth the trade: the only way to be wrong is to refuse a
    # finish over the literal text "1 failed", and refusing is the recoverable mistake.
    broke = _failures_from_output(tail)
    if broke:
        return Verdict(
            False,
            f"The runner reported {broke} FAILING and then exited 0 — something is "
            "swallowing the exit status (a `-` prefix in a Makefile recipe, a `|| true`, "
            f"a wrapper script).\n$ {' '.join(command)}\n{tail}\n"
            "Fix the tests, or stop hiding the status so a real failure can stop a push.",
        )

    artifact = _first_artifact(_root_of(ctx, suite))
    if artifact and artifact.mtime < started:
        artifact = None
    if artifact:
        if not artifact.passed:
            return Verdict(False, f"{artifact.path.name}: {artifact.detail}.", artifact)
        artifact.bound = True
        # ...and the artifact faces the same floor as stdout does. This branch RETURNED
        # before the count check was ever reached, so a recipe of
        # `printf '<testsuite tests="1" failures="0"/>' > junit.xml` — 46 bytes — bought a
        # witnessed green against a tree declaring 41. An artifact's `tests=` attribute is
        # exactly as forgeable as an echo and has no business being trusted further.
        counted = _judge_by_counts(
            ctx, command, tail, executed=max(artifact.total - artifact.skipped, 0), suite=suite
        )
        if counted.unverified:
            return Verdict(True, counted.reason, artifact, unverified=True)
        return Verdict(
            True, f"suite run by the gate: exit 0; {artifact.path.name}: {artifact.detail}", artifact
        )

    # Exit zero is not "the tests passed", it is "the runner had no complaints" — and a
    # runner has no complaints about a suite in which every test was skipped. pytest
    # exits 0 on `1 skipped`, which made the skip accounting above dead code on the
    # default path: an implementation that raised NotImplementedError finished green.
    return _judge_by_counts(ctx, command, tail, suite=suite)


# What a run says it did is read from its runner's own summary, in that runner's own grammar, and
# from nothing else: a line counts only when it is, whole, the line the runner ends a run with.
# Any "N errors" anywhere used to be read, so an exit-0 run that logged "INFO upstream: gave up
# after 3 errors" before "50 passed" was counted as 3 failures in 53 tests (card 0044). Where no
# runner's summary is found the outcome is unknown: `_judge_by_counts` allows that unverified,
# and never files it green. Each format is checked against the real runner where one is installed
# (tests/test_a_runs_outcome_is_its_runners_summary.py). Every summary found is one run's, and
# their counts add up: a recipe may run two runners, and a failure in either is a failure.
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

# pytest's last line, `-q` or framed in `=`: "1 failed, 2 passed, 1 error in 0.03s", "no tests
# ran in 0.01s", "61.20s (0:01:01)" past a minute. `-qq` prints none.
_PYTEST_SUMMARY = re.compile(r"^(?:=+ )?(?P<parts>no tests ran|\d+ [a-z][a-z ]*?(?:, \d+ [a-z][a-z ]*?)*)"
                             r" in \d+(?:\.\d+)?s(?: \([^()]*\))?(?: =+)?$")
_COUNTED = re.compile(r"(\d+) ([a-z][a-z ]*)")
_PYTEST_RAN = {"passed", "failed", "error", "errors", "xfailed", "xpassed"}
_PYTEST_BROKE = {"failed", "error", "errors"}
# unittest's "Ran 6 tests in 0.001s", then "OK (skipped=1)", "FAILED (failures=1, errors=1, …)"
# or "NO TESTS RAN".
_UNITTEST_RAN = re.compile(r"^Ran (\d+) tests? in \d+\.\d+s$")
_UNITTEST_SAID = re.compile(r"^(?:OK|FAILED|NO TESTS RAN)(?: \((?P<parts>[a-z ]+=\d+(?:, [a-z ]+=\d+)*)\))?$")
_UNITTEST_COUNTED = re.compile(r"([a-z ]+)=(\d+)")
_UNITTEST_BROKE = {"failures", "errors", "unexpected successes"}
# node:test's closing block, `# tests 3` … `# duration_ms 94.2` in TAP and `ℹ tests 3` … from
# the spec reporter. A todo and a skip are in `tests` and in neither `pass` nor `fail`; a
# cancelled test is broken, as node's exit status says.
_NODE_SUMMARY = re.compile(r"^[#ℹ] (tests|suites|pass|fail|cancelled|skipped|todo|duration_ms) "
                           r"(\d+(?:\.\d+)?)$")
# mocha's "  2 passing (3ms)", then "  1 pending" and "  1 failing" where there are any.
_MOCHA_PASSING = re.compile(r"^\s*(\d+) passing \(\d+(?:\.\d+)?[a-z]+\)$")
_MOCHA_MORE = re.compile(r"^\s*(\d+) (pending|failing)$")
# jest's "Test Suites: 1 failed, 2 passed, 3 total" over "Tests:       1 failed, 4 passed, 5 total".
_JEST_TESTS = re.compile(r"^Tests:\s+(?P<parts>(?:\d+ [a-z]+, )*)(?:\d+ of )?(?P<total>\d+) total$")
_JEST_SUITES = re.compile(r"^Test Suites:\s+(?P<parts>(?:\d+ [a-z]+, )*)(?:\d+ of )?\d+ total$")
# vitest's " Test Files  1 failed | 1 passed (2)" over "      Tests  1 failed | 3 passed (4)".
_VITEST_TESTS = re.compile(r"^\s*Tests\s+(?P<parts>\d+ [a-z ]+?(?: \| \d+ [a-z ]+?)*) \((?P<total>\d+)\)$")
_VITEST_FILES = re.compile(r"^\s*Test Files\s+(?P<parts>\d+ [a-z ]+?(?: \| \d+ [a-z ]+?)*) \(\d+\)$")
_NOT_RUN = {"skipped", "todo", "pending"}
# cargo's line per test binary.
_CARGO_SUMMARY = re.compile(r"^test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed; \d+ ignored; "
                            r"\d+ measured; \d+ filtered out(?:; finished in \d+(?:\.\d+)?s)?$")
# go test's line per package, and `--- PASS: TestX (0.00s)` per top-level test, which only `-v`
# prints for a test that passed.
_GO_PACKAGE = re.compile(r"^(ok  |FAIL|\?   )\t\S+(?:\t| )(.*)$")
_GO_TEST = re.compile(r"^--- (PASS|FAIL|SKIP): \S+ \(\d+(?:\.\d+)?s\)$")


def _failures_from_output(text: str) -> int:
    """How many tests the runners' own summaries say broke. Zero when there is none."""
    said = _runner_outcome(text)
    return said[1] if said else 0


def _executed_from_output(text: str) -> int:
    """How many tests ran, by the runners' own summaries.

    -1 for "cannot tell", which the caller allows unverified: refusing every runner whose
    output we do not recognise would block most projects on their first turn, and a wrong
    refusal is how a gate gets uninstalled. The artifact path stays strict.
    """
    said = _runner_outcome(text)
    return said[0] if said else -1


def _runner_outcome(text: str) -> tuple[int, int] | None:
    """(ran, broke) over every runner's summary in `text`; None where there is none. Ran is -1
    where one summary gives no count of what ran (`go test` without `-v`)."""
    lines = [line.rstrip() for line in _ANSI.sub("", text).splitlines()]
    said = [one for read in _SUMMARIES for one in read(lines)]
    if not said:
        return None
    ran = -1 if any(one[0] < 0 for one in said) else sum(one[0] for one in said)
    return ran, sum(one[1] for one in said)


def _counted(parts: str, pattern: re.Pattern = _COUNTED) -> dict[str, int]:
    """`{"failed": 1, "passed": 2}` from "1 failed, 2 passed" (or "failures=1" by `pattern`)."""
    found: dict[str, int] = {}
    for first, second in pattern.findall(parts or ""):
        word, n = (second, first) if first.isdigit() else (first, second)
        found[word.strip()] = found.get(word.strip(), 0) + int(n)
    return found


def _pytest_said(lines: list[str]) -> list[tuple[int, int]]:
    said = [_counted(found["parts"]) for found in map(_PYTEST_SUMMARY.match, lines) if found]
    return [(sum(n for word, n in one.items() if word in _PYTEST_RAN),
             sum(n for word, n in one.items() if word in _PYTEST_BROKE)) for one in said]


def _unittest_said(lines: list[str]) -> list[tuple[int, int]]:
    out = []
    for at, line in enumerate(lines):
        ran = _UNITTEST_RAN.match(line)
        verdict = ran and _UNITTEST_SAID.match(next((after for after in lines[at + 1:] if after), ""))
        if verdict:
            said = _counted(verdict["parts"], _UNITTEST_COUNTED)
            out.append((max(int(ran.group(1)) - said.get("skipped", 0), 0),
                        sum(n for word, n in said.items() if word in _UNITTEST_BROKE)))
    return out


def _node_said(lines: list[str]) -> list[tuple[int, int]]:
    out = []
    for at, line in enumerate(lines):
        if not line[2:].startswith("tests ") or not _NODE_SUMMARY.match(line):
            continue
        said: dict[str, float] = {}
        for found in map(_NODE_SUMMARY.match, lines[at:]):
            if not found or found.group(1) in said:
                break
            said[found.group(1)] = float(found.group(2))
        if {"pass", "fail"} <= said.keys():
            broke = int(said["fail"] + said.get("cancelled", 0))
            out.append((int(said["pass"]) + broke, broke))
    return out


def _mocha_said(lines: list[str]) -> list[tuple[int, int]]:
    out = []
    for at, line in enumerate(lines):
        passing = _MOCHA_PASSING.match(line)
        if not passing:
            continue
        more: dict[str, int] = {}
        for found in map(_MOCHA_MORE.match, lines[at + 1:at + 3]):
            if not found:
                break
            more[found.group(2)] = int(found.group(1))
        out.append((int(passing.group(1)) + more.get("failing", 0), more.get("failing", 0)))
    return out


def _jest_said(lines: list[str]) -> list[tuple[int, int]]:
    out = []
    for at, line in enumerate(lines):
        tests = _JEST_TESTS.match(line)
        if tests:
            suites = _JEST_SUITES.match(lines[at - 1]) if at else None
            out.append(_tallied(tests, suites))
    return out


def _vitest_said(lines: list[str]) -> list[tuple[int, int]]:
    out = []
    for at, line in enumerate(lines):
        tests = _VITEST_TESTS.match(line)
        if tests:
            files = _VITEST_FILES.match(lines[at - 1]) if at else None
            out.append(_tallied(tests, files, "|"))
    return out


def _tallied(tests: re.Match, files: re.Match | None, between: str = ",") -> tuple[int, int]:
    """(ran, broke) of a jest or vitest summary: its total less what did not run, and its failed
    tests, or its failed files where more failed than tests did (one that could not load)."""
    said = _counted(tests["parts"].replace(between, ","))
    whole = _counted(files["parts"].replace(between, ",")) if files else {}
    ran = int(tests["total"]) - sum(n for word, n in said.items() if word in _NOT_RUN)
    return max(ran, 0), max(said.get("failed", 0), whole.get("failed", 0))


def _cargo_said(lines: list[str]) -> list[tuple[int, int]]:
    said = [found for found in map(_CARGO_SUMMARY.match, lines) if found]
    return [(int(one.group(1)) + int(one.group(2)), int(one.group(2))) for one in said]


def _go_said(lines: list[str]) -> list[tuple[int, int]]:
    packages = [found for found in map(_GO_PACKAGE.match, lines) if found]
    if not packages:
        return []
    tests = [found.group(1) for found in map(_GO_TEST.match, lines) if found]
    failed = max(tests.count("FAIL"), sum(1 for found in packages if found.group(1) == "FAIL"))
    tested = [found for found in packages
              if found.group(1) == "ok  " and "[no tests to run]" not in found.group(2)]
    ran = -1 if tested and "PASS" not in tests else tests.count("PASS") + tests.count("FAIL")
    return [(ran, failed)]


_SUMMARIES = (_pytest_said, _unittest_said, _node_said, _mocha_said, _jest_said, _vitest_said,
              _cargo_said, _go_said)


# 127 is the shell's "command not found", and make relays it verbatim. The message text is
# checked too because a wrapper can swallow the code while still printing the reason.
# Three shapes, because three shells say it three ways and `make` relays a fourth:
#   /bin/sh: 1: pytest: not found
#   bash: pytest: command not found
#   make: definitely-not-a-real-runner: No such file or directory
#   FileNotFoundError: ... 'pytest'
# The third was found by the test for this fix, not by the report — the report only had
# the first, and a pattern built from one sample is a pattern that fits one sample.
_NOT_FOUND = re.compile(
    r"(?:^|[\s:])(?P<tool>[\w.+-]+)\s*:\s*(?:command\s+)?not found"
    r"|(?:^|[\s:])(?P<tool2>[\w.+-]+)\s*:\s*No such file or directory"
    r"|No such file or directory:\s*'?(?P<alt>[\w.+-]+)'?",
    re.I | re.M,
)


def _missing_runner(code: int, tail: str, command: list[str] | tuple = ()) -> str:
    """Name the tool that is absent, or "" when the suite genuinely ran.

    "The suite FAILS on the code" is a claim about the CODE; a runner missing from the gate's
    PATH needs "fix your environment" instead (#40). Blocking is right either way. `command` is
    what ran, because one way of not running is only legible against it: an interpreter asked
    for a module it does not have (`_absent_module`).
    """
    found = _NOT_FOUND.search(tail or "")
    tool = ""
    if found:
        tool = found.group("tool") or found.group("tool2") or found.group("alt") or ""
        # `make` names itself before naming the tool it could not run.
        if tool in ("make", "sh", "bash", "zsh"):
            tool = ""
    if tool:
        return f"`{tool}` not found on PATH (exit {code})"
    absent = _absent_module(command, tail)
    if absent:
        return f"`{absent}` is not installed for the interpreter that ran it (exit {code})"
    if code == 127:
        return f"the runner is not on PATH (exit {code})"
    return ""


# The interpreters a `-m <module>` belongs to: `python3 -m pytest`, `py -3 -m pytest`, and
# the same behind `uv run` or `poetry run`.
_INTERPRETER = re.compile(r"^(?:python[\d.]*|pypy[\d.]*|py)(?:\.exe)?$", re.I)


def _absent_module(command: list[str] | tuple, tail: str) -> str:
    """The module a `python -m <module>` suite could not find, or "" when it ran.

    `python3 -m pytest -q` is the command this plugin detects, and the `python3` on PATH may lack
    the venv's pytest: exit 1 with `No module named pytest` was filed as a red suite (#40). Only
    the module after `-m` counts; a test importing a missing module is a code failure.
    """
    module = _dash_m(command)
    if not module:
        return ""
    names = {module, module.split(".")[0]}
    said = re.search(
        r"No module named ['\"]?(?:" + "|".join(re.escape(n) for n in names) + r")['\"]?(?![\w.])",
        tail or "",
    )
    return module.split(".")[0] if said else ""


def _dash_m(command: list[str] | tuple) -> str:
    """The module a `python -m <module>` command runs, or "" when it runs none."""
    parts = [str(part) for part in command]
    for index, part in enumerate(parts):
        if not _INTERPRETER.match(PurePosixPath(part.replace("\\", "/")).name):
            continue
        rest = parts[index + 1:]
        if "-m" in rest and rest.index("-m") + 1 < len(rest):
            return rest[rest.index("-m") + 1]
        return ""
    return ""


def _status_entries(ctx: GitContext) -> list[tuple[str, str]] | None:
    """Every entry `git status` reports, as (XY, path). None when it cannot be read.

    All untracked FILES (`normal` reports a new directory, not its files). `-z` with
    `core.quotePath=false`, so non-ASCII names are not quoted. Forced, because
    `status.showUntrackedFiles=no` makes `--porcelain` answer "clean". A rename or copy is both
    paths: the destination is what a commit carries, the source leaving is a change too.
    """
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotePath=false", "status", "--porcelain", "-z",
             "--untracked-files=all"],
            cwd=str(ctx.worktree_root), env=quiet_env(),
            capture_output=True, encoding="utf-8", errors="surrogateescape", timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    out: list[tuple[str, str]] = []
    fields = iter(proc.stdout.split("\0"))
    for field in fields:
        out.append((field[:2], field[3:]))
        if set(field[:2]) & {"R", "C"}:
            out.append((field[:2], next(fields, "")))
    return [(status, path) for status, path in out if path]


def landed(ctx, changed: list[str]) -> list[str]:
    """Of these, the ones whose content is already on the trunk.

    Work that has been merged is not this session's unreviewed change — it has been
    through whatever review the founder runs, and a gate that keeps calling it drift is
    describing the past. Compared by content rather than by name, because a file that
    exists on the trunk with different content is exactly the case drift is FOR.

    Two git processes for the whole list, not four for every file: this runs on every Stop,
    and 1,500 changed files — one vendored library — cost twelve seconds of it.
    """
    from .gitctx import trunk

    remote = trunk(ctx).remote
    if not remote:
        return []
    paths = [rel for rel in changed if rel and "\n" not in rel]
    known = _objects(ctx, [f"{ref}:{rel}" for rel in paths for ref in ("HEAD", remote)])
    # The WORKING TREE's content, not HEAD's. Drift is about what the tree holds now, and a
    # session that brought a file to the trunk's content — `git checkout origin/main --
    # <path>`, the one move that greened a suite red only because the tree lagged — had that
    # write judged against a blob it had not touched. So the content already on the trunk
    # was called drift, reverting it turned the suite red again, and the two gates asked for
    # opposite things until a person intervened (#217). HEAD answers for a file that is gone
    # from the tree.
    here = _working_blobs(ctx, [rel for rel in paths if hostos.is_file(ctx.worktree_root / rel)])
    return [rel for rel in paths if _same_on(remote, rel, here, known)]


def _same_on(remote: str, rel: str, here: dict[str, str], known: dict[str, str]) -> bool:
    """Does `remote` hold for `rel` the object this tree holds, the working file's or, for a file
    gone from the tree, HEAD's?"""
    mine = here.get(rel) or known.get(f"HEAD:{rel}")
    return bool(mine) and known.get(f"{remote}:{rel}") == mine


_SHA = re.compile(r"^[0-9a-f]{40}$")


def _objects(ctx, names: list[str]) -> dict[str, str]:
    """`rev:path` to object id, for each of `names` that has one. One git process.

    Checked against the SHA shape rather than against emptiness, as `rev-parse` had to be:
    that ECHOES an argument it cannot resolve instead of failing, so an absent `origin/HEAD`
    came back as the literal `origin/HEAD:file.py`, ended the search at the first trunk name
    and made every merged file look unmerged. `cat-file` answers `<name> missing` instead,
    which the shape check refuses the same way.
    """
    if not names:
        return {}
    proc = subprocess.run(
        ["git", "cat-file", "--batch-check"], input="".join(f"{name}\n" for name in names),
        cwd=str(ctx.worktree_root), capture_output=True, encoding="utf-8",
        errors="surrogateescape", timeout=60,
    )
    found = [line.split(" ", 1)[0] for line in proc.stdout.splitlines()]
    return {name: sha for name, sha in zip(names, found) if _SHA.match(sha)}


def _working_blobs(ctx, paths: list[str]) -> dict[str, str]:
    """What each of these files in the working tree would be as a blob. One git process."""
    if not paths:
        return {}
    proc = subprocess.run(
        ["git", "hash-object", "--stdin-paths"], input="".join(f"{rel}\n" for rel in paths),
        cwd=str(ctx.worktree_root), capture_output=True, encoding="utf-8",
        errors="surrogateescape", timeout=60,
    )
    shas = proc.stdout.split()
    return dict(zip(paths, shas)) if proc.returncode == 0 and len(shas) == len(paths) else {}


# ------------------------------------------------------------------ the red ledger

RED_SUITE_FILE = "failing-suite.json"


def record_red(ctx: GitContext, command: list[str], tail: str, suite=None, tree: str = "",
               executed: int | None = None) -> None:
    """Remember that the suite is red, in COMMITTED state, until it is green again.

    `executed` is the run's test count where the gate counted it from its own report; otherwise
    the tail is read for it. A block is spent when the agent escalates or a new session starts,
    so the red state must be remembered. Tier A so it outlives the session and is visible from
    every worktree; it travels with the branch only once committed, which nothing here does.
    `first_seen` is kept across re-observations so the board says how long it has been broken.
    `shared_with` stops a run nobody can reproduce becoming a repository-wide stop; see
    `_shared_environment`.
    """
    path = store.tier_a(ctx, RED_SUITE_FILE)
    previous = store.read_json(path, default={}) or {}
    if not isinstance(previous, dict):
        previous = {}

    if executed is None:
        executed = max(_executed_from_output(tail), 0)
    mine = _this_suites_record(previous, suite, ctx.branch)
    store.write_json(
        path,
        {
            "command": command,
            # WHICH suite, and WHICH tree: the path keeps a scoped suite's declared count
            # comparable to itself, and the hash is what lets the next Stop re-assert this
            # failure instead of rediscovering it on a tree nobody touched (#206). Absent
            # on an older record, which reads as the whole repository on an unknown tree.
            "path": "" if suite is None else suite.path,
            "tree_hash": tree,
            **_the_bar(ctx, command, suite, mine, executed),
            "first_seen": mine.get("first_seen", time.time()),
            "last_seen": time.time(),
            # Which gate reached this verdict: see `_counted_by_this_gate`.
            "gate": __version__,
            "branch": ctx.branch,
            # WHERE it was seen, and whether that tree's database was its own. Both are
            # read by the board rather than by any gate: the verdict on this turn is
            # unchanged, and what they decide is whether every OTHER session in the
            # repository is told to stop.
            "tree": str(ctx.worktree_root),
            "shared_with": _shared_environment(ctx, previous),
            "tail": _persistable(tail),
        },
        mode=0o644,
    )
    record_run(ctx, command, passed=False)  # the branch's, read from every tree (`unproven`)


def _persistable(output: str) -> str:
    """The end of a failing run's output, as it may be written to a file meant to be committed.

    Scrubbed before it is cut, or half a secret survives the cut. A failing suite prints
    whatever it had, and a DSN carrying a production password went into `failing-suite.json`
    whole — a file in the working tree, untracked but not ignored, one `git add -A` from
    history.
    """
    return redact.scrub(output)[-1_200:]


def _this_suites_record(previous: dict, suite, branch: str) -> dict:
    """The earlier red record when it was about this same suite on this same branch, and nothing
    when it was not.

    Its high-water marks and its start date are that suite's own. Carried onto a record about
    another suite, `web/`'s two tests inherited `backend/`'s six: `web/` then passed both on
    every turn and could never clear its own record, and the board said how long a suite had
    been failing by the date a different one broke. Another branch's is the same mistake: a tree
    keeps the record of the branch it was on, and carried onto the next branch's, a count of
    tests that branch may not have stood over every pass of its own (#290).
    """
    same = str(previous.get("path") or "") == ("" if suite is None else suite.path)
    ours = str(previous.get("branch") or branch) == branch
    return previous if same and ours else {}


def _the_bar(ctx: GitContext, command: list[str], suite, mine: dict, executed: int) -> dict:
    """What a pass has to reach to clear a red record of `command`: the tests it executed and the
    tests the tree declared, each the highest seen for this suite on this branch (`mine`).

    A HIGH-WATER MARK, so shrinking the suite (rewritten `command` or recipe, deleted test)
    cannot clear it; the declared count is counted by this gate, and stdout cannot move it.
    Both in the languages the run is held to: the gate's own run, its runner's (`declared_in`);
    any other command, every language. A mark from other languages is not this run's to reach
    (#290).
    """
    runner = command[0] if _witnessed(command) else ""
    held = [witness.SUFFIX[runner]] if runner else []
    earlier = mine if _declared_in(mine) == (set(held) or None) else {}
    counted = int(earlier.get("executed") or 0) if _counted_by_this_gate(earlier) else 0
    bar = {"executed": max(executed, counted),
           "declared": max(_declared(ctx, _root_of(ctx, suite), runner),
                           int(earlier.get("declared") or 0))}
    return {**bar, "declared_in": held} if held else bar


def _declared_in(entry: dict) -> set[str] | None:
    """The languages a red record's `declared` was counted in, by file suffix. None for every
    language: how a record of any command but the gate's own run is counted, and how every
    record was before #290."""
    held = entry.get("declared_in")
    suffixes = {str(s) for s in held if str(s).startswith(".")} if isinstance(held, list) else set()
    return suffixes or None


def _shared_environment(ctx: GitContext, previous: dict) -> str:
    """The neighbour tree this run could have been failing for, or "" when there is none.

    A tree sharing its database with another tree fails for what the neighbours do (#182). The
    record stands, but stops being a "fix it before new work" banner on other boards.
    ONCE CONFIRMED, ALWAYS CONFIRMED on this branch: a record from an isolated run has
    `shared_with: ""` and a later shared run must not downgrade it; a record without the key
    reads as confirmed (the conservative direction). Per branch because `record_red` overwrites
    `branch`, and a confirmation is about the code that ran.
    """
    from . import worktree

    if previous.get("branch") == ctx.branch and not previous.get("shared_with", ""):
        return ""
    try:
        shared = worktree.shared_database(ctx)
    except Exception:  # noqa: BLE001 - a tree that cannot be read is not a shared one
        return ""
    return f"{shared[0].name} (database `{shared[1]}`)" if shared else ""


GREEN_FILE = "last-green.json"


GREEN_DIR = "green"


def _green_path(ctx: GitContext, branch: str = ""):
    """One file per branch, in the git common dir.

    TIER B: shared by every worktree of the clone, so a merge decided anywhere sees a run made
    in the branch's tree (#69); and it dies with the clone, so a committed and pulled green can
    never satisfy the gate elsewhere (decision 0004). Per branch, because a green on `feat/a`
    must not answer for `feat/b`.
    """
    return store.tier_b(ctx, GREEN_DIR, f"{_record_name(branch or ctx.branch)}.json")


def _record_name(branch: str) -> str:
    """The file name a branch's green and run records are kept under."""
    return re.sub(r"[^A-Za-z0-9._-]", "-", branch or "detached") or "detached"


def forget_gone_branches(ctx: GitContext) -> int:
    """Drop the green and run records of branches this clone no longer has. How many went.

    One file per branch, written on every run and removed by nothing: 256 of one clone's 290
    green records were about branches deleted after their merge. A branch that is gone is
    neither merged nor pushed again, and a new one under its name is new work.
    """
    from .gitctx import known_branches

    present = known_branches(ctx)
    if present is None:
        return 0
    kept = {_record_name(branch) for branch in present} | {_record_name(ctx.branch)}
    gone = 0
    for name in (GREEN_DIR, RUN_FILE):
        directory = store.tier_b(ctx, name)
        for path in sorted(directory.glob("*.json")) if hostos.is_dir(directory) else []:
            if path.stem not in kept:
                path.unlink(missing_ok=True)
                gone += 1
    return gone


def tree_hash(ctx: GitContext) -> str:
    """The content of the tracked tree, as one hash, or "" when it cannot be read.

    `HEAD^{tree}` covers what is committed; a tree with uncommitted work hashes to nothing, so
    nothing is claimed for content not in the tree. Same hash, same answer; else run again.
    Uncommitted WORK is judged as `material_changes` judges it, so this plugin's `.claude/`
    state and what a run leaves untracked do not count; any difference at all made this "" in
    every live session (#206). A tracked file changed in place always counts, whatever its name;
    only `.claude/` is left out for tracked files too.
    """
    from .gitctx import _run

    try:
        entries = _status_entries(ctx)
        if entries is None or any(_is_work(status, path) for status, path in entries):
            return ""
        return _run(["rev-parse", "HEAD^{tree}"], ctx.worktree_root, check=False).strip()
    except Exception:  # noqa: BLE001 - no hash means no shortcut, which is the safe answer
        return ""


def content_hash(ctx: GitContext, floor: str, changed: list[str]) -> str:
    """The tree a Stop judged, as one hash: where its diff is measured from, and what every
    file in that diff holds now. "" when it cannot be read, which never matches anything.

    Every other file is what `floor` has, by the definition of the diff, so the two say
    everything the suite could see — committed or not, which `tree_hash` cannot: a tree
    carrying uncommitted work hashes to nothing there, and that is every turn of a session
    in the middle of its work.
    """
    from .gitctx import _run

    present = [rel for rel in changed if hostos.is_file(ctx.worktree_root / rel)]
    proc = subprocess.run(
        ["git", "hash-object", "--stdin-paths"], input="\n".join(present),
        cwd=str(ctx.worktree_root), capture_output=True,
        encoding="utf-8", errors="surrogateescape", timeout=60,
    ) if present else None
    if proc is not None and proc.returncode != 0:
        return ""
    blobs = dict(zip(present, proc.stdout.split() if proc else []))
    if not floor or len(blobs) != len(present):
        return ""
    head = _run(["rev-parse", "--verify", "--quiet", f"{floor}^{{commit}}"], ctx.worktree_root,
                check=False)
    listing = "\n".join(f"{rel}\t{blobs.get(rel, '-')}" for rel in sorted(changed))
    return hashlib.sha256(f"{head}\n{listing}".encode("utf-8", "surrogateescape")).hexdigest() \
        if head else ""


def _is_work(status: str, path: str) -> bool:
    """Whether one `git status` entry is content the committed tree does not hold."""
    if status == "??":
        return bool(material_changes([path], [".claude/"]))
    return not (path == ".claude" or path.startswith(".claude/"))


# `XY <path>`, and `XY <old> -> <new>` for a rename. Matched rather than sliced at a fixed
# offset, because `gitctx._run` strips its output and so eats the leading space of an
# unstaged line — slicing then took the first character of the path with it, and every tree
# read as materially dirty over a file called `claude/...` that does not exist.
_PORCELAIN = re.compile(r"^\s*[A-Z?!]{1,2}\s+(?P<path>.+)$")


def _porcelain_path(line: str) -> str:
    """The path one `git status --porcelain` line is about, or "" when it is not one."""
    found = _PORCELAIN.match(line)
    if not found:
        return ""
    # The destination of a rename is what a commit would carry, so that is the one judged.
    return found["path"].split(" -> ")[-1].strip().strip('"')


def green_covers_tree(ctx: GitContext, branch: str = "",
                      command: list[str] | None = None, tree: str = "") -> bool:
    """Was the suite observed green on exactly the tree that is here now, or on `tree` when named
    (a pushed commit's, which the pre-push hook never checks out)?

    False whenever anything is uncertain: no record, no stamp, a dirty tree, a different tree.
    It can only skip work already done. `command` is the run a skip stands in for, and the green
    must be of it: a Stop's `pytest` green must not let pre-push skip `make check` (card 0159).
    Empty: nothing runs and nothing is covered. None asks of the tree alone.
    """
    here = tree or tree_hash(ctx)
    if not here:
        return False
    record = last_green(ctx, branch) or {}
    if record.get("path"):
        # A scoped suite. It covered its own files and says nothing about the rest, so the
        # push runs the wide suite anyway — the direction this whole function is allowed to
        # be wrong in is "one more run than strictly needed".
        return False
    if command is not None and list(record.get("command") or []) != list(command):
        return False
    return str(record.get("tree") or "") == here and _counted_by_this_gate(record)


def record_green(ctx: GitContext, command: list[str], suite=None,
                 ran_on: str | None = None) -> bool:
    """Remember that a run was OBSERVED to pass, positively. Returns whether it also cleared a
    recorded failure.

    `ran_on` is the tree hash as the run began: a hash taken after would stamp a commit that
    landed mid-run. A tree that moved during the run is stamped as no tree. "No red record" and
    "verified green" are different states. Also clears the red record (also for the pre-push
    hook's runs, #152) under `clear_red`'s rules: same suite, same command. Without the run's
    output there is no executed count, so `None` is passed and `clear_red`'s declared-count
    guard stands in.
    """
    cleared = clear_red(ctx, command, None, suite)
    previous = last_green(ctx)
    record_run(ctx, command, passed=True)
    tree = _the_tree_that_ran(ctx, ran_on)
    store.write_json(
        _green_path(ctx),
        {
            "command": command,
            "at": time.time(),
            "branch": ctx.branch,
            # WHAT was green, not just when. A command, a time and a branch cannot tell
            # "green now" from "green three edits ago", so the push gate had no choice but
            # to re-run the suite it had just watched pass — five minutes per push, for an
            # answer that could not differ. The tree hash is the same content-addressed
            # evidence this plugin uses everywhere else, and it fails safe: unreadable
            # means empty means re-run.
            "tree": tree,
            # And every clean tree the repository's suite passed on before it, the latest few:
            # a merge takes a commit, and the green that answers for it is that commit's.
            "passed_trees": _passed_trees(previous, "" if suite is not None and suite.path
                                          else tree),
            # And which command passed on each, with the gate that saw it: a pushed commit the
            # branch has since moved past is judged by its own green, and only of the push's check.
            "passed_runs": _passed_runs(previous, "" if suite is not None and suite.path
                                        else tree, command),
            # A green another version of this gate reached is not this gate's green, and
            # the stamp only ever lets a push skip its run (#234).
            "gate": __version__,
            # WHICH suite passed. A scoped suite passing is a true fact about the files it
            # covers and NOT a licence to skip the repository's own suite before a push:
            # without this field, one green jest run in `mobile/` would have made the
            # pre-push hook skip the backend suite for the same tree (#206).
            "path": "" if suite is None else suite.path,
        },
        mode=0o644,
    )
    return cleared


# How many clean trees a branch's green record keeps the repository's suite passing on.
PASSED_TREES_KEPT = 8


def _passed_trees(previous: dict | None, tree: str) -> list[str]:
    """The clean trees the repository's suite passed on, newest last, with `tree` among them.

    One green per branch, overwritten by every pass: the pre-push hook's green of the commit it
    pushed went the moment a Stop passed on that commit with a new file beside it, which hashes
    to no tree, and the merge of the very commit the hook had passed was refused over the file
    (#309). A record written before this list was kept carries its own tree, which counts.
    """
    kept: list[str] = []
    if previous:
        kept = [t for t in previous.get("passed_trees") or [] if isinstance(t, str) and t]
        if previous.get("tree") and not previous.get("path"):
            kept.append(str(previous["tree"]))
    if tree:
        kept.append(tree)
    return list(dict.fromkeys(reversed(kept)))[:PASSED_TREES_KEPT][::-1]


def _passed_runs(previous: dict | None, tree: str, command: list[str]) -> list[dict]:
    """The latest `PASSED_TREES_KEPT` passes on a clean tree: its tree, command and gate."""
    kept = [run for run in (previous or {}).get("passed_runs") or [] if isinstance(run, dict)]
    if tree:
        kept = [run for run in kept if (run.get("tree"), run.get("command")) != (tree, command)]
        kept.append({"tree": tree, "command": command, "gate": __version__})
    return kept[-PASSED_TREES_KEPT:]


def push_check_passed_on(ctx: GitContext, tree: str, command: list[str], branch: str = "") -> bool:
    """Was `command` seen passing on exactly `tree` by this gate, the branch's latest green or an
    earlier one it kept? The pre-push hook's answer for a pushed commit that is not HEAD."""
    record = last_green(ctx, branch) or {}
    return bool(tree) and (green_covers_tree(ctx, branch, command=command, tree=tree) or any(
        run.get("tree") == tree and list(run.get("command") or []) == list(command)
        and _counted_by_this_gate(run)
        for run in record.get("passed_runs") or [] if isinstance(run, dict)))


def suite_passed_on(ctx: GitContext, tree: str, branch: str = "") -> bool:
    """Was the repository's suite seen passing on exactly `tree`, a clean tree's hash?

    Never for "": a tree with uncommitted work in it hashes to nothing, so nothing is claimed for
    content no commit holds. A scoped suite's pass is no pass of the repository's.
    """
    green = last_green(ctx, branch) or {}
    if not tree:
        return False
    own = "" if green.get("path") else str(green.get("tree") or "")
    return tree == own or tree in (green.get("passed_trees") or [])


def last_green(ctx: GitContext, branch: str = "") -> dict | None:
    """The observed green run for a branch, this session's unless one is named.

    Named explicitly when a merge is being judged: the pull request's head is the branch
    whose suite matters, not whichever branch the session's tree happens to be on (#74).

    Reads the pre-1.5 location too, and checks its branch — that record was written per
    worktree with no branch test at all, so trusting it as-is would carry the old bug
    forward for one release rather than ending it.
    """
    wanted = branch or ctx.branch
    got = store.read_json(_green_path(ctx, wanted), default=None)
    if isinstance(got, dict) and got.get("command"):
        return got
    legacy = store.read_json(store.tier_a(ctx, GREEN_FILE), default=None)
    if isinstance(legacy, dict) and legacy.get("command") and legacy.get("branch") == wanted:
        return legacy
    return None


RUN_FILE = "runs"


def _run_path(ctx: GitContext, branch: str = ""):
    """Where "a suite ran here" is written, beside "and it passed". Tier B, per branch."""
    return store.tier_b(ctx, RUN_FILE, f"{_record_name(branch or ctx.branch)}.json")


def _lasted(stamp: object) -> str:
    """How long ago, as the boards say it: "2d", "3h", or "just now".

    Shared by the red ledger and the run record because they are the same sentence about
    two records. `_ago` cannot serve here — its one-hour floor exists so a fresh failure
    does not read "0h ago", and a run that happened forty seconds ago would inherit that
    floor and claim an hour.
    """
    try:
        age = max(time.time() - float(stamp or time.time()), 0)
    except (TypeError, ValueError):
        return "just now"
    days, hours = int(age // 86_400), int((age % 86_400) // 3600)
    return f"{days}d" if days else f"{hours}h" if hours else "just now"


def _the_tree_that_ran(ctx: GitContext, ran_on: str | None) -> str:
    """The hash a green is stamped with: the tree as it stands when no caller took one before
    the run, the one it took when the tree is still that, and none when it has moved."""
    now = tree_hash(ctx)
    return now if ran_on is None or ran_on == now else ""


def record_run(ctx: GitContext, command: list[str], passed: bool, cut_short: bool = False) -> None:
    """Remember that a suite RAN, whatever it then said.

    Separate from the green record: `last_green` is absent both when nothing ran and when a run
    failed (#198). NOT the red ledger either: that blocks until THE SAME COMMAND passes, and the
    pre-push hook's command (`make test`) is routinely not the gate's, so a failure banked there
    could be cleared by neither. This records the fact only; what blocks is what the gate ran.
    """
    store.write_json(
        _run_path(ctx),
        {
            "command": list(command),
            "passed": bool(passed),
            "at": time.time(),
            "branch": ctx.branch,
            **({"cut_short": True, "tree": tree_hash(ctx)} if cut_short else {}),
        },
    )


def record_cut_short(ctx: GitContext, command: list[str]) -> None:
    """Remember that the Stop gate's run on this branch's latest work was stopped for the
    founder's message: a run, and no verdict.

    Recorded so that a green from before it does not stand for the work it never finished
    judging. Typed during the run, `+merge` would otherwise have merged on that older green
    the change nobody had run (#277).
    """
    record_run(ctx, command or ["the Stop gate's run"], passed=False, cut_short=True)


def cut_short(ctx: GitContext, branch: str = "") -> dict | None:
    """The branch's last run, where it was stopped for the founder's message and still stands
    for the work it was judging. None otherwise.

    It does not stand once a run passes or fails after it, nor where a green of the repository's
    suite covers the very tree it stopped on: the pre-push hook records one for what it pushes,
    and the Stop after it runs the suite on that tree again, since no pass is remembered
    (decision 0013). Stopped there, the run was judging what had passed already, and the push it
    named as the way out skips a tree that is covered. A merge asks of the commit it takes
    alone (`mergecheck`), never of this.
    """
    seen = last_run(ctx, branch)
    if not seen or not seen.get("cut_short"):
        return None
    if _passed_on(seen, last_green(ctx, branch)) or _failed_after(ctx, seen, branch):
        return None
    return seen


def _passed_on(stopped: dict, green: dict | None) -> bool:
    """Did the repository's suite pass after the stopped run, or on the very tree it stopped on?"""
    if not green:
        return False
    if float(green.get("at") or 0) > float(stopped.get("at") or 0):
        return True
    tree = str(stopped.get("tree") or "")
    return bool(tree) and tree == str(green.get("tree") or "") and not green.get("path")


def _failed_after(ctx: GitContext, stopped: dict, branch: str) -> bool:
    """Was the suite seen failing on the branch after the stopped run? The red record says so
    then, and the stopped run is no longer the latest word on it."""
    failed = red(ctx)
    if not failed or failed.get("branch") != (branch or ctx.branch):
        return False
    return float(failed.get("last_seen") or 0) >= float(stopped.get("at") or 0)


def last_run(ctx: GitContext, branch: str = "") -> dict | None:
    """The last run observed on a branch, or None when none ever was.

    Falls back to the green record, which is a run by definition. Without that, every
    branch already carrying a green from before this record existed would have reported
    "never observed" the moment this shipped — the repair for this change, and the reason
    it needs no step in `migrate._REPAIRS`: the older record still answers the question.
    """
    got = store.read_json(_run_path(ctx, branch), default=None)
    if isinstance(got, dict) and got.get("command"):
        return got
    green = last_green(ctx, branch)
    return {**green, "passed": True} if green else None


# How the sentence a stopped run leaves on a merge's list begins, which the merge refusal knows
# it by: a run is the session's to have made, never a question for the founder.
STOPPED_RUN = "the Stop gate's run of the suite"
# And the one for a branch no run was ever seen on, which is the session's to have made too:
# put to the founder as theirs to decide, it cost a round trip over nothing they could decide,
# and named no command that clears it (#381).
NEVER_RUN = "no test run has ever been observed"


def unproven(ctx: GitContext, branch: str = "") -> str:
    """Why this branch has no passing run, in terms of what was actually seen. "" when green.

    One sentence for the three surfaces that used to compose their own, because they were
    composing the same false one: absence of a green was reported as absence of a run.
    """
    stopped = cut_short(ctx, branch)
    green = last_green(ctx, branch)
    seen = last_run(ctx, branch)
    if green and stopped is None and not _failed_since(green, seen):
        return ""
    where = f" on {branch}" if branch else " on this branch"
    if stopped is not None:
        return (f"{STOPPED_RUN}{where} was stopped "
                f"({_lasted(stopped.get('at'))}) because the founder wrote, or the session went "
                "back to work, while it ran, and nothing has passed on that work since: it runs "
                "again at the session's next finish, and on `git push` where the pre-push hook "
                "is installed (`claude-bp-ci status`)")
    if not seen:
        return f"{NEVER_RUN}{where}: {_WATCHED_RUNS}"
    ran = " ".join(seen.get("command") or ["?"])
    return (f"the last run observed{where} FAILED ({_lasted(seen.get('at'))}) — `{ran}`; "
            f"nothing has passed since. {_verify_answers(ctx, branch)}{_WATCHED_RUNS}")


# The runs that give a branch its first green or answer a failed one, and the one that does not:
# the tail of both of `unproven`'s sentences about a run, so neither names fewer ways out (#459).
_WATCHED_RUNS = ("the Stop gate runs the suite at the session's next finish, and so does "
                 "`git push` where the pre-push hook is installed (`claude-bp-ci local` installs "
                 "it). A run in the session's own shell, or in a Code Mode script, is not one this "
                 "plugin watched")


def _verify_answers(ctx: GitContext, branch: str) -> str:
    """The FAILED sentence's first way out: the run `verify_now` makes of `failed_run`, named as
    `_clearing_run` names it, or "" where `verify_now` would make none."""
    failed = failed_run(ctx, branch)
    if failed is None or _why_nothing_clears_it(ctx, _as_record(failed)):
        return ""
    _, clears, _ = _clearing_run(ctx, _as_record(failed))
    checked_out = (f", with `{branch}` checked out in this tree,"
                   if branch and branch != ctx.branch else "")
    return f"`claude-bp verify`{checked_out} runs {clears}, and its pass clears it; "


def failed_run(ctx: GitContext, branch: str = "") -> dict | None:
    """The branch's last run where it FAILED and nothing has passed since; None otherwise.

    What the pre-push hook leaves (`claude-bp-ci record-run`): a run, and no red record, so
    `claude-bp verify` once found nothing to clear and only another push or a Stop answered it
    (#459). A run stopped for the founder is no verdict (decision 0044): `cut_short` speaks for it.
    """
    seen = last_run(ctx, branch)
    if not seen or seen.get("passed") is not False or seen.get("cut_short"):
        return None
    green = last_green(ctx, branch)
    return None if green and _at(green) >= _at(seen) else seen


def _as_record(run: dict) -> dict:
    """A failed run read as a red record of the repository's suite, which is what it was a run
    of: the shape `_clearing_run` and `_why_nothing_clears_it` take."""
    return {"command": list(run.get("command") or []), "path": "", "branch": run.get("branch")}


def _failed_since(green: dict, seen: dict | None) -> bool:
    """Whether the last run observed failed after this green was recorded.

    A green stands until a run after it fails: read alone, it stood for the work that failed
    since, from any tree whose own red record was not the failing tree's. A run stopped for
    the founder is no verdict (decision 0044), and `cut_short` says what it leaves standing.
    """
    return bool(seen and seen.get("passed") is False and not seen.get("cut_short")
                and _at(seen) > _at(green))


def _at(record: dict) -> float:
    """When a run record was written, 0.0 where it does not say."""
    try:
        return float(record.get("at") or 0)
    except (TypeError, ValueError):
        return 0.0


def _covers_the_red_run(ctx: GitContext, entry: dict, executed: int | None) -> bool:
    """Whether this green run is at least as much suite as the one that went red.

    `executed` comes from the run's stdout, which the gated party writes (`@echo '2 passed'`),
    but still catches honest narrowings (one file, a filter); only against a mark this same gate
    took (#234). The declared count is read off the test FILES by this gate: it is what stops
    "delete the failing test" from being the cheapest way out.
    """
    reached = int(entry.get("executed") or 0) if _counted_by_this_gate(entry) else 0
    if executed is not None and executed < reached:
        return False
    return _shed_tests(ctx, entry) is None


def _shed_tests(ctx: GitContext, entry: dict) -> tuple[int, int] | None:
    """(declared now, declared when it went red) where the tree under the record's suite declares
    fewer tests than it did then, which no pass of any run can make up for; None otherwise."""
    was = int(entry.get("declared") or 0)
    if not was:
        return None
    # In the subtree the record was written for, or the comparison is between two different
    # things: a scoped suite's count against the whole repository's is always a shortfall,
    # and a red record for `mobile/` could then never be cleared by anything (#206). And in
    # the languages it was counted in, for the same reason (#290).
    now = testcount.count_tree(ctx.worktree_root / str(entry.get("path") or ""),
                               suffixes=_declared_in(entry))
    return (now, was) if now < was else None


def _why_nothing_clears_it(ctx: GitContext, entry: dict) -> str:
    """Why no run made here can clear `entry`, or "" when one can: its suite's directory is gone
    from the tree, or the tree there has shed tests since it went red (`_shed_tests`).

    Said in place of a run to make. Named as clearing it, `claude-bp verify` would be the promise
    #287 was about: a run nobody can make, or one whose pass changes nothing.
    """
    path = str(entry.get("path") or "")
    if path and not hostos.is_dir(ctx.worktree_root / path):
        return f"{path} is no longer in this tree"
    shed = _shed_tests(ctx, entry)
    if shed is None:
        return ""
    held = _declared_in(entry)
    files = f" in {', '.join(sorted(held))} files" if held else ""
    return (f"{path or 'the tree'} declares {shed[0]} test(s){files} where it declared {shed[1]} "
            "when it went red, and a suite that has shed tests does not go green")


def _on_this_branch(ctx: GitContext, entry: dict) -> bool:
    """Whether `entry` is about the branch this tree has checked out, so a run here is of its
    code: the one reading every caller takes (decision 0064). A record of another branch stays in
    a tree that moved on: run on this branch's code, its pass would have cleared a failure nobody
    ran again. A record that names no branch is read as this branch's, so a failure it holds is
    named, never dropped as somebody else's."""
    return str(entry.get("branch") or ctx.branch) == ctx.branch


def _no_red_of_this_branch(ctx: GitContext) -> bool:
    """Whether no red record of this branch stands in this tree, so a pass here is this branch's
    green. A record another branch left stands in no way of this one (#290): over it, a pass
    on this branch wrote no green, and its failed pre-push run stood whatever passed (#466)."""
    entry = red(ctx)
    return entry is None or not _on_this_branch(ctx, entry)


def clear_red(
    ctx: GitContext, command: list[str] | None = None, executed: int | None = None,
    suite=None,
) -> bool:
    """A green run clears the red record only when it is the SAME run that went red. True when a
    recorded failure was cleared.

    A different command passing says nothing of the failing one: an agent's narrower
    `Makefile` `test:` target, preferred by `detect_test_command`, would erase the record and
    manufacture a green for a regression. Same SUITE before same command: `suite` is the one
    that passed, None for the repository; every witnessed run records itself as the bare runner,
    so a green `pytest` in `backend/` must not clear `web/`.
    """
    entry = red(ctx)
    # Only this branch's record: a pass here is of this branch's code, and another branch's
    # failure was never run again by it (#290). `claude-bp verify` runs here over another
    # branch's record to answer this branch's failed run (#459), and cleared it (#466 review).
    if not entry or not _on_this_branch(ctx, entry) or not _answers_for(ctx, entry, command, suite):
        return False

    # Matching the command's NAME is not enough, and this is where the first fix fell
    # short. Three routes kept argv byte-identical while changing what it executed:
    # editing a Makefile recipe behind an unchanged `make test`; letting an honest wider
    # failure overwrite the record's `command` first and then narrowing THAT; and simply
    # deleting the failing test so the same command runs a smaller suite. The identity
    # the check compared against was written by the party being gated.
    #
    # So compare what the run DID. A green that executed fewer tests than the red run did
    # is not the same suite passing, it is a smaller suite passing, and the difference is
    # invisible in argv. Costs one comparison and catches all three routes: 2 tests -> 1,
    # 2 -> 1, and 1 -> 0.
    if not _covers_the_red_run(ctx, entry, executed):
        return False

    store.tier_a(ctx, RED_SUITE_FILE).unlink(missing_ok=True)
    return True


# How the witness records a run it drove itself: the bare runner, never a recipe.
_WITNESSED_RUNNERS = tuple(witness.SUFFIX)


def _answers_for(ctx: GitContext, entry: dict, command: list[str] | None, suite) -> bool:
    """Whether a pass of `command`, run as `suite` (None for the repository), is the run `entry`
    went red on, or the founder's word for that run. With no command, the suite alone decides.

    The founder's word is the command they declared for the record's suite (`_founders_suite`),
    run where declared, in a file no session writes; it answers only for the gate's OWN run
    (`pytest`, `go`). A record of any other command is that command's to clear (#268).
    """
    path = str(entry.get("path") or "")
    ran_as = "" if suite is None else suite.path
    if command is None:
        return ran_as == path
    recorded, passed = list(entry.get("command") or []), list(command)
    if ran_as == path and _same_command(recorded, passed):
        return True
    founders = _founders_suite(ctx, path) if _witnessed(recorded) else None
    return founders is not None and passed == list(founders.command) and ran_as == founders.path


def _witnessed(command: list) -> bool:
    """Whether a recorded command is a run the gate drove itself, as the witness records one."""
    return len(command) == 1 and command[0] in _WITNESSED_RUNNERS


def _same_command(recorded: list, passed: list) -> bool:
    """Whether a green of `passed` is the command that went red as `recorded`.

    Byte for byte, except: a run the gate WITNESSED (the runner itself, configuration
    neutralised, count floored) answers for a recorded command that started that same runner
    over the same suite; otherwise a `python3 -m pytest -q` record stayed red after the gate
    drove pytest itself. A recipe is not the runner it wraps (`make check` answers for `pytest`
    only as the founder's declared suite, `_answers_for`); a narrower command line never does.
    """
    if recorded == passed:
        return True
    return _witnessed(passed) and _invokes(recorded, passed[0])


def _founders_suite(ctx: GitContext, path: str) -> suites.Suite | None:
    """The suite the founder's own word runs for the files at `path`, "" being the repository's,
    or None where they declared nothing for them. Its `path` is where that command runs.

    `test_commands` for a path they named. `test_command` for the repository, and for a path
    this gate only DETECTED: the founder never named that subproject, and their command for the
    repository is what answered for its files before anything was guessed (decision 0012). A
    guess must not make a record harder to clear than it was — and it did: the gate's `pytest`
    in a detected `backend/` went red, and their `test_command` passing could not clear it,
    because the record named a suite only the gate's own run of it was ever counted as (#287).
    """
    from . import config

    named = [suite for suite in suites.declared(config.load(ctx).test_commands)
             if path and suite.path == path]
    if named:
        return named[0]
    whole = config.founders_test_command(ctx)
    return suites.Suite("", tuple(whole), True) if whole else None


def _invokes(command: list, runner: str) -> bool:
    """Whether a command line starts `runner` itself rather than something around it."""
    names = [PurePosixPath(str(part).replace("\\", "/")).name for part in command]
    if runner == "go":
        return names[:2] == ["go", "test"]
    return names[:1] == [runner] or _dash_m(command) == runner


def red_problem(ctx: GitContext, branch: str = "") -> str:
    """The blocker line for a recorded failure, naming the run it judged. "" when green.

    One builder for the merge gate and the ship report, so both give one answer. It ends naming
    the run that clears it: "that same command passing" left sessions running `pytest` variants
    that clear nothing (#287). With `branch` given (every caller gives this tree's), a record of
    another branch gives "" (`_on_this_branch`); one naming no branch is this one's.
    """
    entry = red(ctx)
    if not entry or (branch and not _on_this_branch(ctx, entry)):
        return ""
    ran = " ".join(entry.get("command") or ["?"])
    gates = ", the Stop gate's own run" if _witnessed(list(entry.get("command") or [])) else ""
    # Named, never dropped. A red run in a shared tree is still a failure somebody has to
    # resolve, and a merge gate that waved it through on "it might have been the
    # neighbours" would be accepting an assertion in place of a run (decision 0004). What
    # changes is that the reader is told where to re-run it to find out.
    shared = str(entry.get("shared_with") or "")
    where = f", in a tree sharing its database with {shared}" if shared else ""
    # WHICH suite, when the repository has more than one. "the test suite is red" over a
    # repository with a backend and a mobile app names neither, and the reader then cannot
    # tell whether it is about the code in front of them.
    scoped = f" for {entry['path']}" if entry.get("path") else ""
    return (f"the test suite is red{scoped} — recorded for `{ran}`{gates}{_ago(entry)}{where}; "
            f"{_how_it_clears(ctx, entry)}")


def _how_it_clears(ctx: GitContext, entry: dict) -> str:
    """The end of a refusal over `entry`: the run that clears it and where it can be made, or
    why none can — never a run that `verify_now` would then decline to make."""
    if not _on_this_branch(ctx, entry):
        _, clears, _ = _clearing_run(ctx, entry)
        return ("a run in a session's own shell does not clear it, and one this plugin watches "
                f"does: `claude-bp verify` runs {clears} with `{entry.get('branch')}` checked "
                "out in this tree, where the record is, and its pass clears it")
    blocked = _why_nothing_clears_it(ctx, entry)
    if blocked:
        return f"no run clears it while {blocked}: that is the founder's to decide"
    _, clears, _ = _clearing_run(ctx, entry)
    return ("a run in a session's own shell does not clear it, and one this plugin watches "
            f"does: `claude-bp verify` runs {clears}, and its pass clears it")


def _clearing_run(ctx: GitContext, entry: dict) -> tuple[suites.Suite, str, bool]:
    """(suite, how it is named, whether it runs as its command): the run whose pass clears
    `entry`. What `verify_now` makes, and what a refusal names, so the two never disagree.

    A record of a command is that command's to clear. A record of the gate's own run (`pytest`,
    `go`) is the founder's command to clear where they declared one for its suite (`_answers_for`),
    and that run's again where they did not. As its command means `suite.command` is what runs,
    never the runner the gate would drive in its place: their `make test` is the project's own
    run, which is what was asked for, and not a bare `pytest` on the database beside it (#287).
    """
    from . import config

    path = str(entry.get("path") or "")
    recorded = list(entry.get("command") or [])
    if not _witnessed(recorded):
        return suites.Suite(path, tuple(recorded), True), f"`{shlex.join(recorded)}` again", True
    founders = _founders_suite(ctx, path)
    if founders is not None:
        return founders, f"`{shlex.join(founders.command)}`, {_whose(founders)}", True
    where = f" in {path}" if path else ""
    return (_suite_at(ctx, config.load(ctx), path),
            f"the gate's own `{recorded[0]}`{where} again", False)


def verify_now(ctx: GitContext) -> tuple[str, Verdict | None, bool]:
    """Make, now, the run that clears this tree's red record (`_clearing_run`): (how it was named,
    its verdict, whether it cleared the record). Verdict None where nothing ran; the name is why.

    `claude-bp verify`: only a run this plugin watches clears a record (#287). Recorded as the
    Stop gate records, under the same count guards, never answered from the remembered failure
    (decision 0013). Only for a record about this branch. With none, a failed run with nothing
    passed since (`failed_run`, the pre-push hook's) is made again (#459); with neither, nothing
    is run. Another branch's record is that branch's to clear (#290).
    """
    if _inside_our_own_run(ctx):
        return "this is inside a run the gate started, and such a run starts no other", None, False
    entry = red(ctx)
    if entry and not _on_this_branch(ctx, entry):
        theirs = entry.get("branch")
        if failed_run(ctx) is None:
            return (f"the red record here is about `{theirs}`, and this tree is on "
                    f"`{ctx.branch}`: it does not stand in `{ctx.branch}`'s way, and a run here "
                    f"would judge other code. With `{theirs}` checked out here, this clears it",
                    None, False)
        # Another branch's record stands in no way of this one's, and hides nothing of it: this
        # branch's failed run is still answered here (#466 review).
        entry = None
    if not entry:
        return _answer_the_failed_run(ctx)
    blocked = _why_nothing_clears_it(ctx, entry)
    if blocked:
        return f"no run clears the red record while {blocked}", None, False
    named, verdict = _make_the_clearing_run(ctx, entry)
    return named, verdict, verdict is not None and red(ctx) is None


def _answer_the_failed_run(ctx: GitContext) -> tuple[str, Verdict | None, bool]:
    """`verify_now` where no red record of this branch stands: make again the branch's run that
    failed with nothing passed since (`failed_run`, #459), or say why there is nothing to run."""
    failed = failed_run(ctx)
    if failed is None:
        return ("nothing is on record as red in this tree, nor a run on this branch that "
                "failed with nothing passed since, so there is nothing for it to clear", None, False)
    blocked = _why_nothing_clears_it(ctx, _as_record(failed))
    if blocked:
        return f"no run answers the failed run while {blocked}", None, False
    theirs = red(ctx)
    named, verdict = _make_the_clearing_run(ctx, _as_record(failed))
    if theirs is not None and red(ctx) != theirs:
        # Another branch's record is that branch's failure, never dropped (decision 0064): a
        # rerun failing here wrote over it, and this branch's failed run already stands for it.
        store.write_json(store.tier_a(ctx, RED_SUITE_FILE), theirs)
    return named, verdict, verdict is not None and failed_run(ctx) is None and \
        not red_problem(ctx, ctx.branch)


def _make_the_clearing_run(ctx: GitContext, entry: dict) -> tuple[str, Verdict | None]:
    """Make `entry`'s clearing run (`_clearing_run`) now, recorded as the Stop gate records its
    runs: (how it was named, its verdict), the name saying why where nothing could be started."""
    suite, named, as_command = _clearing_run(ctx, entry)
    tree = tree_hash(ctx)
    try:
        verdict = (_verify_by_declared_command(ctx, suite, tree) if as_command
                   else _run_one(ctx, suite, tree))
    except witness.RanOutOfTime as killed:
        verdict = _too_long_to_witness(killed.seconds, suite)
    if verdict is None:
        return f"{named} could not be started here", None
    return named, verdict


def _whose(suite: suites.Suite) -> str:
    """Where the founder declared the command `suite` runs: the words a refusal names it by."""
    return ("this suite's command in config.json" if suite.path
            else "the test_command in config.json")


def _suite_at(ctx: GitContext, cfg, path: str) -> suites.Suite:
    """The suite the gate plans for `path`, "" being the repository's, with the command it would
    run where it cannot drive the runner itself; no command where it plans none there now."""
    if not path:
        return suites.Suite("", tuple(cfg.test_command or ()), True)
    known = [suite for suite in suites.scoped(ctx, cfg) if suite.path == path]
    return known[0] if known else suites.Suite(path, (), False)


def _ago(entry: dict) -> str:
    """How long the failure has stood, or nothing when the record cannot say.

    `first_seen`, which is the field this record actually carries and is preserved across
    re-observations — so this is how long the branch has been broken, not when it was last
    noticed. An absent stamp reads as absent: the first version defaulted it to zero and
    announced "20685d ago", which is 1970 wearing the clothes of a measurement.
    """
    try:
        stamped = float(entry.get("first_seen") or 0)
    except (TypeError, ValueError):
        return ""
    since = time.time() - stamped
    if not stamped or since <= 0:
        return ""
    days = int(since // 86400)
    return f", {days}d ago" if days else f", {max(1, int(since // 3600))}h ago"


def red(ctx: GitContext) -> dict | None:
    got = store.read_json(store.tier_a(ctx, RED_SUITE_FILE), default=None)
    return got if isinstance(got, dict) and got.get("command") else None


def red_line(ctx: GitContext) -> str:
    """One line for the board. Silent when the suite is green."""
    entry = red(ctx)
    if not entry:
        return ""
    lasted = _lasted(entry.get("first_seen"))
    ran = " ".join(entry.get("command") or [])
    shared = str(entry.get("shared_with") or "")
    if shared:
        # NOT "fix it before new work". This line reaches every session in the repository
        # at once, and on a run that shared its database with a neighbour it idled ten
        # chats over a suite that passed on the same commit in an isolated tree, and sent
        # one of them hunting a schema mismatch that did not exist (#182). It still says
        # what happened and who saw it; what it no longer does is stop everybody else on
        # a result nobody has reproduced.
        seen_in = Path(str(entry.get("tree") or "")).name or "another tree"
        return (
            f"SUITE RED in {seen_in} — `{ran}` failed there {lasted} ago, but that tree "
            f"shares its database with {shared}, so the failure may be the neighbours "
            "rather than the code. A run where the database is nobody else's decides it."
        )
    if _unconfirmed(ctx, entry):
        return (
            f"RED SUITE on {entry.get('branch', '?')}, unconfirmed: `{ran}` last failed "
            f"{_lasted(entry.get('last_seen') or entry.get('first_seen'))} ago, on other code "
            "than this tree holds, and nothing has run it here since. Run it once before "
            f"taking it as true{_verify_here(ctx, entry, ': `claude-bp verify`')}."
        )
    return _standing_red_line(ctx, entry, lasted)


def red_glance(ctx: GitContext) -> tuple[bool, str]:
    """The red record as the founder's glance shows it: whether it stands, and the pane's row.

    (False, "") while the suite is green. It stands where `red_line` tells every session to fix
    it first, so neither a run beside a neighbour's database nor history about other code than
    this tree holds reads "suite red" under the prompt. Asked every minute in every session
    (decision 0076): it never counts the tree's tests, which only naming the run that clears the
    record needs (`_verify_here`).
    """
    entry = red(ctx)
    if not entry:
        return False, ""
    ran = " ".join(entry.get("command") or [])
    scoped = f" in {entry['path']}" if entry.get("path") else ""
    if entry.get("shared_with"):
        tree = Path(str(entry.get("tree") or "")).name or "another tree"
        return False, (f"`{ran}`{scoped} failed in {tree}, which shares its database with "
                       f"{entry['shared_with']}: maybe the neighbours', not the code")
    if _unconfirmed(ctx, entry):
        seen = _lasted(entry.get("last_seen") or entry.get("first_seen"))
        return False, f"`{ran}`{scoped} failed {seen} ago on other code, and has not run here since"
    lasted = _lasted(entry.get("first_seen"))
    since = "just now" if lasted == "just now" else f"for {lasted}"
    return True, f"`{ran}`{scoped} fails on {entry.get('branch', '?')}, red {since}"


def _standing_red_line(ctx: GitContext, entry: dict, lasted: str) -> str:
    """The board's line for a failure that stands: which run, of which suite, and the run that
    clears it. "`pytest` does not pass" was read by a session that then ran `pytest` and watched
    it pass; what had not passed was the Stop gate's own run of one suite (#287)."""
    ran = " ".join(entry.get("command") or [])
    scoped = f" in {entry['path']}" if entry.get("path") else ""
    gates = " (the Stop gate's own run)" if _witnessed(list(entry.get("command") or [])) else ""
    again = "; `claude-bp verify` runs it again where this plugin watches it"
    return (
        f"RED SUITE on {entry.get('branch', '?')} — failing for {lasted}. "
        f"`{ran}`{scoped}{gates} does not pass. Fix it before new work"
        f"{_verify_here(ctx, entry, again)}."
    )


def _verify_here(ctx: GitContext, entry: dict, said: str) -> str:
    """`said` where `claude-bp verify` in this tree would make a run that can clear `entry`, and
    "" where it would decline: a board that names it must not send anybody to a refusal."""
    return said if _on_this_branch(ctx, entry) and not _why_nothing_clears_it(ctx, entry) else ""


# How long a failure stays news without being seen again. A record is written where a suite
# failed and cleared where it next passes, and a checkout nobody runs a suite in keeps it:
# a founder's main checkout, where every session starts, said "failing for 29d … Fix it
# before new work" over a run a 1.72.0 gate made on the first of the month, on code the tree
# had moved 103 commits past since.
UNCONFIRMED_AFTER = 24 * 3600


def _unconfirmed(ctx: GitContext, entry: dict) -> bool:
    """Whether a red record is older than `UNCONFIRMED_AFTER` and about other code than the tree
    it is read in: history to rerun, rather than the state of this tree."""
    try:
        seen = float(entry.get("last_seen") or entry.get("first_seen") or 0)
    except (TypeError, ValueError):
        seen = 0.0
    if time.time() - seen < UNCONFIRMED_AFTER:
        return False
    return str(entry.get("tree_hash") or "") != tree_hash(ctx)
