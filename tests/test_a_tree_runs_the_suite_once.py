"""A tree runs the suite once: the push after a green `make check` does not pay for it again (card 0138).

Measured 04.12: the v2.29.5 push started 16 s after a green `make check` on the same HEAD and
ran the suite again for ten minutes. A whole-suite run that passes on a tree with nothing
uncommitted writes `HEAD^{tree}` to `suite-passed` in the git common dir, and check-fast's
suite (what the pre-push hook runs) skips a tree written there. Driven through make on a
throwaway clone, with a stub for the interpreter and for `uv` and `claude`, so what ran is
read off the stub's log and nothing real runs.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401  (puts the plugin's library on the path)

from claude_bestpractice.hostos import remove_tree

ROOT = Path(__file__).resolve().parent.parent

# Logs how it was called, and fails when told to. With MOVE set, the run commits a change to the
# tree it is running on, as a session committing while a long suite runs does.
STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> "$STUB_LOG"
if [ -n "$STUB_MOVE" ]; then
    echo moved >> app.py
    git -c user.email=t@t -c user.name=t commit -qam "landed during the run"
fi
exit "${STUB_EXIT:-0}"
"""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t",
                           *args], check=True, capture_output=True, text=True).stdout


class TestATreeRunsTheSuiteOnce(unittest.TestCase):
    def setUp(self) -> None:
        if shutil.which("make") is None or os.name == "nt":
            self.skipTest("make and a POSIX shell")
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.repo)
        shutil.copy(ROOT / "Makefile", self.repo / "Makefile")
        # The heavy targets run under the lock of one heavy check a tree (card 0185), committed
        # with the Makefile as in this repository.
        (self.repo / "tools").mkdir()
        shutil.copy(ROOT / "tools" / "one_at_a_time.py", self.repo / "tools" / "one_at_a_time.py")
        (self.repo / "app.py").write_text("x = 1\n")
        _git(self.repo, "init", "-q", "-b", "main")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-qm", "base")
        _git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.bin = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.bin)
        for name in ("py", "uv", "claude"):
            (self.bin / name).write_text(STUB)
            (self.bin / name).chmod(0o755)
        self.log = self.bin / "log"
        self.log.write_text("")

    def make(self, target: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["make", "-s", target, f"PY={self.bin / 'py'}"], cwd=self.repo, capture_output=True,
            text=True, env={**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                            "STUB_LOG": str(self.log), **env})

    def suite_runs(self) -> int:
        """How many times the suite itself was started: unittest by `make test`, the sharded
        runner by check-fast (through uv, or the interpreter where there is none)."""
        return sum(1 for line in self.log.read_text().splitlines()
                   if "unittest discover" in line or "tools/run_tests.py" in line)

    def test_a_push_after_a_green_make_check_does_not_run_the_suite_again(self):
        self.assertEqual(0, self.make("check").returncode)
        self.assertEqual(1, self.suite_runs(), "precondition: make check ran the suite")

        fast = self.make("check-fast")

        self.assertEqual(0, fast.returncode, fast.stdout + fast.stderr)
        self.assertEqual(1, self.suite_runs(), fast.stdout)
        self.assertIn("already passed on this tree", fast.stdout)

    def test_check_fasts_suite_runs_once_per_tree(self):
        self.assertEqual(0, self.make("test-release-python").returncode)
        again = self.make("test-release-python")
        self.assertEqual(0, again.returncode)
        self.assertEqual(1, self.suite_runs(), again.stdout)

    def test_another_tree_runs_it_again(self):
        self.make("test-release-python")
        (self.repo / "app.py").write_text("x = 2\n")
        _git(self.repo, "commit", "-qam", "change")
        self.make("test-release-python")
        self.assertEqual(2, self.suite_runs())

    def test_a_failed_run_covers_nothing(self):
        self.assertNotEqual(0, self.make("test-release-python", STUB_EXIT="1").returncode)
        self.assertEqual(0, self.make("test-release-python").returncode)
        self.assertEqual(2, self.suite_runs())

    def test_uncommitted_work_is_neither_recorded_nor_skipped(self):
        (self.repo / "app.py").write_text("x = 'not committed'\n")
        self.make("test-release-python")
        self.make("test-release-python")
        self.assertEqual(2, self.suite_runs())

    def test_an_untracked_file_is_uncommitted_work(self):
        (self.repo / "new_module.py").write_text("y = 1\n")
        self.make("test-release-python")
        self.make("test-release-python")
        self.assertEqual(2, self.suite_runs())

    def test_a_tree_that_moved_during_the_run_is_not_recorded(self):
        """Neither the tree it started on nor the one it ended on: what it ran is unknown."""
        started = _git(self.repo, "rev-parse", "HEAD").strip()
        self.make("test-release-python", STUB_MOVE="1")
        self.make("test-release-python")
        _git(self.repo, "reset", "-q", "--hard", started)
        self.make("test-release-python")
        self.assertEqual(3, self.suite_runs())

    def test_make_test_always_runs(self):
        """`make test` is the gate: it records a pass and never skips one."""
        self.make("test")
        self.make("test")
        self.assertEqual(2, self.suite_runs())


if __name__ == "__main__":
    unittest.main()
