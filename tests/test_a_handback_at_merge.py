"""A background review delivered separately from the completion notice (#561)."""

from helpers import a_transcript
from test_a_review_counts_by_the_diff_it_names import BIG, BLOCKING, ReviewCase
from test_a_reviewers_handback import handback
from test_the_agents_a_chat_counts_at_work import notified

from vibecode_bestway import mergecheck, pullrequest


class TestAHandbackAtMerge(ReviewCase):
    def test_a_clean_handback_clears_only_the_diff_it_names(self):
        self.ready({"src/big.py": BIG})
        self.brief("a1")
        notice = notified("toolu_spawn", 100, "a1", result="Report sent separately.")
        clean = handback("a1", self.naming("VERDICT: 0 blocking", self.diff_id()), 101)
        mismatch = {**clean, "origin": {**clean["origin"], "from": "a2"}}
        a_transcript(self.transcript, notice, mismatch, {**clean, "timestamp": None})
        self.assertIn(mergecheck.UNREVIEWED, self.refused())

        a_transcript(self.transcript, notice, clean)
        self.assert_merges()
        self.change("src/big.py", BIG + "more = 1\n")
        self.accept()
        self.assertIn(mergecheck.UNREVIEWED, self.refused())

    def test_a_blocking_handback_holds_even_when_an_older_clean_one_is_heard_late(self):
        self.ready({"src/big.py": BIG})
        self.brief("a1")
        self.brief("a2")
        clean = handback("a1", self.naming("VERDICT: 0 blocking", self.diff_id()), 101)
        blocking = handback("a2", self.naming(BLOCKING, self.diff_id()), 102)
        a_transcript(self.transcript, blocking)
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())
        a_transcript(self.transcript, clean, blocking)
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())
