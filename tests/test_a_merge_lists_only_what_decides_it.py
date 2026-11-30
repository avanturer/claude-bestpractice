"""A merge's list holds what decides it, and nothing else (decision 0144).

Measured over thirty days, the merge check and the Stop's hand-off stood in front of 50 merges and
were right 3 times: a migration that loses data, a reviewer's block on a 5,311-line payments diff,
and CI files changed. Wrong were a red record of another tree older than the head's own green, an
UNVERIFIED finish the founder's word already decided, a run stopped by their message, a review
finding of a fixture, and GitHub's checks. What stays: the founder's word covering the diff, the
suite passing on the commit the merge takes, `+migration` for a migration that loses data, an
`independent-reviewer` past 100 lines of logic or on a risky path, and the files that decide green.
"""

from __future__ import annotations

import time
import unittest

from helpers import RepoCase, git

from claude_bestpractice import board, delivery, evidence, mergecheck, pullrequest, store


class MergeCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.configure(test_command=["python3", "-c", "pass"])
        self.write("app.py", "x = 0\n")
        self.commit("the trunk")
        git(["switch", "-qc", "feat/x"], self.repo)
        self.write("app.py", "x = 1\n")
        self.commit("the change")

    def listed(self) -> list[str]:
        return pullrequest.blockers(self.ctx(), "main", "feat/x")


class TestTheSuiteOnTheHeadDecidesGreen(MergeCase):
    def test_never_run_is_the_one_item(self):
        listed = self.listed()
        self.assertEqual(1, len(listed), listed)
        self.assertTrue(listed[0].startswith(mergecheck.NOT_GREEN_AT_HEAD), listed)
        self.assertTrue(pullrequest.the_sessions_to_clear(listed))

    def test_a_red_record_older_than_the_heads_green_is_no_blocker(self):
        evidence.record_red(self.ctx(), ["python3", "-c", "pass"], "1 failed")
        time.sleep(0.01)
        evidence.record_green(self.ctx(), ["pytest"])
        self.assertEqual([], self.listed())

    def test_an_unverified_finish_is_not_listed(self):
        evidence.record_green(self.ctx(), ["pytest"])
        store.append_jsonl(store.tier_b(self.ctx(), "unverified.jsonl"),
                           {"branch": "feat/x", "head": self.ctx().head, "reason": "x",
                            "recorded_at": time.time()})
        self.assertTrue(delivery.unverified_on(self.ctx(), "feat/x"), "precondition")
        self.assertEqual([], self.listed())

    def test_a_review_finding_is_not_listed(self):
        evidence.record_green(self.ctx(), ["pytest"])
        board.add_open_item(self.ctx(), item_id="review-s1-1",
                            text="1 review finding(s): debug-leftover in app.py",
                            branch="feat/x", session_id="s1", subject_paths=["app.py"])
        self.assertEqual([], self.listed())


class TestWhatTheFounderDecidesStays(MergeCase):
    def test_a_ci_file_is_listed(self):
        evidence.record_green(self.ctx(), ["pytest"])
        self.write("Makefile", "check:\n\ttrue\n")
        self.commit("the gate itself")
        evidence.record_green(self.ctx(), ["pytest"])
        self.assertTrue(any(item.startswith(pullrequest.DECIDES_GREEN) for item in self.listed()))

    def test_a_migration_that_loses_data_is_listed(self):
        self.write("migrations/0002_drop.sql", "DROP TABLE audit_log;\n")
        self.commit("drop it")
        evidence.record_green(self.ctx(), ["pytest"])
        self.assertTrue(any(item.startswith(mergecheck.DESTRUCTIVE) for item in self.listed()))


class TestNothingElseIsAsked(unittest.TestCase):
    def test_github_the_base_and_the_notes_are_gone(self):
        for name in ("_github", "_behind", "_note_the_checks", "standing", "GITHUB_MOVED",
                     "BEHIND", "DATA_NOTED", "NO_LOCAL_COMMAND"):
            self.assertFalse(hasattr(mergecheck, name), name)
        self.assertFalse(hasattr(mergecheck.Judged(), "notes"))
        self.assertFalse(hasattr(pullrequest, "FINISH_ACCEPTED"))


if __name__ == "__main__":
    unittest.main()
