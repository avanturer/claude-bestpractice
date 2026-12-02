"""What card 0104 cut, and what stays where behaviour changed.

A Stop that proves nothing writes nothing: no «Finished without proof» attempt, no
`unverified.jsonl`, no `unverified-*` board item. A pull request asks what its merge asks of
its tests (`mergecheck.judge`): a green on its head; neither a red record, a review nor the
founder's `+merge`. Repair 0072 clears what the cut pieces left on a founder's machine.
F1's two outcomes are asserted beside the rest of the verdicts: `test_evidence` (no runner, no
command) and `test_evidence_integrity` (a suite longer than the hook).
"""

from __future__ import annotations

import json
import unittest

from helpers import RepoCase

from claude_bestpractice import attempts, board, delivery, evidence, mergecheck, migrate, store

from test_a_merge_lists_only_what_decides_it import MergeCase

REPAIR = "0072-take-out-what-card-0104-cut"


class TestAPullRequestAsksWhatItsMergeAsks(MergeCase):
    """`claude-bp-ship --pr` opens only where `delivery.ready` says nothing."""

    def ready(self) -> list[str]:
        return delivery.ready(self.ctx(), "main")

    def test_no_green_on_its_head_is_said(self):
        said = self.ready()
        self.assertEqual(1, len(said), said)
        self.assertTrue(said[0].startswith(mergecheck.NOT_GREEN_AT_HEAD), said)
        self.assertIn("the commit this pull request opens with", said[0])

    def test_a_green_head_opens_with_no_review_and_no_word(self):
        evidence.record_green(self.ctx(), ["python3", "-c", "pass"])
        board.add_open_item(self.ctx(), item_id="review-s1-1", text="1 review finding(s)",
                            branch="feat/x", session_id="s1", subject_paths=["app.py"])
        store.append_jsonl(store.tier_b(self.ctx(), "unverified.jsonl"),
                           {"branch": "feat/x", "reason": "an older gate's record"})
        self.assertEqual([], self.ready())

    def test_a_red_record_beside_a_green_head_is_not_asked_as_the_merge_does_not(self):
        evidence.record_green(self.ctx(), ["python3", "-c", "pass"])
        evidence.record_red(self.ctx(), ["python3", "-c", "pass"], "1 failed", None,
                            evidence.tree_hash(self.ctx()))
        self.assertEqual([], self.listed(), "precondition: the merge asks nothing here")
        self.assertEqual([], self.ready())


class TestTheRepairClearsWhatTheCutLeft(RepoCase):
    PROOFLESS = "Finished without proof. The suite FAILS on the code as it stands."

    def seed(self) -> None:
        ctx = self.ctx()
        self.committed = attempts.record(ctx, title="an unproven finish, committed",
                                         why=self.PROOFLESS, paths=["db.py"]).path
        self.commit("the founder's history")
        self.loose = attempts.record(ctx, title="an unproven finish, never committed",
                                     why=self.PROOFLESS, paths=["api.py"]).path
        self.note = attempts.record(ctx, title="a session's own note",
                                    why=f"The gate said «{self.PROOFLESS}» and was right.",
                                    paths=["ui.py"]).path
        tree = self.add_worktree("feat-a")
        there = tree / store.TIER_A_DIRNAME / attempts.ATTEMPTS_DIR
        there.mkdir(parents=True, exist_ok=True)
        self.tree_attempt = there / "0099-unverified-finish.md"
        self.tree_attempt.write_text(f"---\ntitle: unverified finish\n---\n{self.PROOFLESS}\n",
                                     encoding="utf-8")
        store.append_jsonl(store.tier_b(ctx, "unverified.jsonl"), {"branch": "main"})
        store.append_jsonl(store.tier_b(ctx, "decision-inbox.jsonl"), {"quote": "use postgres"})
        board.add_open_item(ctx, item_id="unverified-abc", text="UNVERIFIED finish on main",
                            branch="main", session_id="s1")
        board.add_open_item(ctx, item_id="review-s1-1", text="1 review finding(s)",
                            branch="main", session_id="s1")
        self.configure(artifact_globs=["junit.xml"], test_command=["make", "test"])

    def test_it_takes_out_each_piece_and_nothing_else(self):
        self.seed()
        ctx = self.ctx()
        said = migrate._REPAIRS[REPAIR][1](ctx)

        self.assertFalse(self.loose.exists(), "an uncommitted unproven attempt was left")
        self.assertFalse(self.tree_attempt.exists(), "another tree's uncommitted one was left")
        self.assertTrue(self.committed.exists(), "a committed attempt was deleted (#254)")
        self.assertTrue(self.note.exists(), "a note quoting the phrase was taken for the gate's")
        self.assertFalse(store.tier_b(ctx, "unverified.jsonl").exists())
        self.assertFalse(store.tier_b(ctx, "decision-inbox.jsonl").exists())
        ids = [row.get("id") for row in store.read_jsonl(store.tier_b(ctx, board.OPEN_ITEMS_FILE))]
        self.assertEqual(["review-s1-1"], ids)
        config = json.loads((self.repo / ".claude" / "claude-bestpractice" / "config.json")
                            .read_text(encoding="utf-8"))
        self.assertEqual(["junit.xml"], config["artifact_globs"], "the founder's file is not rewritten")
        self.assertEqual(["make", "test"], config["test_command"])
        self.assertIn("2 uncommitted", said)

    def test_a_committed_one_is_kept_and_not_read(self):
        self.seed()
        migrate._REPAIRS[REPAIR][1](self.ctx())
        self.assertEqual(["a session's own note"],
                         [attempt.title for attempt in attempts.load_all(self.ctx())])

    def test_run_again_it_finds_nothing(self):
        self.seed()
        migrate._REPAIRS[REPAIR][1](self.ctx())
        self.assertEqual("", migrate._REPAIRS[REPAIR][1](self.ctx()))

    def test_the_upgrade_runs_it(self):
        self.seed()
        migrate.repair(self.ctx())
        self.assertFalse(store.tier_b(self.ctx(), "unverified.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
