"""Review of 3.3.0 on `migrate.settle` (card 0243): a long cleanup is said in a short line, the
tree the run stands in stays where it is, and a step that keeps failing is filed and stops."""

from __future__ import annotations

from unittest import mock

from helpers import RepoCase, git

from claude_bestpractice import defects, migrate, store, worktree
from claude_bestpractice.gitctx import resolve


class TestSettle(RepoCase):
    def test_many_databases_left_on_a_server_are_named_three_and_counted(self):
        def finish(_ctx, notes):
            notes.extend(f"the database db{i} stays on the server" for i in range(45))
            return [f"tree{i}" for i in range(45)]

        with mock.patch.object(worktree, "finish_removals", side_effect=finish):
            said = " ".join(migrate.settle(self.ctx()))
        self.assertIn("db2 stays", said)
        self.assertNotIn("db3 stays", said)
        self.assertIn("(+42 more)", said)

    def test_the_tree_the_run_stands_in_is_not_moved(self):
        sibling = self.repo.parent / f"{self.repo.name}-here"
        git(["worktree", "add", "-q", str(sibling), "-b", "feat/here"], self.repo)
        worktree.record(self.ctx(), "here", str(sibling), "feat/here", True, "old-session")
        migrate.settle(resolve(sibling))
        self.assertTrue(sibling.is_dir(), "setup moved the tree it was run in")

    def test_a_step_that_keeps_failing_is_filed_and_given_up_on_the_third_run(self):
        with mock.patch.object(worktree, "finish_removals", side_effect=RuntimeError("boom")), \
                mock.patch.object(defects, "mode", return_value=defects.LOCAL):
            first = " ".join(migrate.settle(self.ctx()))
            self.assertIn("failed (RuntimeError: boom)", first)
            self.assertLess(migrate._ran_at(self.ctx(), migrate.SETTLED), 1)
            self.assertIn("boom", store.tier_b(self.ctx(), defects.DEFECTS_FILE).read_text(encoding="utf-8"))
            migrate.repair(self.ctx())
            migrate.repair(self.ctx())
        self.assertEqual(1, migrate._ran_at(self.ctx(), migrate.SETTLED))
        self.assertEqual([], [line for line in migrate.repair(self.ctx()) if migrate.SETTLED in line])
