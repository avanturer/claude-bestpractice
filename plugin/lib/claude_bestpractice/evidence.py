"""The evidence gate — the spine of the plugin.

The agent's prose is discarded. Completion is accepted only when the gate has itself
run the test suite against the code as it stands and seen it exit zero.

An earlier version accepted a machine-readable artifact that was newer than the newest
changed file. Three attacks broke it, and none needed an adversary: a hand-written
four-line JUnit file was accepted over a committed, genuinely failing test; an artifact
from a different project in 2019 was accepted; and `touch junit.xml` cleared the
freshness check on stale evidence. A file asserting that tests passed is prose with
angle brackets. So the gate stops reading assertions and runs the thing.

Why this shape and not a smarter one:

* Self-report is measured worthless. Submit rate 0.97 against a test-verified resolve
  rate of 0.65 for the strongest model in the study; two different guard prompts moved
  it by exactly zero.
* An LLM judge does not close the gap: no configuration across five judges and five
  prompt strategies beat AUROC 0.65, while a plain TF-IDF baseline hit 0.83-0.95.
  So nothing here calls a model.
* False success collapses from ~45-76% to 3% in the one benchmark domain where the
  environment verifies state independently. Same models. The verifier is the variable.

The suite runs whenever there is material change. There is deliberately no result
cache: one was tried, and every way of keying it turned out to be a way of answering
"the tests pass" without the tests having passed.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from . import __version__, freeze, hookio, plan, provenance, redact, store, suites, testcount, witness
from .gitctx import GitContext, changed_files, quiet_env

# Consecutive Stop blocks before we stop blocking and leave a durable marker instead.
# The platform overrides the hook after 8, so escalating past that just burns turns.
MAX_CONSECUTIVE_BLOCKS = 4

# How much of the declared suite a run may miss before it stops counting as a witnessed
# green. Loose on purpose: parametrisation, generated cases and language-specific
# idioms all make the structural count approximate, and a false accusation here costs
# the founder a finish. Half the suite going missing is not approximation.
NARROW_RUN_SHORTFALL = 0.5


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


@dataclass
class Verdict:
    ok: bool
    reason: str
    artifact: Artifact | None = None
    # Allowed, but the gate could not witness a run — no runner is detectable, so the
    # only thing available was an artifact, and an artifact is forgeable. Neither block
    # (the founder could never finish) nor pretend (that is what "no enforcement" looks
    # like): let the turn end and put it on the permanent record.
    unverified: bool = False


def find_artifacts(root: Path, globs: list[str]) -> list[Path]:
    seen: dict[Path, None] = {}
    for pattern in globs:
        for path in root.glob(pattern):
            if path.is_file():
                seen[path.resolve()] = None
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
                    disconnected=disconnected, answered=answered)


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

    By what the exception said, never by pytest's phase. A connection the test body opened
    breaks there as a FAILURE, and one a fixture opened breaks at setup as an ERROR: 54 ERRORs
    and 1 FAILURE, all `server closed the connection unexpectedly`, were filed red because the
    one in a body was counted as the code's (#355, #339). An assertion never counts, whatever
    it quotes (`_ASSERTED`).

    Read off the message, where pytest puts the exception a test broke on, or the last line of
    the text where a writer leaves the message out: never the traceback above it, whose source
    lines may say anything. Per element, as the suite's `failures` and `errors` count them.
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
    return tuple(out[:8])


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

    A jest project without `jest-junit` was told to write JUnit through it, a command it could
    not run (#358). The fields are those jest's `formatTestResults` writes (its configuration
    docs, `testResultsProcessor`; checked against jest 29.7's output and jest's source):
    `numTotalTests` counts the passed, failed, pending and todo tests, and a test file that
    could not run at all, an import that failed, has no test in it and is counted only in
    `numRuntimeErrorTestSuites`, with `numFailedTests` at 0. Counted here as one broken test
    each, as pytest counts a collection error, so such a run never reads "1/1 passed".
    `success` is jest's own verdict, and nothing passes without it.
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


# Where this gate asks for a report it reads instead of witnessing a run, under Tier A and
# kept out of git by `worktree.hide`. In the working tree, because that is the one place both
# ends can reach: Claude Code's sandbox lets a command write the tree and its own temp
# directory, which is not the temp directory this hook sees, and `.git` is a path it asks the
# founder about. Out of git, because the report the gate asked for must not be what refuses
# the merge: a `backend/` suite was told to "run your test suite with a JUnit XML reporter",
# the session wrote one to a file the repository tracks, and the tree read as uncommitted
# work from then on (#261).
REPORTS_DIR = "test-reports"


# The reports this gate names, by format: JUnit for every runner that writes it, and the JSON
# jest writes with nothing installed (#358). Read in one place, so the one it asked for is read.
JUNIT_REPORT = "junit.xml"
JSON_REPORT = "report.json"


def report_path(ctx: GitContext, suite=None, name: str = JUNIT_REPORT) -> Path:
    """Where this gate asks `suite` to write its report called `name`, and reads it first.

    One per suite, under the suite's own path, so a report about `backend/` never answers for
    `mobile/`; `junit.xml` at the top for the repository's own suite.
    """
    where = PurePosixPath(suite.path).parts if suite is not None and suite.path else ()
    return store.tier_a(ctx, REPORTS_DIR, *where, name)


def _ready(ctx: GitContext, report: Path) -> Path:
    """`report`, with its directory made and kept out of git, so a command naming it runs as
    printed and what it writes is never anybody's uncommitted work."""
    from . import worktree

    with contextlib.suppress(OSError):
        report.parent.mkdir(parents=True, exist_ok=True)
    worktree.hide(ctx)
    return report


# A gate that tells a Node project to run pytest is a gate the agent learns to ignore.
# `{report}` is filled with `report_path`, and `{python}` with how the suite's own project starts
# Python (`witness.python_for`); Cargo, Maven and Gradle write where their build puts reports, so
# their lines name that place instead.
_PYTEST = "{python} -m pytest --junitxml={report}"
# go-junit-report reads `go test -v`: without `-v` a passing test prints nothing for it to
# count, and the report it wrote said no test had run.
_GO = "go test -v ./... 2>&1 | go-junit-report -iocopy -out {report}"
_ARTIFACT_HINTS: list[tuple[str, str]] = [
    ("pytest.ini", _PYTEST),
    ("tox.ini", _PYTEST),
    ("Cargo.toml", "cargo nextest run --profile ci   # writes target/nextest/ci/junit.xml"),
    ("go.mod", _GO),
    ("pom.xml", "mvn -q test   # surefire writes target/surefire-reports/*.xml"),
    ("build.gradle", "gradle test   # writes build/test-results/test/*.xml"),
    ("Gemfile", "bundle exec rspec --format RspecJunitFormatter --out {report}"),
    ("package.json", "npx vitest run --reporter=junit --outputFile={report}"),
    ("pyproject.toml", _PYTEST),
]
# Jest writes JUnit through the `jest-junit` reporter, where the project has it. Named for a project
# that runs jest: fuddy's mobile app was told to run vitest, which it does not have, over its jest
# suite (on 2.2.0).
_JEST = "JEST_JUNIT_OUTPUT_FILE={report} npx jest --ci --reporters=default --reporters=jest-junit"
# Where it has not, jest's own JSON, which needs nothing installed: the same app had no
# `jest-junit`, and the line above was a command it could not run (#358).
_JEST_JSON = "npx jest --ci --json --outputFile={report}"

# The runners this gate drives itself (`witness.detect`), by the name a run it stopped carries.
_DRIVEN = {"pytest": _PYTEST, "go": _GO}


def artifact_hint(ctx: GitContext, suite=None, runner: str = "") -> str:
    """How THIS suite should write its report: one command, run where the suite is, writing
    to `report_path`.

    The runner this gate drove when it is the one that was stopped; otherwise inferred from
    what is on disk where the suite runs. The suite's directory, not the repository's: the
    markers were read at the top of the tree, so a `backend/` suite got no command and no path
    at all (#261).
    """
    from . import witness

    root = _root_of(ctx, suite)
    command = _DRIVEN.get(runner) or next(
        (line for marker, line in _ARTIFACT_HINTS if (root / marker).exists()), "")
    if command == dict(_ARTIFACT_HINTS)["package.json"]:
        command = _jest_line(root) or command
    name = JSON_REPORT if command == _JEST_JSON else JUNIT_REPORT
    report = shlex.quote(str(_ready(ctx, report_path(ctx, suite, name))))
    if not command:
        return f"run your test suite with a JUnit XML reporter writing {report}, then finish"
    python = shlex.join(witness.python_for(root, ctx.worktree_root))
    return f"cd {shlex.quote(str(root))} && {command.format(report=report, python=python)}"


def _jest_line(root: Path) -> str:
    """The command that has the Node project at `root` write a report, where it tests with jest
    and not vitest, by its package.json: JUnit through `jest-junit` where it depends on that,
    else jest's own JSON. "" for any other project."""
    try:
        manifest = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    sections = {key: manifest.get(key) for key in ("dependencies", "devDependencies", "scripts")
                if isinstance(manifest, dict) and isinstance(manifest.get(key), dict)}
    named = " ".join(f"{name} {value}" for section in sections.values()
                     for name, value in section.items())
    if "jest" not in named or "vitest" in named:
        return ""
    declared = {**sections.get("dependencies", {}), **sections.get("devDependencies", {})}
    return _JEST if "jest-junit" in declared else _JEST_JSON


def newest_source_mtime(root: Path, relpaths: list[str]) -> float:
    newest = 0.0
    for rel in relpaths:
        try:
            newest = max(newest, (root / rel).stat().st_mtime)
        except OSError:
            continue
    return newest


def _is_exempt(rel: str, exempt: list[str], globs: list[str], byproducts: set[str]) -> bool:
    """Whether one changed path can be ignored. Three rules, each earned by a defect.

    PREFIX for exempt paths, and never a component match: applying the component rule to
    every exempt entry made `app/reports/generator.py` and anything under a directory
    called docs/ or target/ invisible, so a red suite in ordinary domain code finished
    silently green.

    A TEST (`testcount.a_test_path`, wherever it lies) is exempt from scope drift and from
    nothing else. Test directories are on the default list so that the test this gate demands
    is not called spill, and read here as well the list
    left a turn whose whole diff was a test with nothing to verify: a new failing test, or
    an existing one broken or skipped, finished silently while the suite run by hand said
    FAILED. A change to a test is exactly a change the suite has to answer for.

    A byproduct directory never hides SOURCE. `coverage/` is a report directory in most
    repositories and a package in some, `reports/` is a service in plenty, and only the
    extension separates them — a coverage report is not written in Python. The rule leans
    the safe way: a stray source file inside a real byproduct directory costs one
    unnecessary suite run, while the reverse never runs the suite at all.

    The artifact this gate demands is matched AS A GLOB. The caller used to truncate
    `reports/**/*.xml` to `reports` and pass it as a prefix, which exempted every file
    under reports/ — so a repository whose source lived there had that service made
    invisible and Stop exited 0 over a real regression.
    """
    if any(plan.covers(p, rel) for p in exempt) and not testcount.a_test_path(rel):
        return True
    if byproducts & set(rel.split("/")) and not rel.endswith(SOURCE_SUFFIXES):
        return True
    return any(PurePosixPath(rel).match(pattern) for pattern in globs)


def material_changes(
    changed: list[str], exempt: list[str], artifact_globs: list[str] | None = None
) -> list[str]:
    """Drop paths that cannot break anything.

    The plugin's own state files land in the working tree untracked, so without this
    the gate demands a test run to justify its own bookkeeping — which trains the
    agent that the gate is noise.
    """
    byproducts = {p.rstrip("/") for p in RUN_BYPRODUCTS}
    globs = list(artifact_globs or ())
    return [rel for rel in changed if not _is_exempt(rel, exempt, globs, byproducts)]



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

    A per-process value cannot work — the child is a different process and would never
    match, so the guard silently stops guarding and the gate recurses. A bare flag cannot
    work either: `export CLAUDE_BESTPRACTICE_VERIFYING=1` in a shell profile would switch the
    evidence gate off everywhere. So the token is unguessable AND shared, and it only
    exists on disk while a run this gate started is actually in flight.

    One file per run, named by its token. It was one file for the whole clone — Tier B is
    the common git directory, shared by every worktree — so a Stop in a sibling tree
    overwrote a run's token mid-flight, whichever run ended first deleted the other's, and
    the clean re-run never deleted its own: the guard lapsed exactly while two sessions
    were verifying at once, which is the ordinary state of this product.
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
    return bool(_NONCE.match(seen)) and store.tier_b(ctx, NONCE_DIR, seen).is_file()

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

    Everything else is forgeable. A JUnit file proves only that a file exists saying the
    tests passed — writing one by hand takes four lines, and `touch` defeats any
    freshness check based on mtime. Both were demonstrated against the previous version
    of this gate. So the gate stops reading claims and runs the suite itself.

    `seconds` is what the Stop hook has left, and it is the only limit: a fixed 300 on this
    path outlived #158's fix for the witnessed one, so a project's own `make test` of five
    minutes and a few seconds was killed at five, and the kill was then reported as a missing
    JUnit file. Running out raises `witness.RanOutOfTime`, which the caller turns into
    the same verdict as a witnessed run that outlasted the hook.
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


def verify(ctx: GitContext, globs: list[str], changed: list[str], command: list[str] | None = None,
           plan: list | None = None, deadline: float | None = None) -> Verdict:
    """Tier 1: the suite must have actually run, here, on this code, and passed.

    `changed` is passed in rather than recomputed so the caller decides what counts as
    material, and so one git invocation serves the whole gate. `command` is what turns
    a claim into evidence — without it the gate can only read an artifact, and an
    artifact on its own is unbound.

    `plan` is the suites the diff actually reaches (`suites.for_changes`). It is tried
    first and `command` is what answers for whatever it could not: a guessed subproject
    runner that will not start must leave the repository no worse verified than it was
    before anybody guessed (#206).

    `deadline` is when the Stop hook's time for running suites is spent, and everything run
    here shares it — the plan, and the repository's command after it. It is the caller's
    because the clean re-run that follows shares it too. Left out, the plan starts its own
    clock and a lone repository-wide run is given the whole budget, as before.
    """
    if not changed:
        return Verdict(True, "no changes to verify")
    # A run over acceptance tests changed since they were frozen proves what the edit made them
    # say, not the code (decision 0121).
    shifted = freeze.moved(ctx)
    if shifted:
        return Verdict(False, freeze.not_evidence(ctx, shifted))

    wide = list(command or ())
    if plan:
        settled = _verify_the_plan(ctx, globs, changed, plan, deadline, bool(wide))
        if settled is not None:
            return settled
        if any(not suite.path for suite in plan):
            # Already attempted as part of the plan. Running it a second time costs the
            # hook's remaining budget to learn what it just learned.
            wide = []

    if wide:
        bound = _verify_by_running(ctx, globs, wide, changed, deadline)
        if bound is not None:
            return bound

    return _verify_by_reading(ctx, globs, changed)


def _verify_the_plan(ctx: GitContext, globs: list[str], changed: list[str], plan: list,
                     deadline: float | None = None, stand_in: bool = False) -> Verdict | None:
    """Run the suites this change touched. None when the plan could not answer for them.

    A hard failure in any suite settles the turn immediately — there is nothing a later
    suite can say that makes a failing one pass. An unverified answer does not settle it,
    because a suite further down the plan may still be outright red, and the difference
    between "could not check" and "checked and broken" is the whole of decision 0002.

    The suites SHARE one deadline, the Stop's own. Each one used to be handed the Stop hook's
    entire budget, which is only sound while there is exactly one of them. A suite whose turn
    comes after that deadline is not started: every run is floored at a few seconds, so a long
    plan would carry the gate past the hook's own budget, where the harness kills it and
    nobody is told anything. It is named instead, and the finish is unverified.

    A suite that could not be witnessed at all is weighed by `_plan_answered`; `stand_in` is
    whether a repository-wide command exists to answer for one when nothing here already has.
    """
    deadline = time.time() + witness.timeout_for() if deadline is None else deadline
    answers: list = []
    unreached: list = []
    unwitnessed: list = []
    for suite in plan:
        if time.time() >= deadline:
            unreached.append(suite)
            continue
        verdict = _verify_one(ctx, globs, changed, suite, deadline)
        if verdict is not None and not verdict.ok:
            return verdict
        (unwitnessed if verdict is None else answers).append((suite, verdict))
    if not _plan_answered(answers, unwitnessed, stand_in):
        return None
    return _plan_verdict(answers, unreached)


def _plan_answered(answers: list, unwitnessed: list, stand_in: bool) -> bool:
    """Whether the suites that ran answer for the plan without the ones that could not start.

    A DETECTED suite that cannot start is a guess, and by decision 0012 it is dropped in
    favour of the repository-wide command — the finish must come out exactly as it would
    have had nobody guessed. It did not: one `web/` suite whose jest was not installed threw
    away the repository-wide run that had just passed, and the finish was refused over "No
    machine-readable test artifact found", while the same turn with detection off finished.
    So when that command has already answered here, or when there is none to answer, what
    ran is the answer; only a command that exists and has not run yet is still owed a turn.

    A DECLARED suite that cannot start is the founder's promise unmet, and is never dropped:
    the plan does not answer, and the caller falls back as it always has.
    """
    if not answers or any(suite.declared for suite, _ in unwitnessed):
        return False
    return not unwitnessed or any(not suite.path for suite, _ in answers) or not stand_in


def _plan_verdict(answers: list, unreached: list) -> Verdict:
    """One verdict for a whole plan that passed, as far as it was run.

    An UNVERIFIED answer from any suite carries: a suite that could only be read rather
    than witnessed does not become witnessed by standing next to one that was. A plan of
    one keeps that suite's own words, which is every single-project repository and every
    message this gate printed before plans existed.

    So does a suite the deadline left no time for, NAMED with the command that runs it:
    part of a plan passing is not the plan passing, and the files only that suite answers
    for were never looked at.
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
    return Verdict(True, "; ".join(f"{suite.label}: {v.reason[:300]}" for suite, v in answers))


def _verify_one(ctx: GitContext, globs: list[str], changed: list[str], suite,
                deadline: float | None = None) -> Verdict | None:
    """Witness ONE suite, in its own directory. None when nothing could be witnessed.

    The suite is run every time there is something material to verify. An earlier version
    cached the result against a hash of the changed files, and that cache was the single
    richest source of defects in this file: it was shared across worktrees on different
    commits, blind to gitignored state, keyed without the test command so one permissive
    run certified the tree forever, unable to clear a cached failure after the
    environment was fixed, and it hashed a path list that could exceed ARG_MAX. Every one
    of those is a way to answer "the tests pass" without the tests having passed.

    A recorded FAILURE is different in kind and is re-asserted rather than re-run, because
    the worst it can do is refuse a finish that was already refused. See `_standing_failure`.
    """
    if _inside_our_own_run(ctx):
        # Already inside a run this gate started. The suite must never be able to
        # re-enter the gate that launched it: a project whose test command ends in a
        # Stop event would otherwise recurse until something ran out of memory, and the
        # flag was being set on every child without anything ever reading it.
        return None

    tree = tree_hash(ctx)
    standing = _standing_failure(ctx, suite, tree, globs)
    if standing is not None:
        return standing
    return _run_one(ctx, globs, changed, suite, tree, deadline)


def _run_one(ctx: GitContext, globs: list[str], changed: list[str], suite, tree: str,
             deadline: float | None = None) -> Verdict | None:
    """Run ONE suite now, the gate's way, and record what it found. None when nothing could
    be witnessed and the suite has no command of its own to run.

    Apart from `_verify_one` so that a run asked for by name (`verify_now`) is a run, and never
    the failure remembered for `tree` (decision 0013): asking for one is the point, as a report
    of the suite passing already buys one (decision 0034).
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
    # ran out. Only the project's own command and the clean re-run carried one.
    nonce = _issue_nonce(ctx)
    try:
        seen = witness.run(ctx, {VERIFYING_ENV: nonce, **own}, suite.root(ctx), seconds)
    except witness.RanOutOfTime as killed:
        # FALLS THROUGH, and this is the whole correction. A suite longer than the hook
        # lives cannot be witnessed here by anyone — the harness kills the process, and no
        # setting can grant time it does not have. Refusing outright left the repository
        # blocked on every turn; reading the artifact its own run wrote is weaker evidence,
        # says so in the verdict, and is the only thing that can be true (#158).
        return _too_long_to_witness(ctx, globs, changed, killed.seconds, suite, killed.runner)
    finally:
        _retire_nonce(ctx, nonce)
    if seen is not None:
        return _judge_witnessed(ctx, seen, suite, tree, own)
    if not suite.command:
        # Nothing of its own to start. Only a run asked for by name meets one: a suite the gate
        # plans carries the command it was planned with.
        return None

    try:
        return _verify_by_declared_command(ctx, globs, suite, tree, seconds)
    except witness.RanOutOfTime as killed:
        # The same correction for the project's own command, which it never reached: this
        # run was capped at 300 seconds, and the kill was read as "no machine-readable test
        # artifact found" — advice to add a JUnit reporter to a suite that was simply long.
        return _too_long_to_witness(ctx, globs, changed, killed.seconds, suite)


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
        if rel not in out and _is_file(ctx.worktree_root / rel):
            out.append(rel)
    return out[:8]


def _is_file(path: Path) -> bool:
    """`Path.is_file`, for a name read out of somebody's test output.

    Such a name can be longer than a file name may be: a test about over-long names printed
    one, and `is_file` raised ENAMETOOLONG out of a gate that fails closed — every Stop
    refused with "gate failed (OSError ...)", the escalation counter never moving, and the
    failure the session had to fix never shown to it.
    """
    try:
        return path.is_file()
    except OSError:
        return False


def not_this_trees_code(ctx: GitContext, failing: list[str], changed: list[str]) -> str:
    """Why a red suite may be nothing to do with this session's change. "" when it is.

    The founder's ask: "прежде чем винить сессию, сверять — падают ли те же тесты на
    origin/main. Если на main они зелёные, это отставание дерева, и говорить надо об этом, а
    не о коде." A shared checkout three commits behind failed four tests that did not exist
    on the trunk, and the gate told a session whose work was already merged that its suite
    was red — which put it in the loop of #217 (#220).

    Answered by comparing the CODE rather than by running the trunk's suite: a second full
    run inside the longest-lived hook in this plugin costs the founder minutes on every
    refusal, and a run in a throwaway checkout of somebody else's commit has none of the
    dependencies installed. So this says what it knows — these files fail, they are not in
    your diff, and here is how they stand against the trunk — and never says the trunk is
    green, which it has not observed.

    Silent whenever any failing file IS in the session's diff. A session's own change is
    its own business, and excusing one failure in a set that includes theirs would be this
    gate helping to ship a break.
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
    same = [path for path in files if path not in differs]
    if not same:
        return ""
    return (
        f"\n  This may not be this session's change either: {', '.join(same[:3])} fails on code "
        f"identical to {trunk} and is not in this session's diff, so the trunk is red here too. "
        f"Report that rather than chasing it — `git log -1 {trunk} -- {same[0]}` names what last "
        "touched it."
    )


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

    A red suite is a claim about the code in front of the session, and a tree that lags the
    trunk runs code the trunk has already replaced: four tests failed in a shared checkout
    three commits behind, none of them failing on the trunk, and the gate told a session whose
    work was merged that its suite was red (#217, #219, #220).

    Named rather than acted on. Running the suite again at the trunk would be a second full
    run inside the longest-lived hook in this plugin, and merging the trunk in is a decision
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


def _standing_failure(ctx: GitContext, suite, tree: str,
                      globs: list[str] | None = None) -> Verdict | None:
    """The failure already observed for this suite on exactly this tree. None otherwise.

    Remembering a FAILURE is not the cache this module refuses to have. A cached pass
    answers "the tests pass" without the tests having passed, which is the one thing that
    must never be possible here; a cached failure can only refuse a finish that has already
    been refused, on a tree nobody has touched since it was refused for it. The asymmetry is
    the whole justification — this shortcut has no direction in which it can be generous.

    It cost a founder fourteen minutes of wall clock and four turns: the same backend suite,
    the same failure, four full runs, on a branch whose diff did not reach it and which this
    plugin had itself told to report the failure and stop (#206).

    Bounded four ways, so a suite that is red for the environment rather than the code
    cannot be held red by this: a dirty tree hashes to nothing and never matches, the
    record must name this same suite, and past `REASSERT_SECONDS` the suite runs again
    whatever the record says — a database that has since been fixed is then rediscovered
    within the hour rather than never.

    And the record must be this gate's own. "The answer cannot differ" holds for the same
    tree judged by the same gate, and an upgrade changes the gate: v1.69.2 fixed a run that
    reported 226 failures over a green suite, and the upgraded gate went on repeating that
    verdict on the tree it was reached on, word for word, at every Stop (#234).

    And no report of this suite may have passed since. A report is not a run this gate
    witnessed, so it clears nothing and passes nothing: it only sends the suite back to be
    run, which is the one thing this shortcut exists to save, and a forged one buys a run.
    Without it, 166 ERRORs of a database under load were repeated at every Stop while the
    project's own `make test` on the same commit wrote a report of 8228 passed (#266).
    """
    entry = red(ctx)
    if not _the_same_run(entry, suite, tree) or _passed_since(ctx, globs, suite, entry):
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


def _passed_since(ctx: GitContext, globs: list[str] | None, suite, entry: dict) -> bool:
    """Whether a report this gate reads for `suite`, written after `entry` was last seen,
    says the suite passed."""
    try:
        seen_at = float(entry.get("last_seen") or 0)
    except (TypeError, ValueError):
        return False
    for path in _reports(ctx, list(globs or []), suite):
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


def _too_long_to_witness(
    ctx: GitContext, globs: list[str], changed: list[str], seconds: float, suite, runner: str = ""
) -> Verdict:
    """The suite outran the hook. Read what the project's own run left, and name why.

    `runner` is the runner this gate drove, when that is what was stopped. Empty, what was
    stopped is the project's OWN command, `suite.command`, and the lever is different:
    `witness_exclude` only reaches a run the gate builds itself, and naming it for `make test`
    would be naming a switch that is not connected to anything.
    """
    verdict = _verify_by_reading(ctx, globs, changed, suite, runner)
    lever = (
        "  `witness_exclude` in .claude/claude-bestpractice/config.json names paths this "
        "gate should skip, if part of the suite is what makes it long."
        if runner else
        f"  `{' '.join(suite.command)}` is the project's own command. `test_commands` in "
        ".claude/claude-bestpractice/config.json can split it into suites by path, so a "
        "change runs only the part it reaches."
    )
    return Verdict(
        verdict.ok,
        f"This gate's own run was stopped at {int(seconds)}s — longer than the Stop hook "
        "lives, so it cannot be witnessed here whatever the settings say. Falling back to "
        "the artifact your run wrote.\n"
        f"  {verdict.reason}\n" + lever,
        verdict.artifact,
        unverified=True,
    )


def _reports(ctx: GitContext, globs: list[str], suite=None) -> list[Path]:
    """Every report this gate reads for `suite`, newest first.

    The ones it names (`report_path`), then what the configured globs find in the suite's own
    directory — the artifact search follows the suite (decision 0012) — and, as they always
    were, at the top of the tree.
    """
    named = (report_path(ctx, suite, name) for name in (JUNIT_REPORT, JSON_REPORT))
    found = [path.resolve() for path in named if path.is_file()]
    for root in dict.fromkeys((_root_of(ctx, suite), ctx.worktree_root)):
        found += find_artifacts(root, globs)
    return sorted(_untracked(ctx, list(dict.fromkeys(found))), key=_mtime, reverse=True)


def _untracked(ctx: GitContext, paths: list[Path]) -> list[Path]:
    """`paths` less the files git tracks: a tracked report is the repository's, not a run's.

    A checkout gives a tracked file a fresh mtime, so a `backend/test-results.xml` committed
    two months earlier, holding one failure, read as the newest report on the suite it was
    about, and a passing one would have read as a run nobody made.
    """
    from .gitctx import _run

    root = ctx.worktree_root.resolve()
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


def _shown(ctx: GitContext, path: Path) -> str:
    """A report as a refusal names it: from the top of the tree, since more than one place
    holds a `junit.xml`."""
    try:
        return path.relative_to(ctx.worktree_root).as_posix()
    except ValueError:
        return str(path)


def _verify_by_reading(ctx: GitContext, globs: list[str], changed: list[str], suite=None,
                       runner: str = "") -> Verdict:
    """Fall back to reading an artifact. Weaker, and the verdict says so.

    `suite` is the suite the report is about, and `runner` the runner this gate drove for it
    when that is what was stopped: together they say where the report is read and which
    command writes it there.
    """
    candidates = _reports(ctx, globs, suite)
    if not candidates:
        return Verdict(
            False,
            "No machine-readable test artifact found. Run the suite so it writes one:\n"
            f"  {artifact_hint(ctx, suite, runner)}\n"
            "A statement that tests pass is not accepted as evidence.",
        )

    artifact = None
    for path in candidates:
        artifact = parse_artifact(path)
        if artifact:
            break
    if artifact is None:
        return Verdict(
            False,
            f"Found {_shown(ctx, candidates[0])} but could not parse it as JUnit XML, a "
            "pytest JSON report or jest's `--json`. Emit one of those formats.",
        )

    source_mtime = newest_source_mtime(ctx.worktree_root, changed)
    if artifact.mtime < source_mtime:
        stale_by = source_mtime - artifact.mtime
        return Verdict(
            False,
            f"{_shown(ctx, artifact.path)} is {stale_by:.0f}s older than the newest changed "
            "file. It describes code that no longer exists. Re-run the suite:\n"
            f"  {artifact_hint(ctx, suite, runner)}",
            artifact,
        )

    if not artifact.passed:
        return Verdict(
            False,
            f"{_shown(ctx, artifact.path)}: {artifact.detail}. Fix the failures, then re-run:\n"
            f"  {artifact_hint(ctx, suite, runner)}",
            artifact,
        )

    return Verdict(
        True,
        f"{_shown(ctx, artifact.path)}: {artifact.detail} — UNBOUND. No test command could be "
        "run here, so this artifact was read, not witnessed, and a hand-written one is "
        "indistinguishable from a real one. `test_command` in "
        ".claude/claude-bestpractice/config.json makes finishing verifiable — that file is "
        "refused to sessions, so this is the founder's to set, not yours.",
        artifact,
        unverified=True,
    )


def _declared(ctx: GitContext, root: Path, runner: str = "") -> int:
    """The tests the tree under `root` declares, less what the gate's own run leaves out —
    what the founder excluded and the test files git ignores (`witness.left_out`) — so the
    count expects their absence. Only those `runner` runs where one of the gate's own is
    named (`witness.SUFFIX`), every language otherwise."""
    suffix = witness.SUFFIX.get(runner)
    return testcount.count_tree(root, witness.left_out(ctx, root), {suffix} if suffix else None)


def _verify_by_running(
    ctx: GitContext, globs: list[str], command: list[str], changed: list[str],
    deadline: float | None = None,
) -> Verdict | None:
    """Witness the REPOSITORY'S OWN command. Returns None to fall back to reading.

    One suite covering everything, which is what a single-project repository has and what
    answers for whatever no scoped suite claimed — by `deadline`, when a plan has already
    spent part of the Stop's time.
    """
    return _verify_one(ctx, globs, changed, suites.Suite("", tuple(command), True), deadline)


def _verify_by_declared_command(
    ctx: GitContext, globs: list[str], suite, tree: str = "", seconds: float | None = None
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
    verdict = _judge_green_run(ctx, globs, command, tail, started, suite)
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
    if clear_red(ctx, command, _executed_from_output(tail), suite) or red(ctx) is None:
        record_green(ctx, command, suite, tree)
    return verdict


def _judge_witnessed(ctx: GitContext, seen: witness.Witnessed, suite=None, tree: str = "",
                     env: dict[str, str] | None = None) -> Verdict:
    """A run this gate drove itself. The only path here that reads no project-authored number.

    `env` is what the run was started with, so that where a package imports from is asked
    of the same environment that imported it.
    """
    command = [seen.runner]
    root = _root_of(ctx, suite)
    if seen.lost_connection:
        return _lost_its_connection(ctx, seen)
    if not seen.ran_nothing and (seen.failed or seen.returncode != 0):
        record_red(ctx, command, seen.tail, suite, tree, executed=seen.executed)
        return Verdict(
            False,
            f"The suite FAILS on the code as it stands — {seen.failed} failing of "
            f"{seen.executed} run by the gate itself with {seen.runner}."
            f"{_what_broke(seen)}\n{seen.tail}" + behind_the_trunk(ctx) + f"\n{WATCHED}",
        )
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
    short = _short_of_the_tree(ctx, seen, suite)
    if short is not None:
        return short

    if clear_red(ctx, command, seen.executed, suite) or red(ctx) is None:
        record_green(ctx, command, suite, tree)
    return Verdict(True, f"{seen.executed} test(s) run by the gate itself via {seen.runner}"
                         + _recovered(seen))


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

    The tree-count floor applies HERE TOO. It was written for the weak fallback path and never
    wired into this one, so the strongest path became the one asking the fewest questions: it
    checked that a run passed and never that the run was this tree's suite. One line of
    `addopts = -k "not price"` therefore walked straight through the path built to stop exactly
    that.

    Held to the tests its runner runs, a run that falls short of the tree is narrowed, or whole
    for those in a tree that also declares tests of another runner. Counted over every language,
    the second read as the first: 27 pytest tests passing beside 1,338 Vitest ones were "narrowed",
    and no pass of the run that had gone red could clear its record (#290). It is that run
    passing, so it clears it; the Vitest tests ran nowhere, so it is no witnessed pass of the
    suite and writes no green, which a push would skip its own run on.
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
            if (entry / "__init__.py").is_file() and not entry.name.startswith((".", "_"))
            and not testcount.a_test_path(f"{entry.name}/__init__.py")]


def _shadowed_package(root: Path, env: dict[str, str] | None = None,
                      python: list[str] | None = None) -> tuple[str, str] | None:
    """A package that exists here but imports from somewhere else. Name and where.

    Asked of `python`, the interpreter the suite is run with (`witness.python_for`), where the
    caller has it. Asked of the gate's own, a `.venv` whose editable install pointed at
    another tree answered for nothing: the system interpreter imported this tree's copy, the
    suite imported the other's, and a regression here passed green.

    Found on a real repository: a clone of Flask with a genuine regression in `src/`
    pushed green, 491 tests passing, because a `.pth` from an unrelated editable install
    put a different copy of the same package first on `sys.path`. The gate ran the suite
    itself, observed exit 0, and was right about the exit code and wrong about the tree.

    This is the failure the clean-checkout re-run exists for, but that is gated on stage
    and every library is `prototype`, so on exactly the repositories most likely to be
    pip-installed the defence was off. This costs one interpreter start per top-level
    package before the gate's own run, and again on its green path.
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
            Path(where).resolve().relative_to(root.resolve())
        except ValueError:
            return name, where
    return None


def _first_artifact(root: Path, globs: list[str]) -> Artifact | None:
    for path in find_artifacts(root, globs):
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
            "A run that asserts nothing is not evidence. Make the tests runnable here, or "
            f"emit a machine-readable report: {artifact_hint(ctx, suite)}",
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
    ctx: GitContext, globs: list[str], command: list[str], tail: str, started: float, suite=None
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

    artifact = _first_artifact(_root_of(ctx, suite), globs)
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


# Installed dependencies are gitignored by every ecosystem, so a clean checkout has none
# of them and the suite fails on imports rather than on the code. Symlinking the real
# ones in was the obvious fix and the wrong one: a suite that writes anything —
# node_modules/.cache, a compiled artifact, a lockfile touch — then writes through the
# link into the founder's actual dependency tree. A verification step is not allowed to
# mutate the thing it is verifying.
#
# So the missing-dependency case is detected and reported as INCONCLUSIVE instead. A
# re-run that cannot import the project proves nothing about the committed tree, and
# reporting it as a failure is worse than not running it: it is a red result no correct
# work can clear.
_MISSING_DEPENDENCY = re.compile(
    r"(?i)(ModuleNotFoundError|ImportError: No module named|Cannot find module|"
    r"cannot find package|error: could not find|"
    r"no such file or directory: '?(?:node|npm|npx|cargo|go|bundle))"
)


# The module name inside an import failure, across the runners this plugin detects.
_UNRESOLVED = re.compile(
    r"(?i)(?:ModuleNotFoundError: No module named ['\"]([\w.]+)|"
    r"ImportError: No module named ['\"]?([\w.]+)|"
    r"Cannot find module ['\"]([^'\"]+))"
)


def _uncommitted_local_modules(ctx: GitContext, tail: str) -> list[str]:
    """Of the modules the committed tree could not import, which are your own uncommitted files.

    The discriminator the exemption was missing. `pandas` missing from a bare checkout is
    a dependency problem and says nothing; `src/helper.py` missing is the regression the
    clean re-run exists to catch, and both arrive as ModuleNotFoundError.
    """
    from .gitctx import _run

    names: set[str] = set()
    for match in _UNRESOLVED.finditer(tail):
        name = next((g for g in match.groups() if g), "")
        if name:
            names.add(name.split(".")[0].strip("./"))
    if not names:
        return []

    untracked = _run(
        ["-c", "core.quotePath=false", "ls-files", "--others", "--exclude-standard"],
        ctx.worktree_root, check=False,
    ).splitlines()
    out = []
    for rel in untracked:
        stem = PurePosixPath(rel).stem
        if stem in names or PurePosixPath(rel).parts[:1] and PurePosixPath(rel).parts[0] in names:
            out.append(rel)
    return sorted(set(out))[:6]


def _judge_clean_failure(ctx: GitContext, command: list[str], tail: str) -> Verdict:
    """Why the committed tree failed: your missing file, their missing package, or a bug.

    All three arrive as a non-zero exit and the first two both look like
    ModuleNotFoundError, which is why the exemption used to swallow the finding: an
    uncommitted `src/helper.py` — the literal example the README gives for why this check
    exists — disabled the check that exists for it, silently, with a reassuring message.
    """
    if not _MISSING_DEPENDENCY.search(tail):
        return Verdict(
            False,
            "The suite passes in your working tree but FAILS on the committed tree. "
            "Something you rely on is uncommitted, ignored, or local.\n"
            f"$ {' '.join(command)}\n" + tail,
        )

    yours = _uncommitted_local_modules(ctx, tail)
    if yours:
        it_is = "it is" if len(yours) == 1 else "they are"
        return Verdict(
            False,
            "The suite passes in your working tree but the committed tree cannot even "
            f"import {', '.join(yours)} — {it_is} not committed. Anyone who clones this "
            "gets a broken build.\n"
            f"  git add {' '.join(yours)}\n"
            f"$ {' '.join(command)}\n" + tail,
        )

    # A genuine missing dependency proves nothing either way, so it is recorded as
    # unverified rather than counted as a pass. A plain True here let "we could not
    # check" read as "we checked and it was fine".
    return Verdict(
        True,
        "clean re-run skipped: the committed tree has no installed dependencies, "
        "so this says nothing about the code",
        unverified=True,
    )


def clean_rerun(ctx: GitContext, command: list[str], where: str = "",
                deadline: float | None = None) -> Verdict:
    """Tier 2: run the suite against the COMMITTED tree, in a throwaway worktree.

    This is what catches the whole class of green-in-my-directory results: an
    uncommitted file, a stale build artifact, a local environment variable. The
    worktree is detached and removed afterwards, so the founder's checkout is never
    touched and no branch is created.

    `where` is the suite's own directory inside that checkout, for a repository whose
    suites are per subproject: re-running a scoped suite from the repository root would
    re-run the wide one instead, which is the thing the plan exists to avoid (#206).

    `deadline` is the Stop's own, shared with the runs before this one; left out, it starts
    now. The re-run had a fixed 300 seconds on top of whatever those had used, so a suite
    between five minutes and the hook's budget passed the gate's own run and was then refused
    on every Stop — ten minutes each, with a message that named nothing to run — and a long
    enough pair carried the gate past the hook's budget, where the harness kills it and says
    nothing. It gets what is left now, and running out is inconclusive, as a checkout with no
    dependencies installed is: the committed tree simply was not re-checked.
    """
    if not command:
        return Verdict(False, "No test command configured or detected for a clean re-run.")
    if _inside_our_own_run(ctx):
        return Verdict(True, "already inside a verification run")
    if not ctx.head or ctx.head == "HEAD":
        # `git rev-parse HEAD` echoes the literal string on an unborn branch, so the
        # guard below never fired and the re-run tried to check out a commit that does
        # not exist — breaking Stop on every zero-commit repository past prototype.
        return Verdict(True, "unborn branch: nothing committed to re-run")

    until = time.time() + witness.timeout_for() if deadline is None else deadline
    tmp = Path(tempfile.mkdtemp(prefix="claude-bestpractice-verify-"))
    target = tmp / "tree"
    try:
        failed = _check_out_committed(ctx, target, until)
        if failed:
            return Verdict(False, f"could not create verification worktree: {failed}")
        missing = _provide_submodules(ctx, target, until)
        return _rerun_committed(ctx, command, target / where, until, missing)
    except witness.RanOutOfTime as killed:
        return _committed_tree_unchecked(command, killed.seconds)
    except FileNotFoundError:
        return _runner_not_in_the_checkout(command, f"`{command[0]}` not found on PATH")
    except OSError as exc:
        # A missing or unexecutable runner used to escape as an exception, straight past
        # the gate's escalation counter and into the fail-closed handler. That wedged the
        # session permanently: every Stop returned exit 2, the counter never advanced, and
        # the four-strikes release could never fire. A setup problem must be reportable.
        return Verdict(False, f"could not run the clean re-run ({exc}). Check the test command.")
    finally:
        _remove_verification_tree(ctx, tmp, target)


def _check_out_committed(ctx: GitContext, target: Path, until: float) -> str:
    """Put the committed tree at `target`. What went wrong, or "" when it is there."""
    try:
        add = subprocess.run(
            ["git", "worktree", "add", "--detach", "--quiet", str(target), ctx.head],
            cwd=str(ctx.worktree_root),
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(1.0, min(120.0, until - time.time())),
        )
    except subprocess.TimeoutExpired as killed:
        raise witness.RanOutOfTime(killed.timeout) from None
    return "" if add.returncode == 0 else add.stderr.strip()


def _rerun_committed(ctx: GitContext, command: list[str], where: Path, until: float,
                     missing: list[str]) -> Verdict:
    """The suite, in the checkout of the committed tree, in the time the Stop has left.

    `missing` is the submodules that checkout could not be given. A failure beside them is no
    evidence about the committed tree — it is the tree without them — so it is inconclusive.
    """
    left = until - time.time()
    if left <= 0:
        raise witness.RanOutOfTime(0)
    env = dict(os.environ)
    env[VERIFYING_ENV] = _issue_nonce(ctx)
    try:
        proc = witness.run_bounded(command, where, env, left, witness.cpus_for(ctx),
                                   witness.places_for(ctx))
    finally:
        _retire_nonce(ctx, env[VERIFYING_ENV])
    if proc.returncode == 0:
        return Verdict(True, "clean-checkout re-run passed")
    tail = hookio.tail_of(proc.stdout + proc.stderr)
    absent = _missing_runner(proc.returncode, tail, command)
    if absent:
        return _runner_not_in_the_checkout(command, absent)
    if missing:
        return Verdict(
            True,
            f"clean re-run inconclusive: the committed tree's submodules {', '.join(missing)} "
            "could not be checked out beside it, so its failure says nothing about the code. "
            f"`git submodule update --init` and `{' '.join(command)}` in a fresh checkout of "
            "HEAD answer it.",
            unverified=True,
        )
    return _judge_clean_failure(ctx, command, tail)


def _runner_not_in_the_checkout(command: list[str], absent: str) -> Verdict:
    """The committed tree's re-run never started: its runner is not in that checkout. No verdict.

    Installed dependencies are ignored by git, so the checkout of the committed tree has no
    `node_modules` and no virtualenv, and `npm test` there ends `sh: 1: vitest: not found` with
    the shell's 127. Read as a failure, it refused a finish three times over a suite that never
    ran; nothing in the code can clear that.
    """
    return Verdict(
        True,
        f"clean re-run inconclusive: {absent} in the checkout of the committed tree, so it "
        f"never ran there and says nothing about the code (`{' '.join(command)}`)",
        unverified=True,
    )

def _provide_submodules(ctx: GitContext, target: Path, until: float) -> list[str]:
    """Give the committed tree its submodules. The ones it could not be given, by path.

    A detached `worktree add` checks out a submodule as an empty directory, so a suite that
    reads a committed submodule's file failed there and was reported as "passes in your
    working tree but FAILS on the committed tree" — on every finish past prototype, in every
    repository with a submodule its tests use.

    From the checkouts THIS tree already has, never from the network: each submodule's URL
    is pointed at its checkout here for this one command, so nothing is fetched, a commit
    not yet pushed is still found, and nothing is written to the repository's own config —
    the clone lands under the throwaway worktree's git directory and goes with it. A
    submodule this tree never checked out is one the suite that passed here ran without,
    and is named rather than fetched.
    """
    if not (target / ".gitmodules").is_file():
        return []
    wanted = _declared_submodules(target)
    here = {name: path for name, path in wanted.items()
            if (ctx.worktree_root / path / ".git").exists()}
    if here and not _check_out_from_here(ctx, target, here, until):
        return sorted(wanted.values())
    # A submodule's OWN submodules are not given. Recursing would fetch them from wherever
    # their URLs point, which is the network this deliberately stays off.
    nested = [f"{path}/{inner}" for path in here.values()
              for inner in _declared_submodules(target / path).values()]
    return sorted([path for name, path in wanted.items() if name not in here] + nested)


def _declared_submodules(root: Path) -> dict[str, str]:
    """Name to path, for every submodule the `.gitmodules` at `root` declares."""
    listed = subprocess.run(
        ["git", "config", "-z", "-f", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$"],
        cwd=str(root), capture_output=True, encoding="utf-8", errors="surrogateescape",
        timeout=30,
    ).stdout
    pairs = (entry.split("\n", 1) for entry in listed.split("\0") if "\n" in entry)
    return {key[len("submodule."):-len(".path")]: path for key, path in pairs}


def _check_out_from_here(ctx: GitContext, target: Path, here: dict[str, str], until: float) -> bool:
    """Check these submodules out in `target`, cloned from this tree's own checkouts of them."""
    urls = [part for name, path in here.items()
            for part in ("-c", f"submodule.{name}.url={ctx.worktree_root / path}")]
    try:
        given = subprocess.run(
            ["git", "-c", "protocol.file.allow=always", *urls, "submodule", "update", "--init",
             "--", *here.values()],
            cwd=str(target), capture_output=True, encoding="utf-8", errors="replace",
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            timeout=max(1.0, until - time.time()),
        )
    except subprocess.TimeoutExpired as killed:
        raise witness.RanOutOfTime(killed.timeout) from None
    return given.returncode == 0


def _committed_tree_unchecked(command: list[str], seconds: float) -> Verdict:
    """The Stop's time ran out before the committed tree could answer. Inconclusive.

    Said with the command that would answer it, which the refusal this replaces never did:
    "clean re-run exceeded 300s and was killed" was a block nothing in the session could
    act on, repeated on every Stop over a suite that had just passed (decision 0020).
    """
    ran = f"stopped at {int(seconds)}s" if seconds >= 1 else "not started"
    return Verdict(
        True,
        f"clean re-run {ran}: the Stop hook's time ran out, so the committed tree was not "
        f"re-checked here. `{' '.join(command)}` in a fresh checkout of HEAD answers it.",
        unverified=True,
    )


def _remove_verification_tree(ctx: GitContext, tmp: Path, target: Path) -> None:
    """Take the throwaway checkout back out, its registration with it.

    The directory goes before the prune, so a `worktree remove` that refuses still leaves
    nothing registered: prune forgets only a worktree whose directory is gone.
    """
    subprocess.run(
        ["git", "worktree", "remove", "--force", str(target)],
        cwd=str(ctx.worktree_root),
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    shutil.rmtree(tmp, ignore_errors=True)
    subprocess.run(
        ["git", "worktree", "prune"],
        cwd=str(ctx.worktree_root),
        capture_output=True,
        timeout=60,
    )


def detect_loop(signatures: list[str], n: int = 3, repeats: int = 3) -> str | None:
    """Find an n-gram of tool signatures repeating `repeats` times consecutively.

    A 3-gram detector caught 100% of degenerate-abstention runs with zero false
    positives in the study this comes from, and it needs no model and no tests.
    """
    if len(signatures) < n * repeats:
        return None
    tail = signatures[-(n * repeats) :]
    first = tail[:n]
    for i in range(1, repeats):
        if tail[i * n : (i + 1) * n] != first:
            return None
    return " -> ".join(first)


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

    "The suite FAILS on the code as it stands" is a claim about the CODE, and it was
    printed verbatim when the suite never ran at all — a bare `pytest` in a Makefile that
    only resolves inside an activated virtualenv, so interactive shells had it and the
    gate's did not. Zero tests executed, zero failures, and a founder sent looking for a
    defect that was not there. Reported as issue #40.

    The two situations need opposite responses: one is "fix your environment", the other is
    "fix your code". Blocking the turn is right either way; only the diagnosis was wrong.

    `command` is what ran, because one way of not running is only legible against it: an
    interpreter asked for a module it does not have (`_absent_module`).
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

    The same issue #40 one layer in, and the commonest shape of it: `python3 -m pytest -q`
    is the command this plugin itself detects for a Python project, and pytest installed in
    the project's virtualenv is not installed for the `python3` the gate finds on PATH. The
    interpreter exits 1, not the shell's 127, and prints `No module named pytest` — which
    was filed as a red suite, put on every board as "fix it before new work" and broadcast
    to every sibling session, over code nothing had run.

    Only the module after `-m` counts. A test importing something the tree does not have
    says the same words about ITS module, and that is a failure of the code.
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


SETTLED_DRIFT = "settled-drift.json"


def settle_drift(ctx, session_id: str, paths: list[str]) -> None:
    """Remember drift the gate has already given up on, so it stops asking.

    The ceiling exists to end a turn the gate cannot resolve — but `stop_hook_active` is
    false on the first Stop of every NEW user message, so the ceiling was never consulted
    there and each message bought one guaranteed block on the same paths. A founder who
    asked an unrelated question was refused over an edit from three turns ago, forever,
    with the escape reachable only by them (#106).

    Giving up and then asking again is the gate contradicting its own decision. What it
    let go of once is recorded here, and it does not come back — the founder still sees it,
    as an unverified attempt and an open item on the board, which is where a decision the
    plugin could not make belongs.
    """
    from . import store

    path = store.tier_b(ctx, SETTLED_DRIFT)
    with store.guarded_json(path, default={}) as box:
        table = box[0] if isinstance(box[0], dict) else {}
        known = set(table.get(session_id) or []) | set(paths)
        table[session_id] = sorted(known)[:256]
        box[0] = table


def settled_drift(ctx, session_id: str) -> list[str]:
    from . import store

    table = store.read_json(store.tier_b(ctx, SETTLED_DRIFT), default={})
    if not isinstance(table, dict):
        return []
    return [p for p in (table.get(session_id) or []) if isinstance(p, str)]


def committed(ctx: GitContext, changed: list[str]) -> set[str]:
    """Files whose changes are already in a commit on this branch.

    Drift is about unreviewed spill, and a committed file is on its way through the flow
    this plugin enforces: it is in the branch, it will be in the pull request, and the
    review gate reads that diff. Counting it again at every Stop of an eleven-hour session
    produced a demand for 140 files to be reverted, four times in one turn, that nobody
    present could satisfy — the founder was asleep and the gate cannot be answered in prose.

    The cost is stated rather than hidden: drift now catches spill that is still
    uncommitted. Committing something to escape it is not a bypass — it is the work
    entering the flow where the next gate reads it.
    """
    entries = _status_entries(ctx)
    if entries is None:
        # Unreadable status is not permission to forgive everything.
        return set()
    dirty = {path for _, path in entries}
    return {path for path in changed if path not in dirty}


def _status_entries(ctx: GitContext) -> list[tuple[str, str]] | None:
    """Every entry `git status` reports, as (XY, path). None when it cannot be read.

    Read the one way that names every file exactly as it is on disk. All untracked FILES,
    because `normal` reports a new directory as the directory: `payments/stripe.py`, in a
    directory the tree never had, came back as `payments/`, which is no changed file at
    all — so the new module read as committed and drift never saw it. `-z` with
    `core.quotePath=false`, because a name git would quote came back quoted and escaped:
    `src/café.py` was `"src/caf\\303\\251.py"`, which matches nothing either. And forced
    rather than left to the repository: `status.showUntrackedFiles=no` makes a bare
    `--porcelain` answer "clean" over a tree full of untracked files.

    A rename or copy is both of its paths. The destination is what a commit would carry,
    and the source leaving the tree is a change as well.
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
    paths = [rel for rel in changed if rel and "\n" not in rel]
    known = _objects(ctx, [f"{ref}:{rel}" for rel in paths for ref in ("HEAD", remote) if ref])
    # The WORKING TREE's content, not HEAD's. Drift is about what the tree holds now, and a
    # session that brought a file to the trunk's content — `git checkout origin/main --
    # <path>`, the one move that greened a suite red only because the tree lagged — had that
    # write judged against a blob it had not touched. So the content already on the trunk
    # was called drift, reverting it turned the suite red again, and the two gates asked for
    # opposite things until a person intervened (#217). HEAD answers for a file that is gone
    # from the tree.
    here = _working_blobs(ctx, [rel for rel in paths if (ctx.worktree_root / rel).is_file()])
    settled = []
    for rel in paths:
        mine = here.get(rel) or known.get(f"HEAD:{rel}")
        if mine and remote and known.get(f"{remote}:{rel}") == mine:
            settled.append(rel)
    return settled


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


def scope_drift(changed: list[str], task_paths: list[str], exempt: list[str],
                declared: tuple[str, ...] | list[str] = ()) -> list[str]:
    """Files touched that the task never mentioned.

    With the fix already applied and abstention correct, four frontier models still
    edited already-correct code on 60-90% of runs. Across parallel sessions that is
    the mechanism by which one session quietly rewrites another's work.

    A task naming a directory covers everything under it; a task naming no path at all
    disables the check rather than blocking everything, because an empty task statement
    is our failure to capture, not the agent's failure to comply.

    `declared` is what this session's cards on the board name. It widens what the task
    covers and never turns the check on by itself: a file the board already says this
    session is working on is not quiet, which is all drift is about (#236).
    """
    if not task_paths:
        return []
    covered = [*task_paths, *declared]
    return [rel for rel in changed
            if not any(plan.covers(p, rel) for p in [*exempt, *covered])]


# ------------------------------------------------------------------ the red ledger

RED_SUITE_FILE = "failing-suite.json"


def record_red(ctx: GitContext, command: list[str], tail: str, suite=None, tree: str = "",
               executed: int | None = None) -> None:
    """Remember that the suite is red, in COMMITTED state, until it is green again.

    `executed` is how many tests the run executed, when the gate counted them from a report
    of its own; the tail is read for it otherwise. A run the gate witnessed has that report,
    and its tail is what the tests printed — or, for a suite started in more than one place,
    several summaries at once.

    Blocking the turn is not remembering. The block is spent the moment the agent
    escalates past it or the founder starts a new session, and after that a red suite is
    something nobody is tracking — which is exactly how a broken test survives for weeks
    in a repository where nobody reads the diffs.

    Tier A rather than Tier B on purpose: this has to outlive the session and be visible
    from every worktree. It travels with the branch only ONCE COMMITTED — nothing here
    commits it, and `.claude/` is untracked in a fresh repository, so on a branch nobody
    has committed the state directory on, this is a local file and no more. Saying it
    "travels with the branch" flatly was a promise the code does not keep.

    `first_seen` is preserved across re-observations of the same suite so the board can say
    how long it has been broken, which is the number that makes it embarrassing enough to fix.

    `shared_with` is what stops this being broadcast as a repository-wide stop on the
    strength of a run nobody can reproduce. See `_shared_environment`.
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
    """What a pass has to reach to clear a red record of `command`: the tests it executed and
    the tests the tree declared, each the highest seen for this suite on this branch (`mine`).

    The HIGH-WATER MARK of tests seen executing, not just this run's. This is what makes the
    record hard to clear by shrinking the suite: the agent can rewrite `command`, rewrite a
    Makefile recipe behind an unchanged command, or delete the failing test outright — but it
    cannot make a narrower run look like it executed more tests than the wider one did. And
    what the TREE declared when it went red, counted by this gate rather than reported by the
    run: deleting the failing test to go green has to get past that number, and stdout cannot
    move it.

    Both in the languages the run is held to: a run of the gate's own, its runner's
    (`declared_in`); any other command, every language. A mark taken in other languages is not
    this run's to reach. Carried from a record counted over every language, the 1,365 tests a
    tree declared would have stood over the 27 Python ones pytest runs there, and no pass of
    pytest could have cleared the record again (#290).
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

    A suite run in a tree that shares its database with another tree of the same clone
    fails for whatever the neighbours are doing to that database. Measured, same commit
    every time: three failures, then one on a rerun, then 3293 passed in 23s once the tree
    had a database nobody else held (#182). The record still stands — the run did fail —
    but it stops being a "fix it before new work" banner on every other session's board.

    ONCE CONFIRMED, ALWAYS CONFIRMED — on this branch. A record already written from an
    isolated run carries `shared_with: ""`, and a later noisy run must not downgrade it:
    the failure is known real, and the next run happening somewhere shared says nothing
    about that. A record from a version that predates the field has no key at all, reads
    as confirmed, and so keeps behaving exactly as it did — the conservative direction,
    because the alternative is silencing a red suite nobody has shown to be environmental.

    On THIS branch, because a confirmation is about the code that was run. There is one
    record per repository and `record_red` overwrites its `branch`, so without the test a
    failure confirmed on one branch would harden the first shared run on the next one into
    a repository-wide stop — the symptom of #182, re-entered through the side door.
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

    TIER B, and both halves of that matter. The common dir is shared by every worktree of
    one clone, so a run observed in the branch's own worktree is visible to a merge decided
    from anywhere in the same clone — it used to sit in the worktree's own Tier A, which is
    why a suite that had demonstrably run came back as "no test run has ever been observed"
    (#69). And it dies with the clone, which is what keeps it evidence: a green record
    committed and pulled onto another machine would satisfy the gate there without anything
    having run, which is an assertion wearing evidence's clothes (decision 0002).

    Per branch, because the message is a claim about a branch. One file for the clone meant
    a green run on `feat/a` answered for `feat/b` — the same defect `_unverified_here` was
    fixed for, still open here in the permissive direction.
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
        for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
            if path.stem not in kept:
                path.unlink(missing_ok=True)
                gone += 1
    return gone


def tree_hash(ctx: GitContext) -> str:
    """The content of the tracked tree, as one hash, or "" when it cannot be read.

    `HEAD^{tree}` covers what is committed; a tree carrying uncommitted work deliberately
    hashes to nothing, so nothing can ever be claimed for content that is not in the tree
    at all. Both readers need that: the same hash means the same answer, and anything else
    means run it again.

    What counts as uncommitted WORK is the question `material_changes` answers everywhere
    else in this gate, and it was answered differently here — any difference at all. In
    practice that is every live session: the gates write their own state under `.claude/`,
    and a run leaves `__pycache__` and the very artifact the gate asked for. So this
    returned "" in almost every real repository, which silently switched off both things
    that read it — the push-time skip, and the re-assertion of a failure already observed
    on this exact tree (#206).

    Those allowances are for what a run LEAVES, which is untracked. A tracked file changed
    in place is the tree's own content whatever it is called: a fix to a tracked
    `data/report.xml` — an artifact name, and a file the code reads — was stamped green
    against a HEAD that still held the break, so the push skipped a suite that failed on
    exactly what it pushed; and the same file edited the other way had a failure the tree
    no longer had re-asserted over it. Only `.claude/`, this plugin's own state, is left out
    for tracked files too.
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

    present = [rel for rel in changed if (ctx.worktree_root / rel).is_file()]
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
    from . import config

    if status == "??":
        return bool(material_changes([path], [".claude/"], config.DEFAULT_ARTIFACT_GLOBS))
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


def green_covers_tree(ctx: GitContext, branch: str = "") -> bool:
    """Was the suite observed green on exactly the tree that is here now?

    False whenever anything is uncertain — no record, no stamp, a dirty tree, a different
    tree. The only thing this can do is skip work already done; it can never accept work
    that was not.
    """
    here = tree_hash(ctx)
    if not here:
        return False
    record = last_green(ctx, branch) or {}
    if record.get("path"):
        # A scoped suite. It covered its own files and says nothing about the rest, so the
        # push runs the wide suite anyway — the direction this whole function is allowed to
        # be wrong in is "one more run than strictly needed".
        return False
    return str(record.get("tree") or "") == here and _counted_by_this_gate(record)


def record_green(ctx: GitContext, command: list[str], suite=None,
                 ran_on: str | None = None) -> bool:
    """Remember that a run was OBSERVED to pass, positively. Returns whether it also
    cleared a recorded failure.

    `ran_on` is the tree's hash as the run began, from a caller that took one. The stamp was
    the hash read once the run was over: a commit that landed in the tree while the suite
    ran was stamped green, and the pre-push hook then skipped its run over code nobody had
    run. A tree that moved during the run is stamped as no tree, which only ever runs again.

    Needed because "no red record" and "verified green" are different states and were
    being reported as the same one. A repository where nothing has ever run has no red
    record either.

    Clearing the red record was missing here, and only here. `clear_red` was reached from
    the two paths where this plugin RUNS the suite and reads its output, never from the
    pre-push hook that reports a run the project made itself — so a branch that went red
    for two minutes stayed red to the merge gate forever, whatever passed afterwards. The
    founder saw a green suite, a gate saying "the test suite is red", and no command that
    changed either (#152).

    Same rules as everywhere else: `clear_red` still requires the SAME suite and the same
    command, so a narrower suite passing cannot erase a wider one's failure. Without the
    run's output there is no executed count to check, and the declared-count guard inside
    `clear_red` stands in for it — which is why this passes `None` rather than a number it
    does not have.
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

    Separate from the green record because they answer different questions, and the
    difference was being reported as one. `last_green` is absent both when nothing ever
    ran and when something ran and failed, so three surfaces said "no test run has ever
    been observed on this branch" about a branch whose full suite had just run for
    fourteen minutes inside this plugin's own pre-push hook — 3436 passed, 1 failed. The
    hook saw the exit code and threw the observation away, and the Stop gate then re-ran
    the same suite to rediscover it (#198).

    NOT the red ledger, and this is the whole reason it is its own record. That ledger
    blocks a merge until THE SAME COMMAND passes, and the hook's command is routinely not
    the gate's: the hook runs the project's `make test`, while the gate drives `pytest`
    directly when it can, so a failure banked there could be cleared by neither — and the
    founder's own workflow, a `--no-verify` push, removes the one later hook run that
    could have. A blocker nothing can clear is worse than the wrong sentence it replaced.
    So this records the fact and nothing more; what blocks is still what the gate ran.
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


def cut_short(ctx: GitContext, branch: str = "", merged_tree: str = "") -> dict | None:
    """The branch's last run, where it was stopped for the founder's message and still stands
    for the work it was judging. None otherwise.

    It does not stand once a run passes or fails after it, nor where a green of the repository's
    suite covers the very tree it stopped on: the pre-push hook records one for what it pushes,
    and the Stop after it runs the suite on that tree again, since no pass is remembered
    (decision 0013). Stopped there, the run was judging what had passed already, and the push it
    named as the way out skips a tree that is covered.

    Nor for a merge of `merged_tree`, the commit the merge takes, where the suite passed on that
    tree: whatever the stopped run was judging beside it is not in the merge. The founder's
    `+merge` stopped the run over a new file next to a commit the pre-push hook had passed, and
    the merge of that commit was refused until a run nobody was let finish passed (#309).
    """
    seen = last_run(ctx, branch)
    if not seen or not seen.get("cut_short"):
        return None
    if _passed_on(seen, last_green(ctx, branch)) or _failed_after(ctx, seen, branch):
        return None
    if merged_tree and suite_passed_on(ctx, merged_tree, branch):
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


def unproven(ctx: GitContext, branch: str = "", merged_tree: str = "") -> str:
    """Why this branch has no passing run, in terms of what was actually seen. "" when green.

    One sentence for the three surfaces that used to compose their own, because they were
    composing the same false one: absence of a green was reported as absence of a run.
    `merged_tree` is the commit a merge takes, asked about by the merge (`cut_short`).
    """
    stopped = cut_short(ctx, branch, merged_tree)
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
        return (f"{NEVER_RUN}{where}: the Stop gate runs the suite at the session's next "
                "finish, and so does `git push` where the pre-push hook is installed "
                "(`claude-bp-ci local` installs it). A run in the session's own shell, or in a "
                "Code Mode script, is not one this plugin watched")
    ran = " ".join(seen.get("command") or ["?"])
    return (f"the last run observed{where} FAILED ({_lasted(seen.get('at'))}) — `{ran}`; "
            "nothing has passed since")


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

    Two comparisons, and they fail differently on purpose.

    `executed` is parsed from the run's own stdout, so the gated party writes both sides
    of it — `@echo '2 passed'` satisfies it for free. It is still worth having, because it
    catches the honest-looking narrowings: a recipe scoped to one file, a filter argument,
    a directory skipped. Only against a mark this same gate took, though: an older one
    counted differently — v1.69.0 counted 4594 over a suite that runs 4384 as configured —
    and no run of this gate could reach its number (#234).

    The declared count is read off the test FILES by this gate. Moving it means writing
    real test declarations, which is a cost this plugin is content to impose on anyone who
    wants a red suite to go quiet. It is what stops "delete the failing test" — the single
    move a blocking Stop gate most incentivises — from being the cheapest way out.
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
    if path and not (ctx.worktree_root / path).is_dir():
        return f"{path} is no longer in this tree"
    shifted = freeze.moved(ctx)
    if shifted:
        return f"the frozen tests {', '.join(shifted[:8])} differ from what was frozen"
    shed = _shed_tests(ctx, entry)
    if shed is None:
        return ""
    held = _declared_in(entry)
    files = f" in {', '.join(sorted(held))} files" if held else ""
    return (f"{path or 'the tree'} declares {shed[0]} test(s){files} where it declared {shed[1]} "
            "when it went red, and a suite that has shed tests does not go green")


def _on_this_branch(ctx: GitContext, entry: dict) -> bool:
    """Whether `entry` is about the branch this tree has checked out, so a run here is of its
    code. A record of another branch stays in a tree that moved on: run on this branch's code,
    its pass would have cleared a failure nobody ran again."""
    return str(entry.get("branch") or ctx.branch) == ctx.branch


def clear_red(
    ctx: GitContext, command: list[str] | None = None, executed: int | None = None,
    suite=None,
) -> bool:
    """A green run clears the red record only when it is the SAME run that went red.

    Returns True when a previously recorded failure was cleared.

    A different command passing says nothing about the one that failed, and the gap is
    not hypothetical — it needs no evasion to open. An agent adds a `Makefile` with a
    `test:` target scoped to the test it just wrote; `detect_test_command` prefers
    Makefiles, so the gate switches to `make test`; that narrower command passes;
    `failing-suite.json` is deleted, `last-green.json` is written, every sibling board
    drops its RED SUITE line and `claude-bp ship` reports "Tests: green (observed by the
    gate)" — while the command that actually failed still fails.

    That is worse than missing the regression. The plugin manufactures positive evidence
    for it and destroys the record that contradicted it, for a founder who reads no code.

    The same run is the same SUITE before it is the same command: `suite` is the one that
    passed, None for the repository as a whole. The command alone could not tell them
    apart, because every run the gate witnesses records itself as the bare runner — one
    green `pytest` in `backend/` erased the record of `web/`, which was still failing.
    """
    entry = red(ctx)
    if not entry or not _answers_for(ctx, entry, command, suite):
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
    run where they declared it, and it answers only for the gate's OWN run (`pytest`, `go`): a
    record of any other command is that command's to clear. It is their word on what the suite
    is, in a file no session can write, so its passing is that suite passing. Without it, a
    `pytest` the gate ran while the pre-push hook's `make ci` ran beside it went red, `make test`
    — their `test_command` — then passed 7488, and the merge was refused over the record of the
    first (#268).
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

    Byte for byte, with one exception. A run the gate WITNESSED — the runner itself, its
    configuration neutralised, its count floored against the tree — answers for a recorded
    command that started that same runner over the same suite. Without it, a suite recorded
    red as `python3 -m pytest -q`, back when the gate's interpreter could not import pytest,
    stayed red on every board and in every merge gate after the gate had watched the same
    suite pass: from then on the gate drove pytest itself, recorded the run as `pytest`, and
    the declared command never ran again to match.

    A recipe is not the runner it wraps: `make check` does not answer for `pytest` unless the
    founder named it as the suite (`_answers_for`), and a narrower command line never does —
    `pytest tests/test_new.py` is not `pytest`.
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

    "the test suite is red" over a suite that passes is unanswerable from outside: a real
    failure and a record left behind by a two-minute one ten days ago read identically,
    and the only ways forward are to guess at the invocation or to ignore the gate — the
    two things a merge gate must not push somebody toward (#152).

    One builder for both callers, because the merge gate asks about a pull request's head
    and the ship report asks about this branch, and a message that differed between them
    would be two answers to the same question.

    It ends on the run that clears it, by name. "That same command passing clears it" was
    true only of runs this plugin watches, and said nothing of which those are: refused over
    the gate's own `pytest` in `backend/`, the session ran `pytest` there, `pytest -n auto` and
    `make test`, 10969 passed every time, and the record and the refusal stood over all of
    them (#287).
    """
    entry = red(ctx)
    if not entry or (branch and entry.get("branch") != branch):
        return ""
    ran = " ".join(entry.get("command") or ["?"])
    gates = ", the Stop gate's own run" if _witnessed(list(entry.get("command") or [])) else ""
    # Named, never dropped. A red run in a shared tree is still a failure somebody has to
    # resolve, and a merge gate that waved it through on "it might have been the
    # neighbours" would be accepting an assertion in place of a run (decision 0002). What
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
    its verdict, whether it cleared the record). The verdict is None where nothing was run, and
    the name is then why.

    `claude-bp verify`. A red record is cleared only by a run this plugin watches, and the only
    ones were a Stop's and a push's: refused at a merge over the gate's own `pytest` in
    `backend/`, with nothing in the tree to change and the session told to stop, nothing anybody
    could ask for cleared it (#287). Recorded the way the Stop gate records its runs, under the
    same count guards — and never answered from the failure remembered for this tree (decision
    0013): asking for a run is the point, as a report of the suite passing buys one (0034).

    Only for a record, and only one about this tree's branch. With none there is nothing to
    clear, and a run here would answer for a plan nobody made; a record of another branch is
    that branch's code to clear, not this one's, and it stands in no way of this one's (#290).
    """
    from . import config

    if _inside_our_own_run(ctx):
        return "this is inside a run the gate started, and such a run starts no other", None, False
    entry = red(ctx)
    if not entry:
        return ("nothing is on record as red in this tree, so there is nothing for it to clear",
                None, False)
    if not _on_this_branch(ctx, entry):
        theirs = entry.get("branch")
        return (f"the red record here is about `{theirs}`, and this tree is on `{ctx.branch}`: "
                f"it does not stand in `{ctx.branch}`'s way, and a run here would judge other "
                f"code. With `{theirs}` checked out here, this clears it", None, False)
    blocked = _why_nothing_clears_it(ctx, entry)
    if blocked:
        return f"no run clears the red record while {blocked}", None, False
    suite, named, as_command = _clearing_run(ctx, entry)
    globs = list(config.load(ctx).artifact_globs)
    tree = tree_hash(ctx)
    try:
        verdict = (_verify_by_declared_command(ctx, globs, suite, tree) if as_command
                   else _run_one(ctx, globs, [], suite, tree))
    except witness.RanOutOfTime as killed:
        verdict = _too_long_to_witness(ctx, globs, [], killed.seconds, suite)
    if verdict is None:
        return f"{named} could not be started here", None, False
    return named, verdict, red(ctx) is None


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
