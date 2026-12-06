"""Card 0219, the main session's word on design doubt D3: a merged tree in the worktree home that
loses NOTHING on removal (no ignored file only it holds) goes through the same run that puts away a
tree kept for its own ignored files, under the same guards: its branch in the trunk, nobody in it,
two quiet hours, no process a session started, not locked, under `.claude/worktrees/`, and
`remove_finished_trees` on. No salvage entry is made for it: nothing of it is moved.

Synthetic fixtures only: throwaway repositories and the suite's sandbox HOME.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import unittest
from pathlib import Path

from helpers import git, session_record_for
from test_a_merged_tree_is_salvaged_on_its_own import PutAwayCase

from claude_bestpractice import sessions, worktree
from claude_bestpractice.gitctx import resolve


class LosesNothingCase(PutAwayCase):
    def clean_tree(self, name: str = "agent-clean", home: bool = True, merged: bool = True,
                   squash: bool = True) -> Path:
        """fuddy's tree without its CI logs: what is left is a copy of the main checkout's `.env`
        and a bytecode cache, neither of which the removal loses."""
        tree = self.finished_tree(name, squash=squash, home=home, merged=merged)
        shutil.rmtree(tree / "backend" / "logs")
        self.left_alone(tree)
        return tree

    def assert_named_as_losing_nothing(self, tree: Path, branch: str) -> None:
        named = {(Path(path).name, on, said) for path, on, said in worktree.needs_a_decision(self.ctx())}
        self.assertIn((tree.name, branch, ""), named, f"precondition: a tree that loses nothing: {named}")

    def assert_stays(self, tree: Path) -> None:
        self.assertTrue(tree.is_dir(), f"{tree.name} was removed")
        self.assertIn(tree.name, git(["worktree", "list", "--porcelain"], self.repo))
        self.assertFalse(self.salvage.exists() and any(self.salvage.iterdir()),
                         "a salvage entry was made")

    def branches(self) -> str:
        return git(["branch", "--format=%(refname:short)"], self.repo)


class TestATreeThatLosesNothingGoesToo(LosesNothingCase):
    def test_a_merged_tree_that_loses_nothing_goes_with_its_branch_and_no_entry(self):
        trees = [self.clean_tree("agent-c1", squash=True), self.clean_tree("agent-c2", squash=False)]
        for tree in trees:
            self.assert_named_as_losing_nothing(tree, tree.name)

        went = worktree.put_away_merged(self.ctx())

        for tree in trees:
            self.assertFalse(tree.exists(), f"{tree.name} still stands")
            self.assertNotIn(tree.name, git(["worktree", "list", "--porcelain"], self.repo))
            self.assertNotIn(tree.name, self.branches())
        self.assertEqual({str(tree) for tree in trees}, {path for path, _entry, _moved in went})
        self.assertTrue(all(entry is None and moved == [] for _path, entry, moved in went))
        self.assertFalse(self.salvage.exists() and any(self.salvage.iterdir()),
                         "nothing was moved, so no entry is made")

    def test_it_goes_beside_a_tree_whose_ignored_files_are_salvaged(self):
        clean = self.clean_tree("agent-clean")
        kept_for_logs = self.finished_tree("agent-logs")

        worktree.put_away_merged(self.ctx())

        self.assertFalse(clean.exists())
        self.assert_salvaged(kept_for_logs)
        self.assertEqual(["agent-logs"], [entry.name.rsplit("-", 2)[0] for entry in self.salvage.iterdir()])


class TestTheSameGuardsKeepIt(LosesNothingCase):
    def test_remove_finished_trees_false_keeps_it(self):
        tree = self.clean_tree()
        self.configure(remove_finished_trees=False)

        worktree.put_away_merged(self.ctx())

        self.assert_stays(tree)
        self.assertIn(tree.name, self.branches())

    def test_a_branch_with_work_the_trunk_lacks_keeps_it(self):
        tree = self.clean_tree("not-merged", merged=False)

        worktree.put_away_merged(self.ctx())

        self.assert_stays(tree)
        self.assertIn("not-merged", self.branches())

    def test_a_detached_head_keeps_it(self):
        tree = self.clean_tree("was-a-branch")
        git(["checkout", "-q", "--detach"], tree)
        self.left_alone(tree)

        worktree.put_away_merged(self.ctx())

        self.assert_stays(tree)

    def test_a_tree_touched_in_the_last_two_hours_stays(self):
        tree = self.clean_tree("just-used")
        os.utime(tree)

        worktree.put_away_merged(self.ctx())

        self.assert_stays(tree)

    def test_a_tree_a_live_session_is_in_stays(self):
        tree = self.clean_tree("someone-is-here")
        sessions.register(self.ctx(), session_record_for(resolve(tree), "s2", os.getpid()))

        worktree.put_away_merged(self.ctx())

        self.assert_stays(tree)

    @unittest.skipUnless(Path("/proc/self/cwd").exists(), "reads which processes run in a tree off /proc")
    def test_a_tree_a_sessions_command_runs_in_stays(self):
        tree = self.clean_tree("a-server-runs-here")
        a_session = dict(os.environ, CLAUDE_CODE_SESSION_ID="S", CLAUDE_CODE_CHILD_SESSION="1",
                         CLAUDECODE="1")
        server = subprocess.Popen(["sleep", "300"], cwd=str(tree), env=a_session)
        self.addCleanup(server.wait)
        self.addCleanup(server.kill)
        # Until the child has exec'd `sleep`, /proc still shows the Python that forked it.
        cmdline = Path("/proc") / str(server.pid) / "cmdline"
        for _ in range(1000):
            if cmdline.read_bytes().startswith(b"sleep"):
                break
            time.sleep(0.01)

        worktree.put_away_merged(self.ctx())

        self.assert_stays(tree)
        self.assertIsNone(server.poll(), "the command a session started was ended")

    def test_a_locked_tree_stays(self):
        tree = self.clean_tree("agent-running")
        git(["worktree", "lock", "--reason", "claude agent agent-a1b2", str(tree)], self.repo)

        worktree.put_away_merged(self.ctx())

        self.assert_stays(tree)

    def test_a_tree_outside_the_worktree_home_stays(self):
        tree = self.clean_tree("by-hand", home=False)
        self.assert_named_as_losing_nothing(tree, tree.name)

        worktree.put_away_merged(self.ctx())

        self.assert_stays(tree)

    def test_an_untracked_file_keeps_it(self):
        tree = self.clean_tree("left-a-note")
        (tree / "notes.txt").write_text("not ignored, not committed\n", encoding="utf-8")
        self.left_alone(tree)

        worktree.put_away_merged(self.ctx())

        self.assert_stays(tree)
        self.assertTrue((tree / "notes.txt").is_file())


if __name__ == "__main__":
    unittest.main()
