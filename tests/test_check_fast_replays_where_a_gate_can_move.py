"""check-fast replays the machine's calls only where an answer could have moved (card 0100).

The replay reads every transcript on the machine, minutes that grow with them. `replay-if-gates`
runs it where pre-tool, the library or the replay itself differs from origin/main, and skips it
where only tests, docs or CI changed. Driven through make on a throwaway clone, with `PY=echo`
standing in for the interpreter so the replay is seen being called and never runs.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401  (puts the plugin's library on the path)

from claude_bestpractice import hostos

ROOT = Path(__file__).resolve().parent.parent


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


class TestReplayIfGates(unittest.TestCase):
    def setUp(self) -> None:
        if shutil.which("make") is None:
            self.skipTest("no make")
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(hostos.remove_tree, self.repo)
        shutil.copy(ROOT / "Makefile", self.repo / "Makefile")
        for rel in ("plugin/bin/pre-tool", "plugin/lib/claude_bestpractice/hostos.py",
                    "tests/test_x.py", "README.md"):
            (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / rel).write_text("x\n")
        _git(self.repo, "init", "-q", "-b", "main")
        _git(self.repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
        _git(self.repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
        _git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")

    def _target(self) -> str:
        out = subprocess.run(["make", "-s", "replay-if-gates", "PY=echo"], cwd=self.repo,
                             capture_output=True, text=True, check=True)
        return out.stdout

    def test_nothing_changed_skips(self) -> None:
        self.assertIn("skipped", self._target())

    def test_tests_and_docs_alone_skip(self) -> None:
        (self.repo / "tests/test_x.py").write_text("y\n")
        (self.repo / "README.md").write_text("y\n")
        self.assertIn("skipped", self._target())

    def test_any_library_module_replays(self) -> None:
        # hostos is no parser, yet guarded_state_named resolves every path through it.
        (self.repo / "plugin/lib/claude_bestpractice/hostos.py").write_text("y\n")
        self.assertIn("tools/replay.py", self._target())

    def test_pre_tool_replays(self) -> None:
        (self.repo / "plugin/bin/pre-tool").write_text("y\n")
        self.assertIn("tools/replay.py", self._target())

    def test_check_fast_takes_the_conditional_replay(self) -> None:
        # check-fast runs its steps under the lock of one heavy check a tree (card 0185).
        line = next(l for l in (ROOT / "Makefile").read_text().splitlines()
                    if l.startswith("check-fast-steps:"))
        self.assertIn("replay-if-gates", line.split())
        self.assertNotIn("replay", line.split())


if __name__ == "__main__":
    unittest.main()
