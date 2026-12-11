#!/usr/bin/env python3
"""Run the test suite across processes: `make test`, `make check` and the release's parts.

This suite spawns real subprocesses against real git repositories, and running every module in
one process is what lets it catch state leaking between tests — the class of defect this whole
project is written about. Splitting across processes hides exactly that, so the one-process run
stays as `make test-serial`: the release workflow waits on `--part i/N` over N runners and runs
it beside them, on the same commit, opening an issue when that one is red (decision 0157).
Locally `make test` runs here since card 0142: one process took twenty minutes, this two.

The unit of work is one TestCase class, not one module: by module, the heaviest module
bounded the wall clock however many shards ran. Each class weighs what it took last time,
recorded outside the tree in the git common dir so every worktree balances on one record;
a class with no record weighs its test count at the recorded seconds per test.

Measured on a 24-thread machine, 139 modules: 407s and 383s by module across eight shards;
169s and 143s by class across 24 with durations recorded; 159s at 36, so more shards than
CPUs buys nothing once every CPU has one. The floor was one test,
`TestStateFromEveryReleaseStillLoads`, walking every release tag: 140s of a 140s run. It walks
five here and every tag only in the release's serial job (card 0071): 118s across 24, bounded by
the suite's whole CPU time rather than by one class.

Standard library only, like everything else here — a test runner that needs installing is
one more thing between a change and knowing whether it broke something.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import signal
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
TIMES_NAME = "run_tests-times.json"
# What one shard held at its peak before any run recorded it: the shard's own Python plus
# its largest child, recorded on this suite at 167-172 MB. Rounded up, since a guess that is
# too high costs shards and one that is too low costs the machine. Times the shard count it
# overstates the whole: 24 shards sampled together peaked at 1.9-2.5 GB, not 24 x 170 MB.
UNMEASURED_SHARD_KB = 256 * 1024
# The share of the memory free at start that the shards may take together. The machine is
# shared with other sessions, emulators and builds; the rest stays theirs.
MEMORY_SHARE = 0.6
# A shard count set by hand, for a run that `-j` cannot reach (pytest's `-n auto`, a make target).
JOBS_ENV = "CLAUDE_BP_TEST_JOBS"


def shard_env() -> dict:
    """The environment one shard runs in. Split out so a test can ask what it contains.

    A shard that cannot import is a red run whatever the code under test does, and this
    file is not the gate, so nothing else would notice.
    """
    env = dict(os.environ)
    # `unittest <module>` does not put the tests directory on the path the way `discover
    # -t tests` does, so every shard failed to import `helpers` before this line existed.
    #
    # `plugin/lib` for the same reason, one layer along: `helpers` is what puts it on
    # `sys.path`, so a module importing `claude_bestpractice` at import time worked only
    # while some EARLIER module in the same process had already imported `helpers`. The
    # serial run always has one; a shard that opens with `test_gitpolicy` does not, and
    # died on `ModuleNotFoundError: claude_bestpractice`. So the fast runner was red
    # whatever the code did, which is why nobody used it and every decision waited on the
    # six-minute serial run.
    env["PYTHONPATH"] = os.pathsep.join(
        [str(TESTS), str(ROOT / "plugin" / "lib"), env.get("PYTHONPATH", "")]
    ).rstrip(os.pathsep)
    return env


def unit_of(test: unittest.TestCase) -> str:
    """The name a shard loads `test` by: its class, or the module that failed to import."""
    cls = type(test)
    if cls.__module__ == "unittest.loader":
        # A module that failed to import is a `_FailedTest` named after it; loading that
        # name in a shard reproduces the import error where it can be read.
        return test._testMethodName
    return f"{cls.__module__}.{cls.__qualname__}"


def each_test(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from each_test(item)
        else:
            yield item


def units() -> dict[str, int]:
    """Every class `make test` would run, with its test count, asked of a child process.

    A child because discovery imports every test module, and `helpers` sets the sandbox
    HOME as it is imported: done here, every shard would inherit one HOME and share it.
    """
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", __file__, "--list"],
        cwd=str(ROOT), env=shard_env(), capture_output=True, text=True, timeout=300,
    )
    if proc.returncode != 0:
        raise SystemExit(f"listing the tests failed:\n{proc.stdout}{proc.stderr}")
    return json.loads(proc.stdout.splitlines()[-1])


def list_units() -> int:
    counts: dict[str, int] = {}
    for test in each_test(unittest.defaultTestLoader.discover(str(TESTS), top_level_dir=str(TESTS))):
        name = unit_of(test)
        counts[name] = counts.get(name, 0) + 1
    print(json.dumps(counts))
    return 0


def weigh(counts: dict[str, int], recorded: dict[str, float]) -> list[tuple[str, float]]:
    """Each unit's expected seconds: as recorded, else its test count at the recorded rate.

    The rate is seconds per test over the units that have a record, so a new class weighs
    in the same currency as the measured ones; with no record at all every test weighs 1.
    """
    known = [name for name in counts if name in recorded]
    tests = sum(counts[name] for name in known)
    per_test = sum(recorded[name] for name in known) / tests if tests else 1.0
    return [(name, recorded[name] if name in recorded else count * per_test)
            for name, count in counts.items()]


def shards(weighted: list[tuple[str, float]], count: int) -> list[list[str]]:
    """Heaviest unit first, each onto the lightest shard so far.

    Round-robin by filename put the two heaviest modules together and left the wall clock
    at the sum of both. This is the standard longest-processing-time heuristic. Each shard
    then runs its units in name order, so a module's classes stay adjacent and its
    `setUpModule` runs once per shard rather than once per class.
    """
    buckets: list[list[str]] = [[] for _ in range(count)]
    loads = [0.0] * count
    for name, size in sorted(weighted, key=lambda pair: (-pair[1], pair[0])):
        lightest = loads.index(min(loads))
        buckets[lightest].append(name)
        loads[lightest] += size
    return [sorted(b) for b in buckets if b]


def parse_part(text: str) -> tuple[int, int]:
    """`i/N`, one-based, as the release matrix writes it; ValueError on anything else."""
    index, sep, total = text.partition("/")
    if not sep or not index.isdigit() or not total.isdigit():
        raise ValueError(f"a part is written i/N, not {text!r}")
    i, n = int(index), int(total)
    if n < 1 or not 1 <= i <= n:
        raise ValueError(f"part {text!r} is not one of 1..N")
    return i, n


def part_units(counts: dict[str, int], index: int, total: int) -> list[str]:
    """The classes part `index` of `total` runs, by test count alone.

    Every matrix job computes its own part, so the split reads nothing one runner may have
    and another not: no times record. Heaviest first onto the lightest part, as `shards`,
    with empty parts kept so the numbering holds when there are fewer classes than parts.
    """
    loads = [0.0] * total
    parts: list[list[str]] = [[] for _ in range(total)]
    for name, size in sorted(weigh(counts, {}), key=lambda pair: (-pair[1], pair[0])):
        lightest = loads.index(min(loads))
        parts[lightest].append(name)
        loads[lightest] += size
    return sorted(parts[index - 1])


def only_part(parser: argparse.ArgumentParser, counts: dict[str, int], text: str) -> dict[str, int]:
    """`counts` narrowed to part `text` (`i/N`); a malformed part is the parser's usage error."""
    try:
        index, total = parse_part(text)
    except ValueError as exc:
        parser.error(str(exc))
    mine = set(part_units(counts, index, total))
    return {name: n for name, n in counts.items() if name in mine}


def default_jobs(cpus: int, available_kb: int, shard_kb: int, load: float = 0.0) -> int:
    """One shard per CPU this process may use and nothing else is using, fewer when memory
    would not hold them.

    `cpus` is the affinity mask's count, so whatever narrows this process to some cores
    narrows the run with it. `load` is the 1-minute load average (`machine_load`): the
    machine is shared with other sessions, and a shard on a CPU they hold only slows both.
    However busy the machine, the load leaves half the CPUs, and two at least (fewer only where
    the mask has fewer): on 11.12 the other sessions held the load at 28-31 on 24 CPUs for half
    an hour, a floor of two shards ran the suite past 24 minutes where 19 shards took 172s, and
    the scheduler gives a run its share by how many processes it has. The memory bound keeps the shards together under MEMORY_SHARE of what was
    available at start; unknown memory (0) bounds nothing.
    """
    jobs = max(1, cpus)
    if load > 0:
        jobs = max(min(max(2, jobs // 2), jobs), jobs - round(load))
    if available_kb > 0 and shard_kb > 0:
        jobs = min(jobs, int(available_kb * MEMORY_SHARE // shard_kb))
    return max(1, jobs)


def usable_cpus() -> int:
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def machine_load(loadavg: Path = Path("/proc/loadavg")) -> float:
    """The 1-minute load average, or 0 where the system does not say (macOS, Windows)."""
    try:
        return max(float(loadavg.read_text(encoding="ascii").split()[0]), 0.0)
    except (OSError, ValueError, IndexError):
        return 0.0


def requested_jobs(flag: int | None) -> int | None:
    """`-j`, else CLAUDE_BP_TEST_JOBS: a count asked for by hand wins over what the machine
    suggests. Named as a suite switch (`CLAUDE_BP_`), which tests/helpers.py's sandbox keeps."""
    if flag:
        return flag
    try:
        return int(os.environ.get(JOBS_ENV, "")) or None
    except ValueError:
        return None


def free_jobs(shard_kb: int = UNMEASURED_SHARD_KB) -> tuple[int, str]:
    """The shard count this machine has room for now, and the line that says why."""
    cpus = usable_cpus()
    free = available_kb()
    load = machine_load()
    jobs = default_jobs(cpus, free, shard_kb, load)
    return jobs, (f"{cpus} CPU(s), load {load:.1f}, {shard_kb // 1024} MB a shard, "
                  f"{free // 1024} MB available")


def available_kb(meminfo: Path = Path("/proc/meminfo")) -> int:
    """MemAvailable in kB, or 0 where the system does not say (macOS, Windows)."""
    if not meminfo.is_file():
        return 0
    for line in meminfo.read_text(encoding="ascii", errors="replace").splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1])
    return 0


def times_path() -> Path:
    """Where durations are kept: the git common dir, else the user's cache dir.

    Outside the tree and outside the plugin's own state directory, so no commit carries it
    and no gate reads it.
    """
    proc = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=30,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        return Path(proc.stdout.strip()) / TIMES_NAME
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / TIMES_NAME


def read_times(path: Path) -> dict:
    """The record, or an empty one when there is none or it cannot be read as one."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"classes": {}}
    if not isinstance(data, dict) or not isinstance(data.get("classes"), dict):
        return {"classes": {}}
    return data


def record_times(path: Path, results: list[dict]) -> None:
    """Merge this run's durations and memory peak into the record, replacing it whole.

    Classes this run did not see stay: another worktree on another branch reads the same
    file. Written to a sibling and renamed, so a run reading it meanwhile sees one version.
    """
    data = read_times(path)
    peaks = [r.get("peak_kb", 0) for r in results]
    for result in results:
        data["classes"].update(result.get("classes", {}))
    if peaks and max(peaks) > 0:
        data["shard_peak_kb"] = max(peaks)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, sort_keys=True)
    os.replace(tmp, path)


class TimedResult(unittest.TextTestResult):
    """Seconds per class: the time since the previous test ended, given to this one's class,
    so a class's fixtures count toward it."""

    def startTestRun(self) -> None:
        super().startTestRun()
        self.spent: dict[str, float] = {}
        self.mark = time.perf_counter()

    def stopTest(self, test) -> None:
        super().stopTest(test)
        now = time.perf_counter()
        name = unit_of(test)
        self.spent[name] = self.spent.get(name, 0.0) + now - self.mark
        self.mark = now


def peak_kb() -> int:
    """The shard's own peak plus its largest child's, in kB; 0 where it cannot be read."""
    try:
        import resource
    except ImportError:
        return 0
    own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    child = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return own + child


def children_cpu() -> str:
    """", N CPU-s": the CPU every finished child of this run spent, the shards and what they ran
    and waited for, which is what card 0160 budgets; empty where it cannot be read."""
    try:
        import resource
    except ImportError:
        return ""
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return f", {used.ru_utime + used.ru_stime:.0f} CPU-s"


def run_shard(out: str, names: list[str]) -> int:
    """One shard's body: what `python -m unittest <names> -q` does, timed per class."""
    # As `-m unittest` from the root would have it: the root first on the path, not tools/.
    sys.path[0] = str(ROOT)
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    runner = unittest.TextTestRunner(
        verbosity=0, resultclass=TimedResult,
        warnings=None if sys.warnoptions else "default",
    )
    result = runner.run(suite)
    Path(out).write_text(json.dumps({"classes": result.spent, "peak_kb": peak_kb()}), encoding="utf-8")
    return 0 if result.wasSuccessful() else 1


def start(bucket: list[str], scratch: Path, index: int) -> tuple[subprocess.Popen, Path]:
    """A shard writing to a file rather than a pipe: a pipe nobody reads yet fills, and the
    shard writing a long failure into it stops until its turn to be read comes."""
    log = (scratch / f"shard-{index}.log").open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-X", "utf8", __file__, "--shard", str(scratch / f"shard-{index}.json"), *bucket],
        cwd=str(ROOT), env=shard_env(), stdout=log, stderr=subprocess.STDOUT,
    )
    log.close()
    return proc, scratch / f"shard-{index}.log"


def collect(scratch: Path, count: int) -> list[dict]:
    """What each shard recorded; a shard that died before writing records nothing."""
    results = []
    for index in range(count):
        path = scratch / f"shard-{index}.json"
        if path.is_file():
            results.append(json.loads(path.read_text(encoding="utf-8")))
    return results


def failure(bucket: list[str], code: int, log: Path) -> str:
    """A failing shard as the report shows it: what it held, how it ended, then its log. A shard
    the kernel killed (out of memory, say) can leave an empty log; this line is then all there is."""
    how = f"killed by {signal.Signals(-code).name}" if code < 0 else f"exit {code}"
    held = ", ".join(bucket[:6]) + (f" and {len(bucket) - 6} more" if len(bucket) > 6 else "")
    said = log.read_text(encoding="utf-8", errors="replace").rstrip() if log.exists() else ""
    return f"\n--- failing shard ({how}): {held}\n{said or '(it printed nothing)'}"


def keep_times(path: Path, measured: list[dict]) -> bool:
    """Record the times, or say they were not kept: they only balance the next run's shards, and
    a git dir a sandbox will not let this write must not turn a green run red."""
    try:
        record_times(path, measured)
    except OSError:
        return False
    return True


def choose_jobs(requested: int | None, record: dict) -> tuple[int, str]:
    """The shard count and the line that says where it came from."""
    asked = requested_jobs(requested)
    if asked:
        return max(1, asked), "-j" if requested else JOBS_ENV
    return free_jobs(int(record.get("shard_peak_kb") or UNMEASURED_SHARD_KB))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-j", type=int, default=None,
                        help="shards to run at once (default: CLAUDE_BP_TEST_JOBS, else one per usable CPU "
                             "the load leaves free, fewer if memory would not hold them)")
    parser.add_argument("--part", default=None,
                        help="run only part i of N (i/N), split by test count so every "
                             "runner of a matrix computes the same split")
    parser.add_argument("--list", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--shard", nargs="+", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.list:
        return list_units()
    if args.shard:
        return run_shard(args.shard[0], args.shard[1:])

    started = time.time()
    counts = units()
    if args.part:
        # An empty part (more parts than classes) runs no shard and passes: "0 class(es)".
        counts = only_part(parser, counts, args.part)
    path = times_path()
    record = read_times(path)
    jobs, why = choose_jobs(args.j, record)
    buckets = shards(weigh(counts, record["classes"]), jobs)
    with tempfile.TemporaryDirectory(prefix="claude-bestpractice-shards-") as scratch:
        running = [start(bucket, Path(scratch), i) for i, bucket in enumerate(buckets)]
        failed = [failure(bucket, proc.wait(), log)
                  for bucket, (proc, log) in zip(buckets, running) if proc.wait() != 0]
        kept = keep_times(path, collect(Path(scratch), len(buckets)))

    elapsed = time.time() - started
    if failed:
        for output in failed:
            print(output)
        print(f"\n{len(failed)} of {len(running)} shard(s) failed in {elapsed:.0f}s{children_cpu()}", file=sys.stderr)
        # Name the one-process run: a test that fails here and passes there, or the other
        # way round, is state leaking between tests, the one thing this runner cannot see.
        print("`make test-serial` runs the same tests in one process.", file=sys.stderr)
        return 1

    print(f"{len(counts)} class(es) across {len(running)} shard(s) ({why}): OK in {elapsed:.0f}s{children_cpu()}"
          + ("" if kept else f" (times not kept: {path} cannot be written)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
