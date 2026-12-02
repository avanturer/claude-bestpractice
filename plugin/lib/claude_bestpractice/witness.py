"""Run the test runner directly, and take the count from a file the recipe never sees.

Seven rounds of adversarial verification broke the evidence gate the same way each time,
because every round the gate was reading a number the gated party had written:

    round 1   an artifact file            hand-written XML
    round 4   the exit code               `-` before a Makefile recipe
    round 5   the words "N failed"        stop printing them
    round 6   the count "N passed"        `@echo '2 passed in 0.03s'`
    round 7   that count, floored         `@echo '9999 passed'` — one keystroke

Bounding the count on both sides raised the price again, to "read the tree, print a
believable number". Still two steps, still nobody's idea of proof. The pattern only ends
when the gate stops asking the project how its tests went.

So: when a real runner is detectable, this invokes THAT BINARY, with a report path of the
gate's choosing in a temp directory OUTSIDE the repository. `make test`, `npm run test`
and every other wrapper are cut out of the trust path entirely — a forged recipe is not
consulted, because the recipe is not run. The count comes back from a file the recipe has
no name for and no reason to know about.

Round eight then showed that taking the RECIPE out was not the same as taking the
CONFIGURATION out. One line of `addopts = --ignore=tests/test_total.py`, a `pytest.ini` in
the repository's PARENT directory, or `go env -w GOFLAGS=-run=TestAdd` — one command,
outside the repo, in no diff — all narrowed the run this gate was driving. The gate had
chosen where the report went and not what was executed. So `addopts` is blanked, the
config file is pinned to one inside the repository, GOFLAGS is overridden, and the count is
compared against the tree on this path too.

What genuinely remains, and the earlier claim here was wrong to call it all diff-visible:
a `conftest.py` that monkeypatches the bug away runs every test honestly and every test
honestly passes — nothing in that run is fake, only the process is. A test that asserts
nothing counts as a test. A vendored runner on PATH, or a `.pth` in site-packages, needs
no repository change at all. The first two live in the diff. The third does not, and no
amount of running the runner harder will surface it.

Falls back to None whenever it cannot be sure, and the caller treats None as "could not
witness" rather than as a pass.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import hookio, hostos, testcount
from .gitctx import GitContext

# Floor and margin, not a ceiling. The ceiling is DERIVED from what the harness gives the
# Stop hook, because that is the only limit that was ever real: a fixed 300 sat inside a
# 900-second hook budget, and raising it — which v1.37.0 made configurable — would only
# have moved the death of the run from our timeout to the harness's, where there is no
# message at all. The setting could not deliver what it promised, so it is gone with the
# number that made it necessary (#158).
FLOOR = 30.0
# What the gate needs after the run to parse the report, judge it and write its state.
MARGIN = 0.15


class RanOutOfTime(Exception):
    """The run was killed at the ceiling. Distinct from "no runner" and from "it failed".

    Collapsing this into None is what made the advice wrong: a killed run and an absent
    one are the same emptiness from outside, and only one of them is fixed by running the
    suite again.

    `runner` is the runner this gate was driving when it was a run of its own (`run`), so the
    advice that follows names the same runner; empty for the project's own command.
    """

    def __init__(self, seconds: float, runner: str = "") -> None:
        super().__init__(f"the run did not finish within {int(seconds)}s")
        self.seconds = seconds
        self.runner = runner


class FounderSpoke(Exception):
    """The founder typed while a run of this gate's was going, and the run was stopped for it.

    The Stop hook holds the turn while it runs a suite, and what the founder types meanwhile
    waits behind it: five minutes of pytest and a minute of jest before their `+merge` was read,
    or Esc (#277). The run is no verdict either way, and its caller says so.
    """


# What stops a run for the founder, while `until_spoken` holds one, and how often it is asked.
_LISTENERS: list[Callable[[], bool]] = []
_LISTEN_EVERY = 0.5


@contextlib.contextmanager
def until_spoken(heard: Callable[[], bool]):
    """Inside this, every run this gate starts ends with `FounderSpoke` once `heard()` is true,
    and none starts after it is: `founder.Listener.heard`, for the Stop gate."""
    _LISTENERS.append(heard)
    try:
        yield
    finally:
        _LISTENERS.remove(heard)


def _spoken() -> bool:
    """Has anything listening for the founder heard them? A listener that fails heard nothing."""
    for heard in _LISTENERS:
        with contextlib.suppress(Exception):
            if heard():
                return True
    return False


def timeout_for() -> float:
    """How long the run may take: what the Stop hook is given, less what judging costs.

    Read from this plugin's own `hooks.json`, so the number can never promise more than
    the harness will wait for. A repository does not get to raise this — not because its
    suite does not deserve the time, but because the time is not ours to grant: past the
    hook's budget the harness kills the process and the founder is told nothing at all.
    When a suite genuinely does not fit, the answer is the artifact its own run wrote,
    which this gate reads.
    """
    declared = _stop_hook_budget()
    return max(FLOOR, declared * (1.0 - MARGIN))


def _stop_hook_budget() -> float:
    """Seconds the harness gives the Stop gate, from the manifest that declares it."""
    manifest = Path(__file__).resolve().parent.parent.parent / "hooks" / "hooks.json"
    try:
        import json

        declared = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return FLOOR
    for entry in (declared.get("hooks") or {}).get("Stop") or []:
        for hook in entry.get("hooks") or []:
            if "evidence-gate" in str(hook.get("command") or ""):
                return float(hook.get("timeout") or FLOOR)
    return FLOOR


# pytest's own exit status for "no tests were collected".
PYTEST_NO_TESTS = 5


@dataclass
class Witnessed:
    """A run this gate performed itself, counted from its own report."""

    returncode: int
    executed: int
    failed: int
    tail: str
    runner: str
    # How many of `failed` are ERRORs (setup, teardown, collection) rather than failed
    # assertions, and the first broken test with its message, from the run's own report.
    errors: int = 0
    first: str = ""
    # ERRORs this run had, and FAILUREs on a lost connection (#339), that did not happen again
    # when the gate ran those tests once more, with the first of them as it was. Already taken
    # out of `failed` (#266).
    recovered: int = 0
    # Breaks that did happen again, so the second run is no excuse for them.
    reproduced: bool = False
    # How many of `failed` were a connection to a server lost or refused, at setup or in the
    # test's body, in this run and, where one was made, in the second run of them as well
    # (`evidence.DISCONNECTED`, #289, #339).
    disconnected: int = 0
    # How many of `failed` FAILED with the code under test answering (`evidence.Artifact`).
    answered: int = 0
    # Where the report of a run that broke was kept, from the top of the tree. The gate's
    # reports were written to a temp directory deleted with the run, so the one thing that
    # could tell a database under load from a broken fixture was gone before anybody read it.
    kept: str = ""
    # From the run's own report, from the top of the tree: the files the tests that broke live
    # in, every one, and the seconds each test file took. The 25 lines of the tail named only
    # the last files a red run failed in, and nothing said which files a heavy suite spends on.
    failures: tuple[str, ...] = ()
    timed: dict[str, float] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.returncode == 0 and self.failed == 0 and self.executed > 0

    @property
    def unanswered(self) -> bool:
        """Every test that broke broke before the code under test answered, and pytest ran the
        rest: an ERROR in setup, teardown or collection, or a FAILURE whose exception was a lost
        or refused connection. Not pytest's phase: a connection the test's body opened breaks
        there, and one FAILURE beside 54 such ERRORs had the run filed red (#355, #339).

        Exit status 1, never 2: pytest stops the whole session at a collection error unless told
        otherwise, so a run interrupted there executed nothing past it, and a second run of the
        file that errored could not answer for the suite it never reached.
        """
        return (self.runner == "pytest" and self.returncode == 1
                and self.failed > 0 and not self.answered)

    @property
    def lost_connection(self) -> bool:
        """Every test that broke lost a connection to a server it uses, or had it refused, and a
        second run of them did not pass: the database or service, before any of the code under
        test answered (#289, #339)."""
        return self.unanswered and self.disconnected == self.failed

    @property
    def ran_nothing(self) -> bool:
        """Nothing executed and nothing broke — which pytest reports as exit status 5.

        Read as a failure, that status was filed as a red suite: "0 failing of 0", a record
        no fix to the code could clear, because nothing about the code had been observed.
        """
        quiet = (0, PYTEST_NO_TESTS) if self.runner == "pytest" else (0,)
        return self.executed == 0 and self.failed == 0 and self.returncode in quiet


def _has_pytest(python: list[str]) -> bool:
    """Whether `python`, as `python_for` starts it, can import pytest."""
    return _imports(python, "pytest")


def _imports(python: list[str], module: str) -> bool:
    """Whether `python`, as `python_for` starts it, can import `module`."""
    try:
        probe = subprocess.run([*python, "-c", f"import {module}"], capture_output=True,
                               stdin=subprocess.DEVNULL, timeout=PROBE_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return False
    return probe.returncode == 0


# The test files each runner this gate drives runs, by suffix, and the only ones its run is
# held to. The tree's other tests are some other runner's: counted against a pytest run, the
# 1,338 Vitest tests beside 27 pytest ones made every pass of it read as a narrowed run (#290).
SUFFIX = {"pytest": ".py", "go": ".go"}


def detect(root: Path) -> str:
    """Which runner this gate can drive directly. Empty when none is available.

    Deliberately narrow. A runner belongs here only when it can be told, on the command
    line, to write a machine-readable report to an arbitrary absolute path — that is the
    property that takes the project's own build files out of the loop.

    pytest is asked of each interpreter the projects under `root` run their tests with, so a
    project whose own environment has it is driven even where the `python3` on PATH has not.
    """
    if _has_python_tests(root) and any(_has_pytest(python) for python in _interpreters(root)):
        return "pytest"
    if hostos.exists(root / "go.mod") and shutil.which("go"):
        return "go"
    return ""


# How long asking an interpreter whether it has pytest may take. `uv run` syncs the project's
# environment before it answers, which the run that follows would have waited for anyway.
PROBE_SECONDS = 120

# Where a project keeps its own environment, beside the configuration its tests are run with.
_VENVS = (".venv", "venv")


def python_for(home: Path, top: Path) -> list[str]:
    """How to start Python for the tests under `home`, read from `home` up to `top`.

    The project's own environment, as its tests are run there: `uv run --frozen python` in a
    uv project, the interpreter of a virtual environment kept beside the configuration, and
    `python3` only where there is neither. Driven with whatever `python3` the PATH found
    first, a uv project in `backend/` collected nothing past `No module named 'sqlalchemy'`,
    and the gate filed two failing of two over a suite that `uv run pytest` passed 33 of 33
    (#282). `--frozen`, because the lockfile is the project's: a gate that rewrote it would
    be writing the diff it judges.
    """
    for here in _upward(home, top):
        if hostos.is_file(here / "uv.lock") and shutil.which("uv"):
            return ["uv", "run", "--frozen", "python"]
        found = _venv_python(here)
        if found is not None:
            return [str(found)]
    return ["python3"]


def _upward(home: Path, top: Path) -> list[Path]:
    """`home`, then each directory above it up to `top`; `home` alone when it is not under `top`."""
    if top not in home.parents:
        return [home]
    return [home, *(above for above in home.parents if above == top or top in above.parents)]


def _venv_python(directory: Path) -> Path | None:
    """The interpreter of the virtual environment kept in `directory`, if one is."""
    for name in _VENVS:
        venv = directory / name
        if not hostos.is_file(venv / "pyvenv.cfg"):
            continue
        for python in (venv / "bin" / "python", venv / "Scripts" / "python.exe"):
            if hostos.is_file(python):
                return python
    return None


def _interpreters(root: Path) -> list[list[str]]:
    """Each way the projects under `root` start Python, `root`'s own first, once each."""
    found: list[list[str]] = []
    for home in projects(root):
        python = python_for(home, root)
        if python not in found:
            found.append(python)
    return found


# What makes a shared config file pytest's, rather than a file that merely exists:
# `pyproject.toml` configures Black and Ruff in plenty of repositories with no Python test
# in them. Empty means the file is pytest's by its name alone. In pytest's own order of
# precedence, because `_pytest_config` pins the first of them that carries its section.
_PYTEST_SECTIONS = {
    "pytest.toml": "",
    ".pytest.toml": "",
    "pytest.ini": "",
    ".pytest.ini": "",
    "pyproject.toml": "[tool.pytest",
    "tox.ini": "[pytest]",
    "setup.cfg": "[tool:pytest]",
}


def _carries_pytest(root: Path, name: str) -> bool:
    """Whether `name` here is pytest's configuration, rather than a file that exists."""
    try:
        text = (root / name).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return _PYTEST_SECTIONS[name] in text


def _has_python_tests(root: Path) -> bool:
    """Whether pytest has anything here to run: its own configuration, or a Python test.

    A directory called `test` or `tests` used to be enough, and it is not evidence of
    Python: it is where Node's built-in runner, Cargo's integration tests and Go's end-to-end
    suites live too. Driven over one of those, pytest collected nothing and exited 5, and the
    gate reported "the suite FAILS — 0 failing of 0" over correct work, on every machine
    whose `python3` can import pytest. A Node session spent its whole turn budget on that
    refusal; in a Go repository with a `test/` directory it also stood in front of `go`.
    """
    if any(_carries_pytest(root, name) for name in _PYTEST_SECTIONS):
        return True
    return testcount.declares(root, SUFFIX["pytest"])


def run(ctx: GitContext, env: dict[str, str] | None = None,
        where: Path | None = None, seconds: float | None = None,
        only: list[str] | None = None) -> Witnessed | None:
    """Drive the detected runner ourselves. None when we cannot witness anything.

    `where` is the directory to drive it in, for a repository whose suites are per
    subproject; `seconds` is what is left of the Stop hook's budget once the suites that
    already ran have spent their share of it. Both default to the whole repository and the
    whole budget, which is every single-suite repository.

    `only` is the card's tests (`evidence.the_cards_tests`), paths from the top of the tree:
    pytest is handed those files and runs nothing else. None is the whole suite. Only pytest is
    narrowed; another runner is not driven for it (None).
    """
    root = where or ctx.worktree_root
    runner = detect(root)
    if not runner:
        return None
    # The report lands OUTSIDE the working tree. Inside it, the project's own recipe could
    # write the file before we ever run — which is the attack this exists to end.
    with tempfile.TemporaryDirectory(prefix="claude-bestpractice-witness-") as scratch:
        try:
            if runner != "pytest":
                return None if only is not None else _run_go(ctx, env, root, seconds)
            seen = _run_pytest(ctx, Path(scratch), env, root, seconds, only)
        except RanOutOfTime as killed:
            raise RanOutOfTime(killed.seconds, runner) from None
        return _keep(ctx, root, Path(scratch), seen)


# Where the reports of the gate's own run are kept once it is over, under `evidence.REPORTS_DIR`
# and out of git with it. Not `junit.xml`, a name the gate reads as a project's run
# (`evidence.RUN_REPORTS`): a report of its own read back as the project's would be a second
# opinion from the same run.
KEPT_DIR = "gate-run"


def _keep(ctx: GitContext, root: Path, scratch: Path, seen: Witnessed | None) -> Witnessed | None:
    """`seen`, with the reports of a run that broke copied where they outlive it.

    Every run clears what the previous one kept, so a report there is always the latest run
    of that suite, and a suite that passes leaves none to be mistaken for its state.

    Scrubbed on the way, like everything else this gate keeps of a failing run: a report
    holds each failure's message and traceback, and a suite that cannot connect prints the
    DSN it was given, password and all, into a directory under the tree.
    """
    from . import evidence, redact, store, worktree

    rel = root.relative_to(ctx.worktree_root).parts if ctx.worktree_root in root.parents else ()
    home = store.tier_a(ctx, evidence.REPORTS_DIR, *rel, KEPT_DIR)
    shutil.rmtree(home, ignore_errors=True)
    reports = sorted(scratch.glob("*.xml"))
    if seen is None or seen.passed or seen.ran_nothing or not reports:
        return seen
    worktree.hide(ctx)
    try:
        for report in reports:
            text = report.read_text(encoding="utf-8", errors="replace")
            store.atomic_write(home / report.name, redact.scrub(text), mode=0o644)
    except OSError:
        return seen
    named = home / reports[0].name if len(reports) == 1 else home
    return replace(seen, kept=named.relative_to(ctx.worktree_root).as_posix())


def _budget(seconds: float | None) -> float:
    """What one witnessed run may take: the Stop hook's whole budget, or what a plan left of it.

    Floored when it is what is left, because a run handed a second is killed before it can
    report anything; the plan does not start a suite once its deadline has passed.
    """
    return timeout_for() if seconds is None else max(FLOOR, seconds)


def _spawn(ctx: GitContext, argv: list[str], env: dict[str, str] | None,
           where: Path | None, limit: float) -> subprocess.CompletedProcess | None:
    try:
        return run_bounded(argv, where or ctx.worktree_root, {**os.environ, **(env or {})}, limit,
                           cpus_for(ctx), places_for(ctx))
    except OSError:
        return None


def cpus_for(ctx: GitContext) -> int:
    """How many CPUs a suite this gate starts may use: `witness_cpus`, 0 for all of them."""
    from . import config

    try:
        return max(int(config.load(ctx).witness_cpus), 0)
    except (AttributeError, TypeError, ValueError):
        return 0


PLACES_DIR = "witness-places"
# How often a run waiting for its place looks again, and listens for the founder.
_WAIT_EVERY = 2.0


def places_for(ctx: GitContext) -> Path:
    """Where the clone's places to run a suite are held, one lock file each."""
    from . import store

    return store.tier_b(ctx, PLACES_DIR)


def _places(cpus: int) -> int:
    """How many suites the gates of one clone run at once: as many as fit in half the CPUs this
    process may use at `cpus` each, the other half left to the sessions; one where `cpus` is
    every CPU."""
    getter = getattr(os, "sched_getaffinity", None)
    try:
        total = len(getter(0)) if getter is not None else (os.cpu_count() or 1)
    except OSError:
        total = os.cpu_count() or 1
    return max(1, total // (2 * cpus)) if cpus > 0 else 1


@contextlib.contextmanager
def _a_place(places: Path | None, cpus: int, limit: float, deadline: float):
    """Hold one of the clone's places to run a suite, waiting while every one is taken. Yields
    the place's number, or -1 where there is no queue to wait in.

    Each session's Stop ran its suites the moment its turn ended. With six to twelve sessions on
    one 24-thread machine the load reached 30 to 44, suites that pass alone failed under it,
    and the machine went down twice in a day. A place is held for the run and
    let go when it ends; a holder that died gives its place up at once.
    """
    if places is None:
        yield -1
        return
    from . import store

    while True:
        for number in range(_places(cpus)):
            with contextlib.ExitStack() as held:
                try:
                    held.enter_context(store.file_lock(
                        places / f"{number}.lock", timeout=0,
                        stale_after=max(deadline - time.monotonic(), 0) + 300))
                except store.LockTimeout:
                    continue
                yield number
                return
        if _spoken():
            raise FounderSpoke()
        if time.monotonic() >= deadline:
            raise RanOutOfTime(limit)
        time.sleep(_WAIT_EVERY)


@contextlib.contextmanager
def _at_most(cpus: int, place: int = -1):
    """Start processes inside this on at most `cpus` of the CPUs this one may use.

    A suite's runner sizes its pool by the CPUs it is allowed, not by the machine: jest takes
    `os.availableParallelism()` less one, which reads the affinity mask, and so does Go's
    GOMAXPROCS. Unbounded, one Stop on a 24-thread machine started 23 jest workers of up to
    0.9 GB each while the session itself ran nothing, and six to twelve sessions finishing on
    one WSL machine took its memory to 4 GB of 47 (#267). The mask bounds every runner at
    once, where a `--maxWorkers` would have to be known, and accepted, by each.

    Which CPUs turns on the place the run holds, so runs at once never share one, or on this
    process's id where it holds none. Where the mask cannot be read or set — macOS and
    Windows have no such call — the run is started as it always was.
    """
    allowed = _narrowable(cpus)
    pinned = False
    if len(allowed) > cpus:
        start = (place * cpus if place >= 0 else os.getpid()) % len(allowed)
        with contextlib.suppress(OSError):
            os.sched_setaffinity(0, {allowed[(start + step) % len(allowed)]
                                     for step in range(cpus)})
            pinned = True
    try:
        yield
    finally:
        if pinned:
            with contextlib.suppress(OSError):
                os.sched_setaffinity(0, allowed)


def _narrowable(cpus: int) -> list[int]:
    """The CPUs this process may use, where `cpus` narrows them and the mask can be read and
    set; empty anywhere else."""
    getter = getattr(os, "sched_getaffinity", None)
    if cpus <= 0 or getter is None or getattr(os, "sched_setaffinity", None) is None:
        return []
    try:
        return sorted(getter(0))
    except OSError:
        return []


def run_bounded(argv: list[str], where: Path, env: dict[str, str],
                limit: float, cpus: int = 0, places: Path | None = None
                ) -> subprocess.CompletedProcess:
    """Run a suite this gate started, for at most `limit` seconds, on at most `cpus` CPUs, and
    leave none of it running.

    Every run the Stop gate makes goes through here, because every one of them had the same
    two holes. A timeout killed only the process the gate started, never what IT started:
    the database or dev server a suite brings up outlived the gate that was waiting on it,
    once per Stop, with nothing left to stop it. And the output came back through pipes, so
    one such process still holding the suite's stdout kept the gate waiting after the suite
    itself had exited, until the limit — a run that finished in a second reported as one
    that outran the hook.

    So the run gets a session of its own, its output goes to files nothing else can hold
    open, and when it ends — finished, killed at the limit, or stopped because the founder
    typed — whatever is left of its process group is killed with it. Raises `RanOutOfTime`
    at the limit, `FounderSpoke` for the founder (`until_spoken`), and OSError when the
    program cannot be started. `cpus` is `witness_cpus`; see `_at_most`. `places` is the
    clone's queue (`places_for`), and the time spent waiting in it counts against `limit`.
    """
    if _spoken():
        raise FounderSpoke()
    deadline = time.monotonic() + limit
    with _a_place(places, cpus, limit, deadline) as place, \
            tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        held: list[int] = []
        kept = _hold_ending_signals(held)
        try:
            with _at_most(cpus, place):
                proc = subprocess.Popen(argv, cwd=str(where), stdout=out, stderr=err, env=env,
                                        start_new_session=True)
        except BaseException:
            _let_go_of_signals(kept, held)
            raise
        try:
            _let_go_of_signals(kept, held)
            _wait(proc, limit, deadline)
        finally:
            _end(proc)
        return subprocess.CompletedProcess(argv, proc.returncode, _read(out), _read(err))


def _hold_ending_signals(held: list[int]) -> dict:
    """Hold, while a run is started, each signal that ends this process: noted in `held`, and
    delivered by `_let_go_of_signals` once the caller holds the run and can kill its group.
    Raised as an interrupt inside `subprocess.Popen`, after the suite was started and before
    its caller held it, `claude-bp verify` ended and left the suite running (a parallel run
    under load). Only the main thread sets handlers; anywhere else nothing is held. The
    handlers kept, to put back."""
    import signal
    import threading

    if threading.current_thread() is not threading.main_thread():
        return {}
    kept = {}
    for name in ("SIGTERM", "SIGHUP", "SIGINT"):
        number = getattr(signal, name, None)
        if number is not None:
            kept[number] = signal.signal(number, lambda signum, _frame: held.append(signum))
    return kept


def _let_go_of_signals(kept: dict, held: list[int]) -> None:
    """Put the handlers `_hold_ending_signals` replaced back, and deliver what it held."""
    import signal

    for number, handler in kept.items():
        signal.signal(number, signal.SIG_DFL if handler is None else handler)
    if held:
        signal.raise_signal(held[0])


def _wait(proc: subprocess.Popen, limit: float, deadline: float | None = None) -> None:
    """Wait for a run to end, for at most `limit` seconds or until `deadline` where the run
    waited for its place first, and only while the founder is quiet."""
    deadline = time.monotonic() + limit if deadline is None else deadline
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            raise RanOutOfTime(limit)
        try:
            proc.wait(timeout=min(left, _LISTEN_EVERY))
            return
        except subprocess.TimeoutExpired:
            if _spoken():
                raise FounderSpoke() from None


def _end(proc: subprocess.Popen) -> None:
    """Kill the process group a run leads, and reap its leader."""
    if not hostos.kill_group(proc.pid) and proc.poll() is None:
        proc.kill()
    proc.wait()


def _read(handle) -> str:
    handle.seek(0)
    return handle.read().decode("utf-8", errors="replace")


def _tail(proc: subprocess.CompletedProcess) -> str:
    return hookio.tail_of(proc.stdout + proc.stderr)


def _pytest_config(root: Path, scratch: Path, top: Path | None = None) -> Path:
    """Which ini pytest is allowed to read: this repo's, or an empty one we write.

    Without `-c`, pytest walks UPWARD looking for a config file — so a `pytest.ini` in the
    repository's parent directory, a file the founder will never see in any diff, silently
    configured the run this gate was driving. Pinning the config to something inside the
    repository keeps every knob that shapes the run inside the thing being reviewed.

    The file pinned is the first to CARRY pytest's section, in pytest's own order. The first
    that merely existed used to win, so a `pyproject.toml` holding only `[tool.black]` was
    pinned over the `setup.cfg` or `tox.ini` that configured pytest: `pythonpath = src` was
    never read, every import failed, and a suite that passes was filed red. A file without
    the section is still pinned when none carries one — pytest reads it as empty, as it
    would itself, and the rootdir stays in the repository rather than moving to ours.

    When no file in `root` carries the section, the directories above it are searched too, up
    to `top` and never past it, as pytest searches from where it starts. A workspace member's
    `pyproject.toml` holding only `[project]` does not end pytest's search: `cd packages/api &&
    pytest` reads the workspace root's section. The gate pinned the member's file instead, so
    an `asyncio_mode = "auto"` set once for the whole workspace was lost to every suite detected
    inside it (#230).
    """
    found = _governing(root, top)
    if found is not None:
        return found
    present = [name for name in _PYTEST_SECTIONS if hostos.is_file(root / name)]
    if present:
        return root / present[0]
    empty = scratch / "pytest.ini"
    empty.write_text("[pytest]\n", encoding="utf-8")
    return empty


def _governing(root: Path, top: Path | None) -> Path | None:
    """The nearest file carrying pytest's section, from `root` up to `top`. None when none does."""
    for here in _up_to(root, top):
        carrying = [name for name in _PYTEST_SECTIONS if _carries_pytest(here, name)]
        if carrying:
            return here / carrying[0]
    return None


def configured_apart(root: Path, top: Path) -> bool:
    """Whether the tests under `root` are configured anywhere but in `root` itself.

    By a project below it with a configuration of its own, or by a configuration above it
    that pytest would read from there. Until 1.69.2 a run over `root` read neither, so a
    count taken from such a run was a count of a different run.
    """
    found = _governing(root, top)
    return len(projects(root)) > 1 or (found is not None and found.parent != root)


def _up_to(root: Path, top: Path | None) -> list[Path]:
    """`root`, then each directory above it up to `top`. Only `root` when `top` is not above it."""
    chain = [root]
    while top is not None and top in chain[-1].parents:
        chain.append(chain[-1].parent)
    return chain


def _excluded(ctx: GitContext) -> list[str]:
    """Paths this repository has told the gate to skip, relative to the suite's directory.

    The exclusions the runner's own config declares are neutralised on purpose — one line
    of `addopts` narrowed the run to whatever still passed — and that left a repository
    with fifteen-minute snapshot tests no way to say so at all. The difference is who
    holds the pen: `config.json` is refused to the session by `pre-tool`, so this list is
    the founder's, which `pytest.ini` is not (#158).
    """
    from . import config

    try:
        wanted = list(config.load(ctx).witness_exclude)
    except (AttributeError, TypeError, ValueError):
        return []
    return [name for name in wanted if isinstance(name, str) and name.strip()]


def left_out(ctx: GitContext, root: Path) -> list[str]:
    """What the gate's own run leaves out under `root`, relative to it: the founder's
    `witness_exclude`, and the test files git ignores and holds no copy of."""
    return _excluded(ctx) + ignored_tests(root)


def ignored_tests(root: Path) -> list[str]:
    """Test files under `root` that git ignores and does not track, relative to `root`.

    A file git ignores is in no commit and no clean checkout, so it is nobody's change and
    no part of the suite the trunk carries — and pytest does not read `.gitignore`. Started
    at the root, it collected `data/eval/test_providers.py` out of an ignored directory and
    the gate called a suite red whose 5,887 tests passed (#255).

    Each is named by the outermost ignored directory holding it, so a whole scratch tree
    costs one `--ignore` rather than one per file; otherwise by the file itself. Both come
    from `git check-ignore`, which names no tracked file and no directory git tracks a file
    under — so a test force-added past the rule still runs, and so does anything beside it.
    Empty when git cannot say.
    """
    from . import testcount

    found = [path.relative_to(root).as_posix() for path in testcount.files(root)]
    ignored = _git_listed(root, ["check-ignore", "-z", "--stdin"], found)
    if not ignored:
        return []
    above = sorted({directory for rel in ignored for directory in _parents_of(rel)})
    cover = set(_git_listed(root, ["check-ignore", "-z", "--stdin"], above))
    return sorted({next((d for d in _parents_of(rel) if d in cover), rel) for rel in ignored})


def _parents_of(rel: str) -> list[str]:
    """`a/b/c.py` -> [`a`, `a/b`]: outermost first."""
    parts = rel.split("/")
    return ["/".join(parts[:depth]) for depth in range(1, len(parts))]


def _git_listed(root: Path, args: list[str], paths: list[str]) -> list[str]:
    """The NUL-separated paths one git command prints, given `paths` on stdin. Empty on any
    failure — `check-ignore` exits 1 for "none of them", which is an answer, not an error."""
    if not paths:
        return []
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotePath=false", *args], input="\0".join(paths),
            cwd=str(root), capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode not in (0, 1):
        return []
    return [name for name in proc.stdout.split("\0") if name]


def projects(root: Path, skip: list[str] | None = None) -> list[Path]:
    """Where pytest has to be started to run the tests under `root` as they are configured.

    `root` first, then each directory below it whose own configuration governs a test file
    there: the nearest directory above the file that carries pytest's section, which is the
    file pytest itself reads when it is handed that test. A suite with one configuration, or
    none, is `[root]` and one run, exactly as before. `skip` is `witness_exclude`, so a
    project the founder excluded is not started either.

    pytest reads ONE configuration per run, found by walking up from where the run starts
    and never down. Started at the root of a repository whose tests live in `backend/`, it
    never read `backend/pyproject.toml`, and that project's `asyncio_mode = "auto"` did not
    exist: every async fixture errored, and the gate reported 226 failing over a suite that
    `make test`, which is `cd backend && pytest`, ran green (#230). Never above `root`, for
    the reason `_pytest_config` pins a file at all.
    """
    known: dict[Path, Path] = {}
    found = {_owner(test.parent, root, known)
             for test in testcount.files(root, SUFFIX["pytest"], skip)}
    return [root, *sorted(found - {root})]


def _owner(directory: Path, root: Path, known: dict[Path, Path]) -> Path:
    """The nearest directory from `directory` up that carries pytest's section, or `root`.

    `known` holds every directory already answered, because the files of one project share
    all of their parents and each would otherwise read the same configuration files again.
    """
    walked: list[Path] = []
    here = directory
    while here != root and here not in known and here != here.parent:
        if any(_carries_pytest(here, name) for name in _PYTEST_SECTIONS):
            known[here] = here
            break
        walked.append(here)
        here = here.parent
    owner = known.get(here, root)
    known.update(dict.fromkeys(walked, owner))
    return owner


def _run_pytest(ctx: GitContext, scratch: Path, env: dict[str, str] | None,
                where: Path | None = None, seconds: float | None = None,
                only: list[str] | None = None) -> Witnessed | None:
    """pytest, started wherever the tests under `where` are configured, counted from its reports.

    Once for a suite whose tests share one configuration, which is nearly every suite, and
    once per project where they do not (see `projects`), each run leaving the projects inside
    it to their own. The runs share one budget, and running out in any of them is running out.
    With `only`, each project is handed the files of it named there, and one named none is
    not started.
    """
    root = where or ctx.worktree_root
    skipped = left_out(ctx, root)
    homes = projects(root, skipped)
    budget = _budget(seconds)
    until = time.monotonic() + budget
    runs: list[tuple[Path, Witnessed]] = []
    for home, files in _to_run(homes, only, ctx.worktree_root):
        report = scratch / f"report-{len(runs)}.xml"
        ignored = [root / name for name in skipped] + [p for p in homes if home in p.parents]
        left = until - time.monotonic() if runs else budget
        if left <= 0:
            raise RanOutOfTime(budget)
        pinned = _pytest_config(home, scratch, ctx.worktree_root)
        cache = scratch / f"cache-{len(runs)}"
        env_of_run = {**(env or {}), "PYTEST_ADDOPTS": ""}
        python = python_for(home, ctx.worktree_root)
        rootdir = _rootdir(home, pinned, ctx.worktree_root)
        parallel = _parallelism(pinned, python, cpus_for(ctx))
        try:
            proc = _spawn(ctx, _pytest_argv(python, pinned, report, ignored, cache, rootdir, files,
                                            parallel), env_of_run, home, left)
        except RanOutOfTime:
            raise RanOutOfTime(budget) from None
        seen = _reported(proc, report)
        if seen is None:
            return None
        seen = _from_the_top(seen, rootdir, ctx.worktree_root)
        again = report.with_name(f"again-{report.name}")
        # Without `-n`: the second run is of the few tests that errored (decision 0034).
        runs.append((home, _once_more(ctx, _pytest_argv(python, pinned, again, ignored, cache,
                                                        rootdir, files),
                                      again, env_of_run, home, until - time.monotonic(), seen)))
    return _together(ctx.worktree_root, runs)


def _to_run(homes: list[Path], only: list[str] | None, top: Path) -> list[tuple[Path, list[Path]]]:
    """Each project pytest is started in, with the files named to it: every one of `homes` with
    none named, or, given `only` (paths from `top`), those holding some of them, each handed the
    files whose deepest project it is. A file under no project is left out."""
    if only is None:
        return [(home, []) for home in homes]
    found: dict[Path, list[Path]] = {}
    for path in (top / rel for rel in only):
        above = [home for home in homes if home in path.parents]
        if above:
            found.setdefault(max(above, key=lambda home: len(home.parts)), []).append(path)
    return [(home, found[home]) for home in homes if home in found]


def _rootdir(home: Path, pinned: Path, top: Path) -> Path:
    """The rootdir pytest takes for a run in `home` pinned to `pinned`: the pinned file's
    directory where that is `home` or a directory above it in the tree, as `cd home && pytest`
    takes it, and `home` where the file pinned is the gate's own empty one outside the tree, whose
    directory would otherwise name every test's `file=` from a temp directory."""
    where = pinned.parent
    if where == home or (where in home.parents and (where == top or top in where.parents)):
        return where
    return home


def _from_the_top(seen: Witnessed, rootdir: Path, top: Path) -> Witnessed:
    """`seen` with the files its report named, read from `rootdir`, named from the top of the
    tree."""
    def named(rel: str) -> str:
        path = Path(os.path.normpath(rootdir / rel))
        return path.relative_to(top).as_posix() if top in path.parents else rel

    timed: dict[str, float] = {}
    for rel, seconds in seen.timed.items():
        timed[named(rel)] = timed.get(named(rel), 0.0) + seconds
    return replace(seen, failures=tuple(dict.fromkeys(named(rel) for rel in seen.failures)),
                   timed=timed)


# The options of pytest-xdist a project's `addopts` keeps in the gate's run: how many workers,
# at most how many, and how tests are shared out. Nothing else of `addopts` is read.
_XDIST_VALUED = ("--numprocesses", "--maxprocesses", "--dist")
_XDIST_ASSIGNED = tuple(f"{name}=" for name in _XDIST_VALUED)
# `-n4`, `-nauto`, `-n=4`: the short flag with its value joined on.
_SHORT_WORKERS = re.compile(r"-n=?(.+)$")
_WORKER_COUNTS = ("--numprocesses", "--maxprocesses")


def _parallelism(config: Path, python: list[str], cpus: int) -> list[str]:
    """The xdist options `config`'s `addopts` declares, for the gate's run under `python`: a
    count of workers, or `auto`, held to `cpus` (`witness_cpus`, 0 for every CPU). Empty where it
    declares none, or where `python` cannot import xdist, which would refuse `-n` and run
    nothing."""
    declared = _xdist_options(_addopts(config))
    if not declared or not _imports(python, "xdist"):
        return []
    kept = []
    for flag, value in declared:
        if flag in _WORKER_COUNTS and cpus > 0 and (not value.isdigit() or int(value) > cpus):
            value = str(cpus)
        kept.append(f"{flag}={value}")
    return kept


def declares_parallel(root: Path) -> bool:
    """Whether the pytest configuration governing `root` asks for xdist's workers (`-n`)."""
    found = _governing(root, root)
    return found is not None and any(flag == "--numprocesses"
                                     for flag, _ in _xdist_options(_addopts(found)))


# Each pytest configuration file by the section it is read from (`freeze.runner_section`).
_SECTION_OF = {"pytest.toml": "pytest", ".pytest.toml": "pytest", "pytest.ini": "pytest",
               ".pytest.ini": "pytest", "pyproject.toml": "tool.pytest", "tox.ini": "pytest",
               "setup.cfg": "tool:pytest"}


def _addopts(config: Path) -> list[str]:
    """The words of `addopts` in `config`, as pytest splits them. Empty where it cannot be read."""
    import configparser

    from . import freeze

    section = _SECTION_OF.get(config.name)
    if section is None:
        return []
    try:
        part = testcount.pytest_section(config.name, config.read_text(encoding="utf-8"), section)
    except (OSError, UnicodeDecodeError, ValueError, configparser.Error, freeze.Unreadable):
        return []
    if not isinstance(part, dict):
        return []
    value = part.get("addopts", (part.get("ini_options") or {}).get("addopts"))
    try:
        if isinstance(value, str):
            return shlex.split(value)
    except ValueError:
        return []
    return [str(word) for word in value] if isinstance(value, list) else []


def _xdist_options(words: list[str]) -> list[tuple[str, str]]:
    """The xdist options among `words`, each as (its long name, its value), in their order."""
    found: list[tuple[str, str]] = []
    named = ""
    for word in words:
        short = _SHORT_WORKERS.match(word)
        if named:
            found.append((named, word))
            named = ""
        elif word == "-n" or word in _XDIST_VALUED:
            named = "--numprocesses" if word == "-n" else word
        elif word.startswith(_XDIST_ASSIGNED):
            name, _, value = word.partition("=")
            found.append((name, value))
        elif short:
            found.append(("--numprocesses", short.group(1)))
    return found


def _once_more(ctx: GitContext, argv: list[str], report: Path, env: dict[str, str], home: Path,
               left: float, seen: Witnessed) -> Witnessed:
    """`seen`, after running the tests that broke in it a second time, and those alone, when
    every one of them broke before the code under test answered (`Witnessed.unanswered`).

    An ERROR is a test that could not be set up, torn down or collected, and on a machine
    where several sessions run their suites at once it is as often the machine as the code.
    37 tests errored in the gate's run, in three files the branch did not touch; the same
    three files run straight after it passed 41 of 41, and `make check` on the same commit
    in the same minute passed all 7419 (#266). A connection lost in a test's body is the same
    machine, reported as a FAILURE (#339). A failed assertion is never run again: that is the
    code answering, and asking it twice is asking for a different answer.

    pytest picks the tests itself, from the cache of the run it just made: `--lf` runs what
    broke there, by node id, from a cache directory this gate gave both runs, outside the tree.
    Tests that did not break again are taken out of the count and named; any that did, or a
    second run that could not finish in the time left, leaves `seen` as it was, a failure.
    `argv` is the first run's, writing `report`; `--lfnf=none` makes a cache pytest cannot
    read run nothing rather than everything, which is no second run at all.
    """
    if not seen.unanswered or left <= 0:
        return seen
    try:
        proc = _spawn(ctx, [*argv, "--lf", "--lfnf=none"], env, home, left)
    except RanOutOfTime:
        return seen
    rerun = _reported(proc, report)
    if rerun is None or not rerun.passed or rerun.executed < seen.failed:
        # Still a lost connection only where whatever broke the second time broke that way too.
        lost = rerun is None or rerun.failed == rerun.disconnected
        return replace(seen, reproduced=rerun is not None and rerun.failed > 0,
                       disconnected=seen.disconnected if lost else 0)
    return replace(seen, returncode=0, failed=0, errors=0, recovered=seen.failed)


def _pytest_argv(python: list[str], config: Path, report: Path, ignored: list[Path],
                 cache: Path, rootdir: Path | None = None, files: list[Path] | tuple = (),
                 parallel: list[str] | tuple = ()) -> list[str]:
    """One pytest run as this gate drives it, under `python`, pinned to `config`, leaving
    `ignored` alone.

    `-o addopts=` and an empty PYTEST_ADDOPTS neutralise the one-line attack: a single
    `addopts = -k "not price"` or `--ignore=tests/test_total.py` in a config file the gate was
    otherwise happy to honour narrowed the run to whatever still passed. The gate had taken
    the recipe out of the trust path and left the runner's CONFIGURATION in it — it chose
    where the report went, and not what was executed.

    `ignored` is absolute, because a relative `--ignore` is read from wherever pytest starts,
    and a suite configured per project starts it in more than one place.

    `cache` is where pytest keeps what broke, the gate's own and outside the tree, so that a
    second run of the tests that errored (`_once_more`) reads the list this run wrote and
    nothing a session could have written there first.

    `-o junit_family=xunit1` writes each case's `file=`, from `rootdir` (`_rootdir`): which files
    a red run failed in, all of them, and the seconds each file took. `files` is the card's tests
    where only they are run, absolute, which pytest takes past every `--ignore`, so the caller
    has left out what the gate leaves out. `parallel` is the xdist options the project's
    `addopts` keeps (`_parallelism`); nothing else of it is.
    """
    return [
        *python, "-m", "pytest", "-q",
        "-c", str(config),
        *([f"--rootdir={rootdir}"] if rootdir is not None else []),
        "-o", "addopts=",
        "-o", f"cache_dir={cache}",
        "-o", "junit_family=xunit1",
        f"--junitxml={report}",
        *(f"--ignore={path}" for path in ignored),
        *parallel,
        *(str(path) for path in files),
    ]


def _reported(proc: subprocess.CompletedProcess | None, report: Path) -> Witnessed | None:
    """What one pytest run's own report says it did. None when there is no report to read."""
    if proc is None or not hostos.is_file(report):
        return None

    from . import evidence

    artifact = evidence.parse_artifact(report)
    if artifact is None:
        return None
    executed = max(artifact.total - artifact.skipped, 0)
    return Witnessed(proc.returncode, executed, artifact.failed, _tail(proc), "pytest",
                     errors=artifact.errors, first=artifact.first,
                     disconnected=artifact.disconnected, answered=artifact.answered,
                     failures=artifact.failures, timed=dict(artifact.seconds))


def _together(base: Path, runs: list[tuple[Path, Witnessed]]) -> Witnessed | None:
    """One account of a suite that pytest had to be started in several places to run.

    The counts add up, and the status is that of the first run that broke. A run that found
    nothing to collect broke nothing: the root of a repository whose tests all live in their
    projects collects nothing by design. Each run's output is headed with where it ran,
    because pytest names every file from there, and the runs that failed come last, since the
    end of the output is the part that is kept. None where no run was started: the card's tests
    lay in no project.
    """
    if not runs:
        return None
    if len(runs) == 1:
        return runs[0][1]
    seen = [one for _, one in runs]
    spoke = [run for run in runs if not run[1].ran_nothing]
    shown = sorted(spoke or runs, key=lambda run: not run[1].passed)
    tail = "\n".join(f"pytest in {_label(base, home)}:\n{one.tail}" for home, one in shown)
    return Witnessed(_status(seen), sum(one.executed for one in seen),
                     sum(one.failed for one in seen), hookio.tail_of(tail), "pytest",
                     **_reports_together(seen), **_what_broke_together(seen))


def _reports_together(seen: list[Witnessed]) -> dict:
    """What several runs' reports name, as one: every file failed in, once, in the order met, and
    each file's seconds added up."""
    timed: dict[str, float] = {}
    for one in seen:
        for rel, seconds in one.timed.items():
            timed[rel] = timed.get(rel, 0.0) + seconds
    return {"failures": tuple(dict.fromkeys(rel for one in seen for rel in one.failures)),
            "timed": timed}


def _what_broke_together(seen: list[Witnessed]) -> dict:
    """The ERRORs of several runs as one: counted together, and the first test that broke
    taken from a run still broken before one that recovered."""
    broken = [one for one in seen if not one.passed]
    return {
        "errors": sum(one.errors for one in seen),
        "first": next((one.first for one in [*broken, *seen] if one.first), ""),
        "recovered": sum(one.recovered for one in seen),
        "reproduced": any(one.reproduced for one in seen),
        "disconnected": sum(one.disconnected for one in seen),
        "answered": sum(one.answered for one in seen),
    }


def _status(seen: list[Witnessed]) -> int:
    """The exit status of several runs taken as one: the first that broke, if any did."""
    broke = [one.returncode for one in seen if one.returncode not in (0, PYTEST_NO_TESTS)]
    if broke:
        return broke[0]
    return 0 if any(not one.ran_nothing for one in seen) else PYTEST_NO_TESTS


def _label(base: Path, home: Path) -> str:
    """Where one run was started, the way the rest of the gate names a suite's directory."""
    if home == base:
        return "the repository"
    if base in home.parents:
        return f"{home.relative_to(base).as_posix()}/"
    return str(home)


# What the gate's own `go test` runs under in place of anything `go env -w` left behind.
# Its only job is to be non-empty; see `_run_go`. `-short=false` is what go does with no
# flags at all, and a flag every go release that reads GOFLAGS knows, so the run is the
# default one everywhere.
GOFLAGS = "-short=false"


def _run_go(ctx: GitContext, env: dict[str, str] | None,
            where: Path | None = None, seconds: float | None = None) -> Witnessed | None:
    """`go test -json` emits one event per test action on stdout.

    Go has no report-file flag, so the stream is the report — but the stream comes from
    the `go` binary this gate invoked, not from a recipe the project wrote, which is the
    property that matters.
    """
    # GOFLAGS overridden: `go env -w GOFLAGS=-run=TestAdd` is ONE command, writes
    # ~/.config/go/env outside the repository, appears in no diff and no commit, and
    # silently restricted the gate's own `go test` to a test that passes. Zero bytes
    # changed inside the thing under review.
    #
    # Overridden with a VALUE, never blanked. go reads an empty variable as an unset one
    # and falls back to that very file, so the blank this used to pass restored the attack
    # it was written to stop: a regression failed the first Stop and passed the next one,
    # after one `go env -w`, and the red record was cleared on the way. Any value at all
    # replaces the file's; this one is the default, so it replaces it with nothing.
    proc = _spawn(ctx, ["go", "test", "-json", "./..."], {**(env or {}), "GOFLAGS": GOFLAGS},
                  where, _budget(seconds))
    if proc is None:
        return None

    executed = failed = 0
    for line in proc.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or not event.get("Test"):
            continue
        if event.get("Action") == "pass":
            executed += 1
        elif event.get("Action") == "fail":
            executed += 1
            failed += 1
    return Witnessed(proc.returncode, executed, failed, _tail(proc), "go")
