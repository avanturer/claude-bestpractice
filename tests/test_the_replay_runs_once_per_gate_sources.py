"""The replay runs once for the gate sources it judges: a later run over the same ones is skipped (card 0138).

In the v2.29.6 push `replay-if-gates` alone ran about ten minutes, over gate sources the
release's own `make replay` had passed minutes before. Its answer is decided by what it reads:
the gate sources here and in `--against`, and the days of transcripts. A pass is remembered by
those, by content and never by time, and `--once` skips a run over a set already passed. Driven
on a throwaway clone with stub gates, one transcript holding one call.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401  (puts the plugin's library on the path)

from claude_bestpractice.hostos import remove_tree

SOURCES = ["plugin/bin/pre-tool", "plugin/lib/claude_bestpractice", "tools/replay.py",
           "tools/replay-accepted.json"]
ROOT = Path(__file__).resolve().parent.parent


def _gate(refuses: bool) -> str:
    return f"def guarded_state_named(line, here, tier_b):\n    return {refuses}\n"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                   check=True, capture_output=True)


def clone_with_gates(test: unittest.TestCase, gate: str) -> Path:
    """A throwaway clone holding this replay, `gate` as its pre-tool and a `redact` that finds
    nothing, committed, with origin/main at that commit; removed when `test` ends."""
    repo = Path(tempfile.mkdtemp())
    test.addCleanup(remove_tree, repo)
    (repo / "tools").mkdir()
    (repo / "tools" / "replay.py").write_text((ROOT / "tools" / "replay.py").read_text())
    (repo / "tools" / "replay-accepted.json").write_text("{}\n")
    lib = repo / "plugin" / "lib" / "claude_bestpractice"
    lib.mkdir(parents=True)
    (lib / "__init__.py").write_text("")
    (lib / "redact.py").write_text("def find(text, path=None):\n    return []\n\n\n"
                                   "def scrub(text):\n    return text\n")
    (repo / "plugin" / "bin").mkdir()
    (repo / "plugin" / "bin" / "pre-tool").write_text(gate)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    return repo


class TestTheReplayRunsOncePerGateSources(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = clone_with_gates(self, _gate(False))
        self.config = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.config)
        transcript = self.config / "projects" / "p" / "s.jsonl"
        transcript.parent.mkdir(parents=True)
        call = {"cwd": str(self.repo), "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}}
        transcript.write_text(json.dumps(call) + "\n")

    def replay(self, *flags: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "tools/replay.py", *flags, "--sources", *SOURCES], cwd=self.repo,
            capture_output=True, text=True, env={**os.environ, "CLAUDE_CONFIG_DIR": str(self.config)})

    def commit_gate(self, refuses: bool) -> None:
        (self.repo / "plugin" / "bin" / "pre-tool").write_text(_gate(refuses) + "# changed\n")
        _git(self.repo, "commit", "-qam", "the gate changes")

    def ran(self, done: subprocess.CompletedProcess) -> bool:
        return "distinct calls" in done.stdout

    def test_a_pass_is_not_replayed_over_the_same_sources(self):
        first = self.replay("--once")
        self.assertEqual(0, first.returncode, first.stdout + first.stderr)
        self.assertTrue(self.ran(first), first.stdout)

        again = self.replay("--once")

        self.assertEqual(0, again.returncode, again.stdout + again.stderr)
        self.assertFalse(self.ran(again), again.stdout)
        self.assertIn("skipped", again.stdout)

    def test_a_whole_replay_is_remembered_too(self):
        """`make replay` in the release, then the push's `replay-if-gates` over the same sources."""
        self.assertTrue(self.ran(self.replay()))
        self.assertFalse(self.ran(self.replay("--once")))

    def test_without_once_it_always_runs(self):
        self.replay("--once")
        self.assertTrue(self.ran(self.replay()))

    def test_a_changed_gate_runs_again(self):
        self.replay("--once")
        self.commit_gate(False)
        self.assertTrue(self.ran(self.replay("--once")))

    def test_a_moved_trunk_runs_again(self):
        self.replay("--once")
        self.commit_gate(False)
        _git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.assertTrue(self.ran(self.replay("--once")))

    def test_uncommitted_sources_are_neither_remembered_nor_skipped(self):
        (self.repo / "plugin" / "bin" / "pre-tool").write_text(_gate(False) + "# not committed\n")
        self.replay("--once")
        self.assertTrue(self.ran(self.replay("--once")))

    def test_a_failed_replay_is_not_remembered(self):
        self.commit_gate(True)
        failed = self.replay("--once")
        self.assertEqual(1, failed.returncode, failed.stdout + failed.stderr)
        self.assertTrue(self.ran(self.replay("--once")))


if __name__ == "__main__":
    unittest.main()
