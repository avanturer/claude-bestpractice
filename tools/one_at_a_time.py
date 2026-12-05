#!/usr/bin/env python3
"""Run a heavy check only where no other heavy check holds this tree: `make check-fast`, `make replay`
and `make test*` (card 0185).

    python3 tools/one_at_a_time.py TARGET [--passed FILE] -- COMMAND...

On 05.12 a session ran `make replay` while its own `make check-fast`, which replays, was running: the
same fifteen-minute job twice at once on a machine the other sessions share. A rule to remember did
not stop it, so the Makefile runs every heavy target through this. The first takes a lock in the git
common dir, one per working tree; a second prints "already running: <target> pid <n> since <time>",
waits for it, and then runs, where each heavy step reuses what the first left: the replay skips the
sources it passed (`--once`), the release Python's suite a tree written to `suite-passed`, and with
`--passed FILE` a run that waited skips this tree where the run it waited for wrote it to FILE while
it waited. A record of the tree from before the wait is not that run's pass, and does not skip it.

A command run under the lock holds it for whatever it starts (`BP_HEAVY_CHECK`), so check-fast's own
replay and suite run inside it and do not wait on themselves. A dry run (`make -n`) holds nothing.
Where the system has no `flock` (Windows) every command simply runs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows: nothing to lock with, so nothing waits
    fcntl = None  # type: ignore[assignment]

HELD = "BP_HEAVY_CHECK"


def main() -> int:
    args = _arguments()
    lock = lock_path()
    if lock is None or fcntl is None or dry_run(os.environ.get("MAKEFLAGS", "")) \
            or os.environ.get(HELD) == str(lock):
        return run(args.command, None)
    with lock.open("a+", encoding="utf-8") as handle:
        before = recorded(Path(args.passed)) if args.passed else []
        waited = _take(handle, args.target)
        if waited and args.passed and passed_here(Path(args.passed), before):
            print(f"{args.target}: passed on this tree while this waited, reused")
            return 0
        return run(args.command, lock)


def _arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """The target and its options, then everything after `--` as the command, read as given."""
    argv = sys.argv[1:] if argv is None else argv
    cut = argv.index("--") if "--" in argv else len(argv)
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0],
                                     usage="%(prog)s TARGET [--passed FILE] -- COMMAND...")
    parser.add_argument("target", help="the make target, as the waiting one is told")
    parser.add_argument("--passed", help="the trees a pass was written to, reused after a wait")
    args = parser.parse_args(argv[:cut])
    args.command = argv[cut + 1:]
    if not args.command:
        parser.error("a command after --")
    return args


def dry_run(makeflags: str) -> bool:
    """Whether make was asked only to print (`-n`): its single-letter flags are MAKEFLAGS' first
    word, written without a dash."""
    first = makeflags.split()[0] if makeflags.split() else ""
    return not first.startswith("-") and "n" in first


def lock_path() -> Path | None:
    """This working tree's lock, in the git common dir every tree of the clone shares; None
    outside a repository."""
    common = _git("rev-parse", "--path-format=absolute", "--git-common-dir")
    top = _git("rev-parse", "--show-toplevel")
    if not common or not top:
        return None
    return Path(common) / f"heavy-check-{hashlib.sha256(top.encode()).hexdigest()[:12]}.lock"


def _take(handle, target: str) -> bool:
    """Hold the lock, waiting for whoever has it after saying who; True where this waited."""
    waited = False
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.seek(0)
        print(f"{target}: {holder(handle.read())}; waiting for it", flush=True)
        fcntl.flock(handle, fcntl.LOCK_EX)
        waited = True
    handle.seek(0)
    handle.truncate()
    handle.write(json.dumps({"target": target, "pid": os.getpid(),
                             "since": time.strftime("%Y-%m-%d %H:%M:%S %Z")}))
    handle.flush()
    return waited


def holder(said: str) -> str:
    """The line naming the run that holds the lock, from what it wrote there."""
    try:
        held = json.loads(said)
    except ValueError:
        held = {}
    if not isinstance(held, dict):
        held = {}
    return (f"already running: {held.get('target', 'a heavy check')} pid {held.get('pid', '?')} "
            f"since {held.get('since', '?')}")


def recorded(record: Path) -> list[str]:
    """The trees `record` lists, oldest first; none where it cannot be read."""
    try:
        return record.read_text(encoding="utf-8").split()
    except OSError:
        return []


def passed_here(record: Path, before: list[str]) -> bool:
    """Whether this tree, with nothing uncommitted, was written to `record` since it listed
    `before`: once more than then, so by the run this one waited for, not by a pass of the same
    tree from earlier, which `make test` does not skip."""
    if _git("status", "--porcelain") != "":
        return False
    tree = _git("rev-parse", "-q", "--verify", "HEAD^{tree}")
    return bool(tree) and recorded(record).count(tree) > before.count(tree)


def run(command: list[str], lock: Path | None) -> int:
    """`command`'s exit, with the lock it runs under named to what it starts."""
    env = dict(os.environ)
    if lock is not None:
        env[HELD] = str(lock)
    proc = subprocess.Popen(command, env=env)
    try:
        return proc.wait()
    except KeyboardInterrupt:
        return proc.wait()


def _git(*args: str) -> str | None:
    done = subprocess.run(["git", *args], capture_output=True, text=True, timeout=60)
    return done.stdout.strip() if done.returncode == 0 else None


if __name__ == "__main__":
    sys.exit(main())
