"""Card 0167, review round 3: the line naming the card that now holds what a session wrote is put
on the board by a Stop that may still refuse the turn. A refusing Stop does not say it; the next Stop
that lets the turn end does, once, though it finds nothing left to put on a card itself."""

from __future__ import annotations

import sys

from test_bookkeeping_never_interrupts_a_turn import HERE, SAYS_WROTE, BookkeepingCase


class TestTheLineWaitsForATurnThatEnds(BookkeepingCase):
    def test_a_refused_stop_leaves_the_line_to_the_next_stop_that_lets_the_turn_end(self):
        card = self.holds("the release notes", HERE, "notes/a.md")
        self.a_red_suite()
        self.write("src/b.py", "x = 1\n")

        refused = self.finished()

        self.assertTrue(self.refused(refused), refused.stdout + refused.stderr)
        self.assertIn("src/b.py", self.paths_of(card), refused.stderr)
        self.assertNotIn(SAYS_WROTE, self.shown_to_the_founder(refused))

        self.configure(test_command=[sys.executable, "-c", "pass"])
        allowed = self.stop(stop_hook_active=True)

        self.assertFalse(self.refused(allowed), allowed.stdout + allowed.stderr)
        shown = self.shown_to_the_founder(allowed)
        self.assertIn(card.id, shown, (allowed.stdout, allowed.stderr))
        self.assertIn("src/b.py", shown, (allowed.stdout, allowed.stderr))
        self.assertEqual([], self.told(card.id, "src/b.py"), allowed.stderr)

        again = self.stop(stop_hook_active=True)

        self.assertNotIn(SAYS_WROTE, self.shown_to_the_founder(again), "said twice")


if __name__ == "__main__":
    import unittest

    unittest.main()
