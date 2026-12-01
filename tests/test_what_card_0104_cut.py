"""What card 0104 cut, and what stays where behaviour changed.

A Stop that proves nothing writes nothing: no committed «Finished without proof» attempt, no
`unverified.jsonl`, no `unverified-*` board item. A pull request asks what its merge asks of
its tests (`mergecheck.judge`): no red record, and a green on its head; neither a review nor
the founder's `+merge`. Repair 0072 clears what the cut pieces left on a founder's machine.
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

    def test_a_red_record_of_the_branch_is_said(self):
        evidence.record_green(self.ctx(), ["python3", "-c", "pass"])
        evidence.record_red(self.ctx(), ["python3", "-c", "pass"], "1 failed", None,
                            evidence.tree_hash(self.ctx()))
        self.assertTrue(self.ready(), "a red record did not keep the pull request back")


class TestTheRepairClearsWhatTheCutLeft(RepoCase):
    PROOFLESS = "Finished without proof. The suite FAILS on the code as it stands."

    def seed(self) -> None:
        ctx = self.ctx()
        attempts.record(ctx, title="unverified finish", why=self.PROOFLESS, paths=["db.py"])
        attempts.record(ctx, title="a session's own note", why="kept as the session wrote it",
                        paths=["db.py"])
        tree = self.add_worktree("feat-a")
        there = tree / store.TIER_A_DIRNAME / attempts.ATTEMPTS_DIR
        there.mkdir(parents=True, exist_ok=True)
        (there / "0099-unverified-finish.md").write_text(f"---\n---\n{self.PROOFLESS}\n",
                                                         encoding="utf-8")
        self.tree_attempt = there / "0099-unverified-finish.md"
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

        notes = [path.read_text(encoding="utf-8") for path in attempts.attempts_dir(ctx).glob("*.md")]
        self.assertEqual(1, len(notes), notes)
        self.assertIn("kept as the session wrote it", notes[0])
        self.assertFalse(self.tree_attempt.exists(), "another tree's attempt was left")
        self.assertFalse(store.tier_b(ctx, "unverified.jsonl").exists())
        self.assertFalse(store.tier_b(ctx, "decision-inbox.jsonl").exists())
        ids = [row.get("id") for row in store.read_jsonl(store.tier_b(ctx, board.OPEN_ITEMS_FILE))]
        self.assertEqual(["review-s1-1"], ids)
        config = json.loads((self.repo / ".claude" / "claude-bestpractice" / "config.json")
                            .read_text(encoding="utf-8"))
        self.assertNotIn("artifact_globs", config)
        self.assertEqual(["make", "test"], config["test_command"])
        self.assertIn("commit their deletion", said)

    def test_run_again_it_finds_nothing(self):
        self.seed()
        migrate._REPAIRS[REPAIR][1](self.ctx())
        self.assertEqual("", migrate._REPAIRS[REPAIR][1](self.ctx()))

    def test_the_upgrade_runs_it(self):
        self.seed()
        migrate.repair(self.ctx())
        self.assertFalse(store.tier_b(self.ctx(), "unverified.jsonl").exists())

    def test_the_repairs_it_replaces_are_gone(self):
        for retired in ("0008-", "0010-", "0039-", "0045-"):
            self.assertEqual([], [key for key in migrate._REPAIRS if key.startswith(retired)])


if __name__ == "__main__":
    unittest.main()
