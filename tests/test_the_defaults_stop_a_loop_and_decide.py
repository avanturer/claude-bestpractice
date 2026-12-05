"""The founder's defaults say when a review loop stops, what "no questions" asks, and to try a merge
before asking for it (card 0212).

Live incidents of 05.12: review loops ran 5-9 rounds after a clean verdict (a plan, a design chat,
the audit session); a session told "no questions" put plain-text questions to the founder anyway;
seven dialogs went to the founder for five merges, each asked before the gate had listed what it
still wanted.
"""

from __future__ import annotations

import unittest

from test_the_defaults_route_each_delegation import the_one


class TestTheDefaultsStopALoopAndDecide(unittest.TestCase):
    def test_a_review_loop_stops_at_the_first_clean_verdict(self):
        rule = the_one("0 blocking", "worth-fixing")
        self.assertIn("card", rule)
        self.assertIn("first", rule)

    def test_no_questions_means_decide_and_report(self):
        rule = the_one("no questions")
        self.assertIn("decide", rule)
        self.assertIn("report", rule)

    def test_the_merge_is_tried_before_the_founder_is_asked_once(self):
        rule = the_one("every blocker")
        self.assertIn("merge", rule)
        self.assertIn("once", rule)


if __name__ == "__main__":
    unittest.main()
