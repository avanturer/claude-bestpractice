"""Card 0167, review: the line naming the card that now holds what the session wrote is kept past
a Stop that ends by telling the session to make a merge the founder's word covers (#381, #382), and
shown at the next Stop that lets the turn end, once.

The line is saved by a Stop refused over a sibling's unanswered question; the Stop that then says
the merge to make must write it back; the Stop after shows it."""

from __future__ import annotations

from helpers import sid

from claude_bestpractice import inbox, plan

from test_a_merge_waiting_on_a_run import WaitingCase
from test_bookkeeping_never_interrupts_a_turn import SAYS_WROTE, BookkeepingCase

shown_to_the_founder = BookkeepingCase.shown_to_the_founder
# Committed by the session, named by no card: the Stop puts it on the card the session holds.
NAMED_BY_NO_CARD = "src/helper.py"


class TestTheLineWaitsPastTheMergeToMake(WaitingCase):
    def test_the_line_is_shown_at_the_stop_after_the_merge_is_said(self):
        # `TestTheStopGateWakesTheSessionToMerge.suite_that_passes`, and a file no card names.
        self.start()
        self.write("tests/test_ok.py", "def test_ok():\n    assert True\n")
        self.write(NAMED_BY_NO_CARD, "HELP = 1\n")
        self.commit("a test and a helper")
        card = self.claim_a_task("s1", "src/app.py", "tests/test_ok.py")
        me = sid(self.repo, "s1")
        key = inbox.ask(self.ctx(), me, "which branch is the release on?", sender="s2-elsewhere")
        self.assertTrue(key)

        refused = self.stop()

        self.assertEqual(2, refused.returncode, refused.stdout + refused.stderr)
        self.assertIn(NAMED_BY_NO_CARD, plan.find(self.ctx(), card.id).paths, refused.stderr)
        self.assertNotIn(SAYS_WROTE, shown_to_the_founder(refused) + refused.stderr)
        self.assertTrue(inbox.answer(self.ctx(), me, key, "release/v1"))
        self.refused_for_want_of_a_run()

        told = self.stop()

        self.assertEqual(2, told.returncode, told.stdout + told.stderr)
        self.assertIn(f"gh pr merge {self.PR_NUMBER}", told.stderr)
        self.assertNotIn(SAYS_WROTE, shown_to_the_founder(told) + told.stderr)

        ended = self.stop()

        self.assertNotEqual(2, ended.returncode, ended.stdout + ended.stderr)
        shown = shown_to_the_founder(ended)
        self.assertIn(card.id, shown, (ended.stdout, ended.stderr))
        self.assertIn(NAMED_BY_NO_CARD, shown, (ended.stdout, ended.stderr))
        self.assertNotIn(SAYS_WROTE, shown_to_the_founder(self.stop()), "said twice")


if __name__ == "__main__":
    import unittest

    unittest.main()
