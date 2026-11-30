"""Issue #283, and what is left of it since decision 0141.

The review flagged a new test carrying `@pytest.mark.skipif(not _db_ok(), reason="требуется
Postgres")` as `skipped-test`, and the merge was refused after the founder's `+merge`. A
condition on the environment is still no skip to the rule; and a review finding no longer holds
a merge at all: the commit reviewer reports, and the merge's list is what decides it.
"""

from __future__ import annotations

from test_pullrequest import TRIGGER, TranscriptCase

from claude_bestpractice import board, evidence, reviewrules

SKIPPED = dict((name, pattern) for name, pattern, _ in reviewrules.CHECKS)["skipped-test"]


class TestAGuardOnTheEnvironmentIsNotASkippedTest(TranscriptCase):
    def test_skipif_with_a_condition_does_not_fire(self):
        self.assertIsNone(SKIPPED.search(
            "import pytest\n\n\n@pytest.mark.skipif(not _db_ok(), reason=\"требуется "
            "Postgres\")\ndef test_scrape():\n    assert True\n"))

    def test_a_condition_that_is_always_true_still_switches_the_test_off(self):
        self.assertIsNotNone(SKIPPED.search(
            "import pytest\n\n\n@pytest.mark.skipif(True, reason=\"flaky\")\n"
            "def test_scrape():\n    assert True\n"))


class TestAFindingDoesNotHoldTheMerge(TranscriptCase):
    MERGE = "gh pr merge 48 --admin --squash"

    def test_a_finding_on_the_board_is_not_on_the_merges_list(self):
        self.write("src/app.py", TRIGGER)
        self.commit("interpolate")
        evidence.record_green(self.ctx(), ["pytest"])
        self.start()
        self.open_a_pr()
        board.add_open_item(self.ctx(), item_id="review-s1-1",
                            text="1 review finding(s): sql-interpolation in src/app.py",
                            branch=self.ctx().branch, session_id="s1",
                            subject_paths=["src/app.py"])
        self.accept()
        proc = self.tool("Bash", {"command": self.MERGE})
        self.assertNotEqual("deny", self.decision(proc), self.reason(proc))
