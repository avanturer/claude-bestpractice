"""Card 0183 (#508), what stays: a `+merge` said before a newer blocking verdict was shown does not
take that verdict off the pull request's list (decisions 0052, 0125: the founder's word after it
was shown).

The fix for #508 makes a Stop show a handed-off pull request's newer verdict, and the founder's
word after that Stop take it off. A word sent while the session worked reaches no hook and is
read back from the transcript later, with the moment it was said (`founder.catch_up`,
`accept_merges(at=...)`): read back after the Stop that showed the newer verdict, it must still
not count for it, since the founder said it before anything put that verdict to them.
"""

from __future__ import annotations

import time

from test_a_word_after_the_newer_verdict_counts import NewerVerdictCase

from claude_bestpractice import pullrequest

THREE = "1. src/app.py:1 divides by zero on an empty cart.\n2. Overflows.\n3. Leaks.\n\nVERDICT: 3 blocking"


class TestAWordBeforeTheNewerVerdictWasShownDoesNotCount(NewerVerdictCase):
    def test_a_word_sent_before_a_newer_verdict_on_the_same_diff_does_not_take_it_off(self):
        """Hand-off over "2 blocking"; the founder's `+merge` sent while the session worked; then a
        second reviewer of the same diff came back "3 blocking", and a Stop ran. The merge is
        refused over the newer verdict."""
        self.handed_off_over_a_verdict()
        time.sleep(0.05)
        self.say("+merge")
        time.sleep(0.05)
        self.in_the_background("a2", THREE)
        self.stop()
        said = self.refused()
        self.assertIn("refusing to merge", said, "the fixture: the word covers the merge itself")
        self.assertIn(pullrequest.REVIEW_BLOCKING, said)
        self.assertIn("3 blocking", said)
