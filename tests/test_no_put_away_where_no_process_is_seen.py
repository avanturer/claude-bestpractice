"""Card 0219 (#534, decision 0191): where no process can be read (no /proc: Windows, macOS) a tree
someone works in looks empty, so a session start sets off no automatic put-away there."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from helpers import RepoCase, git  # noqa: F401  (RepoCase sets up sys.path for the plugin library)
from test_a_merged_tree_is_salvaged_on_its_own import PutAwayCase

from claude_bestpractice import hostos, worktree

ON_ITS_OWN = "on its own within the hour"


class TestNoPutAwayWhereNoProcessIsSeen(RepoCase):
    def test_a_start_sets_off_nothing_without_proc(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != worktree.PUT_AWAY_OFF_ENV}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(hostos, "has_proc", return_value=False), \
                mock.patch.object(worktree, "_put_away_due", return_value=True) as due:
            self.assertFalse(worktree.put_away_soon(self.ctx()))
        due.assert_not_called()


class TestTheTreeLineSaysWhatGoesOnItsOwn(PutAwayCase):
    """`removable_line` promises the hourly run only where that run is set off at all."""

    def a_merged_tree(self):
        tree = self.in_home("merged-and-quiet")
        (tree / "app.py").write_text("ok = True\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", "the work"], tree)
        self.merge(tree.name)
        self.left_alone(tree)
        return tree

    def test_without_proc_the_trees_wait_for_the_sweep(self) -> None:
        tree = self.a_merged_tree()

        with mock.patch.object(hostos, "has_proc", return_value=False):
            said = worktree.removable_line(self.ctx())

        self.assertIn(tree.name, said, f"precondition: the line names the merged tree: {said!r}")
        self.assertNotIn(ON_ITS_OWN, said)
        self.assertIn("none goes on its own: they wait for the sweep", said)

    def test_with_proc_the_line_promises_the_hourly_run(self) -> None:
        tree = self.a_merged_tree()

        with mock.patch.object(hostos, "has_proc", return_value=True):
            said = worktree.removable_line(self.ctx())

        self.assertIn(tree.name, said, f"precondition: the line names the merged tree: {said!r}")
        self.assertIn(ON_ITS_OWN, said)
        self.assertNotIn("none goes on its own", said)


if __name__ == "__main__":
    unittest.main()
