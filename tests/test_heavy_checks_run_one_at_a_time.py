"""One heavy check a working tree at a time: a second one is told who holds it, waits, then reuses what it left
(card 0185).

On 05.12 a session ran `make replay` while its own `make check-fast`, which replays, was running: the same
fifteen-minute job twice at once on a shared machine. `make check-fast`, `make replay` and `make test*`
now run through `tools/one_at_a_time.py`, which holds a lock in the git common dir for the tree. Driven
on a throwaway repository with `sh` commands that wait for a file, so who ran when is read off a log.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import helpers  # noqa: F401  (puts the plugin's library on the path)

from claude_bestpractice.hostos import remove_tree

ROOT = Path(__file__).resolve().parent.parent
HEAVY = ("check-fast", "replay", "test", "test-serial", "test-release-python", "test-part")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


@unittest.skipIf(os.name == "nt", "flock and a POSIX shell")
class TestHeavyChecksRunOneAtATime(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.repo)
        (self.repo / "tools").mkdir()
        shutil.copy(ROOT / "tools" / "one_at_a_time.py", self.repo / "tools" / "one_at_a_time.py")
        _git(self.repo, "init", "-q", "-b", "main")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-qm", "base")
        self.scratch = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.scratch)
        self.order = self.scratch / "order"
        self.release = self.scratch / "release"
        self.procs: list[subprocess.Popen] = []
        self.addCleanup(self._stop)

    def _stop(self) -> None:
        self.release.touch()
        for proc in self.procs:
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()

    def start(self, target: str, line: str, *flags: str, cwd: Path | None = None,
              env: dict | None = None) -> tuple[subprocess.Popen, Path]:
        out = self.scratch / f"{target}-{len(self.procs)}.out"
        with out.open("w") as handle:
            proc = subprocess.Popen(
                [sys.executable, "tools/one_at_a_time.py", target, *flags, "--", "sh", "-c", line],
                cwd=str(cwd or self.repo), stdout=handle, stderr=subprocess.STDOUT,
                env={**os.environ, **(env or {})})
        self.procs.append(proc)
        return proc, out

    def holding(self, target: str = "check-fast", after: str = "") -> subprocess.Popen:
        """A run of `target` holding the lock until `self.release` exists, then running `after`."""
        started = self.scratch / "started"
        proc, _ = self.start(target, f"touch {started}; while [ ! -e {self.release} ]; do sleep 0.05; done;"
                                     f" {after} echo first >> {self.order}")
        self._until(started.exists)
        return proc

    def _until(self, ready, seconds: float = 20) -> None:
        deadline = time.monotonic() + seconds
        while not ready():
            if time.monotonic() > deadline:
                self.fail("timed out")
            time.sleep(0.05)

    def waited_on(self, passed: Path) -> str:
        """What a `test --passed passed` run said after waiting for the holder, which it released."""
        second, out = self.start("test", f"echo second >> {self.order}", "--passed", str(passed))
        self._until(lambda: "already running" in out.read_text())
        self.release.touch()
        self.assertEqual(0, second.wait(timeout=20))
        return out.read_text()

    def test_a_second_is_told_who_holds_the_tree_and_waits_for_it(self):
        first = self.holding()
        second, out = self.start("replay", f"echo second >> {self.order}")

        self._until(lambda: "already running" in out.read_text())
        time.sleep(0.3)
        self.assertIsNone(second.poll(), "the second ran beside the first")
        self.assertRegex(out.read_text(), rf"replay: already running: check-fast pid {first.pid} since "
                                          r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")

        self.release.touch()

        self.assertEqual(0, second.wait(timeout=20))
        self.assertEqual(["first", "second"], self.order.read_text().split())

    def test_what_a_heavy_check_starts_runs_inside_it(self):
        """check-fast's own replay and suite do not wait on the check-fast that started them."""
        proc, out = self.start("check-fast", "python3 tools/one_at_a_time.py replay -- echo inner")
        self.assertEqual(0, proc.wait(timeout=20), out.read_text())
        self.assertEqual("inner", out.read_text().strip())

    def test_a_run_that_waited_reuses_a_pass_written_on_this_tree_while_it_waited(self):
        passed = self.scratch / "suite-passed"
        tree = _git(self.repo, "rev-parse", "HEAD^{tree}")
        self.holding("test-release-python", after=f"echo {tree} >> {passed};")
        said = self.waited_on(passed)
        self.assertIn("test: passed on this tree while this waited, reused", said)
        self.assertEqual(["first"], self.order.read_text().split())

    def test_a_run_that_waited_on_an_uncommitted_edit_runs_itself(self):
        """The record names a clean tree; this tree's files are not that tree while an edit is
        uncommitted, so the pass is not this one's."""
        edited = self.repo / "a.txt"
        edited.write_text("committed\n")
        _git(self.repo, "add", "a.txt")
        _git(self.repo, "commit", "-qm", "a file")
        passed = self.scratch / "suite-passed"
        tree = _git(self.repo, "rev-parse", "HEAD^{tree}")
        self.holding("test-release-python", after=f"echo {tree} >> {passed};")
        edited.write_text("edited, not committed\n")
        said = self.waited_on(passed)
        self.assertNotIn("reused", said)
        self.assertEqual(["first", "second"], self.order.read_text().split())

    def test_a_pass_of_this_tree_from_before_the_wait_is_not_reused(self):
        """The holder skipped the suite over a pass already recorded and wrote nothing: that pass
        is not one the run it waited for wrote, and `make test` records and never skips."""
        passed = self.scratch / "suite-passed"
        passed.write_text(_git(self.repo, "rev-parse", "HEAD^{tree}") + "\n")
        self.holding("test-release-python")
        said = self.waited_on(passed)
        self.assertNotIn("reused", said)
        self.assertEqual(["first", "second"], self.order.read_text().split())

    def test_the_holder_passing_a_tree_recorded_before_is_reused(self):
        """A pass of this tree from earlier does not hide the one the holder writes while this waits."""
        passed = self.scratch / "suite-passed"
        tree = _git(self.repo, "rev-parse", "HEAD^{tree}")
        passed.write_text(tree + "\n")
        self.holding("test-release-python", after=f"echo {tree} >> {passed};")
        said = self.waited_on(passed)
        self.assertIn("test: passed on this tree while this waited, reused", said)
        self.assertEqual(["first"], self.order.read_text().split())

    def test_a_run_that_waited_on_a_failed_holder_runs_itself(self):
        passed = self.scratch / "suite-passed"
        started = self.scratch / "started"
        first, _ = self.start("test-release-python", f"touch {started}; while [ ! -e {self.release} ]; do sleep 0.05;"
                                                     f" done; echo first >> {self.order}; exit 1")
        self._until(started.exists)
        second, out = self.start("test", f"echo second >> {self.order}", "--passed", str(passed))
        self._until(lambda: "already running" in out.read_text())

        self.release.touch()

        self.assertEqual(1, first.wait(timeout=20))
        self.assertEqual(0, second.wait(timeout=20))
        self.assertNotIn("reused", out.read_text())
        self.assertEqual(["first", "second"], self.order.read_text().split())

    def test_a_run_that_did_not_wait_runs_whatever_was_recorded(self):
        passed = self.scratch / "suite-passed"
        passed.write_text(_git(self.repo, "rev-parse", "HEAD^{tree}") + "\n")
        proc, _ = self.start("test", f"echo ran >> {self.order}", "--passed", str(passed))
        self.assertEqual(0, proc.wait(timeout=20))
        self.assertEqual(["ran"], self.order.read_text().split())

    def test_a_failure_is_its_exit(self):
        proc, _ = self.start("test", "exit 3")
        self.assertEqual(3, proc.wait(timeout=20))

    def test_another_tree_does_not_wait(self):
        other = self.scratch / "other"
        _git(self.repo, "worktree", "add", "-q", "--detach", str(other))
        self.holding()
        proc, out = self.start("replay", "echo other-tree", cwd=other)
        self.assertEqual(0, proc.wait(timeout=20), out.read_text())
        self.assertNotIn("already running", out.read_text())

    def test_a_dry_run_holds_nothing(self):
        self.holding()
        proc, out = self.start("replay", "echo printed", env={"MAKEFLAGS": "ns -- PY=x"})
        self.assertEqual(0, proc.wait(timeout=20), out.read_text())
        self.assertNotIn("already running", out.read_text())

    @unittest.skipIf(shutil.which("make") is None, "no make here")
    def test_make_replay_waits_for_a_check_fast_of_its_tree(self):
        shutil.copy(ROOT / "Makefile", self.repo / "Makefile")
        self.holding()
        replay = subprocess.Popen(["make", "-s", "replay", "PY=echo"], cwd=str(self.repo),
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.procs.append(replay)
        time.sleep(1)
        self.assertIsNone(replay.poll(), "make replay ran beside check-fast")
        self.release.touch()
        said, _ = replay.communicate(timeout=20)
        self.assertIn("replay: already running: check-fast pid", said)
        self.assertIn("tools/replay.py --once --sources", said)


class TestTheMakefileTakesTheLock(unittest.TestCase):
    def test_every_heavy_target_runs_through_the_lock(self):
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        for target in HEAVY:
            recipe = re.search(rf"^{re.escape(target)}:[^\n]*\n\t(.*)$", makefile, re.M)
            self.assertIsNotNone(recipe, target)
            self.assertTrue(recipe.group(1).startswith(f"@$(ONE_AT_A_TIME) {target} "), recipe.group(1))

    @unittest.skipIf(shutil.which("make") is None, "no make here")
    def test_make_replay_skips_sources_already_passed_unless_told(self):
        def said(*flags: str) -> str:
            return subprocess.run(["make", "-n", "-s", "replay", *flags], cwd=str(ROOT), capture_output=True,
                                  text=True, timeout=60).stdout

        self.assertIn("tools/replay.py --once --sources", said())
        self.assertNotIn("--once", said("REPLAY_ONCE="))


if __name__ == "__main__":
    unittest.main()
