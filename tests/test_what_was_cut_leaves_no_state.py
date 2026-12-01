"""What card 0105 cut leaves nothing behind it (stabilization D6, E1, E2, E4).

Each piece the plugin no longer has kept state in the founder's clone: a repair takes it away,
once, so an upgrade on top of the old version leaves no file nothing reads.
"""

from __future__ import annotations

from helpers import RepoCase

from claude_bestpractice import board, migrate, store


class TestTheCommitReviewLeavesNothing(RepoCase):
    def test_its_reports_raised_findings_and_board_items_go(self):
        ctx = self.ctx()
        reports = store.tier_a(ctx, "reviews")
        reports.mkdir(parents=True)
        (reports / "20261130-1200.md").write_text("# review\n")
        raised = store.tier_b(ctx, "review-raised.json")
        raised.parent.mkdir(parents=True, exist_ok=True)
        raised.write_text("{}")
        board.add_open_item(ctx, item_id="review-s1-1", text="1 review finding(s): x in a.py",
                            branch=ctx.branch, session_id="s1", subject_paths=["a.py"])
        board.add_open_item(ctx, item_id="keep-1", text="something else", branch=ctx.branch,
                            session_id="s1", subject_paths=["a.py"])
        said = migrate._let_go_of_the_commit_review(ctx)
        self.assertIn("commit review is gone", said)
        self.assertFalse(reports.exists())
        self.assertFalse(raised.exists())
        left = {item["id"] for item in board.open_items(ctx, with_provenance=False, limit=None)}
        self.assertEqual({"keep-1"}, left)
        self.assertEqual("", migrate._let_go_of_the_commit_review(ctx))

    def test_it_is_a_repair(self):
        self.assertIn("0072-let-go-of-the-commit-review", migrate._REPAIRS)
