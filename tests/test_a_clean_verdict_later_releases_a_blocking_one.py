"""A clean verdict on a later commit releases an earlier blocking one (card 0208).

Seen live: "3 blocking" held after clean verdicts on the fix, until a whole new review. A blocking
verdict B stops holding once a clean verdict C naming its diff was heard after it, on B's head or a
commit that takes it, and on the merging head or a commit the merge takes. New code after C is
still asked for on the full path (`_route`), so nothing goes unreviewed.
"""

from __future__ import annotations

import time

from test_a_review_counts_by_the_diff_it_names import BIG, BLOCKING, ReviewCase

from claude_bestpractice import mergecheck, pullrequest

CLEAN = "Fixed.\nVERDICT: 0 blocking"


class TestACleanVerdictLaterReleasesABlockingOne(ReviewCase):
    def test_a_clean_verdict_on_the_fix_still_counts_after_one_more_commit(self):
        self.ready()
        self.came_back(BLOCKING, "a1")
        self.change("src/app.py", "x = 2\n")
        self.accept()
        self.came_back(CLEAN, "a2")
        self.change("src/app.py", "x = 3\n")
        self.accept()
        self.assert_merges()

    def test_on_the_full_path_what_changed_since_is_still_asked_for(self):
        self.ready({"src/big.py": BIG})
        self.came_back(BLOCKING, "a1")
        self.change("src/big.py", BIG + "fix_one = 1\n")
        self.accept()
        self.came_back(CLEAN, "a2")
        reviewed = self.ctx().head
        self.change("src/big.py", BIG + "fix_one = 1\nmore = 2\n")
        self.accept()
        said = self.refused()
        self.assertNotIn(pullrequest.REVIEW_BLOCKING, said)
        self.assertIn(mergecheck.UNREVIEWED, said)
        self.assertIn(f"read {reviewed[:8]}", said)

    def test_a_clean_verdict_heard_before_a_late_blocking_one_releases_nothing(self):
        self.ready()
        self.brief("a1")
        earlier = self.diff_id()
        self.change("src/app.py", "x = 2\n")
        self.accept()
        self.came_back(CLEAN, "a2")
        self.change("src/app.py", "x = 3\n")
        self.accept()
        late = BLOCKING.replace("VERDICT: 2 blocking", "VERDICT: 2 blocking on " + earlier)
        mergecheck.heard_a_review(self.ctx(), "a1", late, time.time() + 5)
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())

    def test_a_clean_verdict_heard_before_a_blocking_one_on_the_same_commit_releases_nothing(self):
        self.ready()
        self.came_back(CLEAN, "a1")
        self.came_back(BLOCKING, "a2")
        self.change("src/app.py", "x = 2\n")
        self.accept()
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())
