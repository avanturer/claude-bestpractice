"""Card 0161: `claude-bp status` tells what the last start saved from what it works out now.

Card 0158 moved the trees nobody is in and a session's scratch TODO file out of the start and into
`claude-bp status` (decision 0182), and printed them under the one HOUSEKEEPING heading after the
notices the last start kept. A start before that kept its own copy of both lines. Read after the
upgrade and before the next start, status named the trees twice, and the saved copy still offered
for removal a tree that had taken new work since (review of 0158, criterion 4: true when read).
"""

from __future__ import annotations

import re
import unittest

from test_a_start_reads_no_transcripts_and_no_trees import StartCase, left_alone

from claude_bestpractice import board


def heading_over(said: str, needle: str) -> str:
    """The heading `needle` is printed under in `claude-bp status`: the nearest line above it
    that is not indented. "" where `needle` is not printed."""
    over = ""
    for line in said.splitlines():
        if line.strip() and not line[0].isspace():
            over = line.strip()
        if needle in line:
            return over
    return ""


class StatusCase(StartCase):
    def saved_by_a_start_before_the_upgrade(self, *notes: str) -> None:
        """What a start before card 0158 kept for status: its own notices and its own copies of
        the two lines status now works out (`board.keep_for_status`, as that start called it)."""
        board.keep_for_status(self.ctx(), list(notes))


class TestSavedAndLiveHaveTheirOwnHeadings(StatusCase):
    def test_the_last_starts_notices_and_the_lines_worked_out_now_are_told_apart(self):
        self.a_tree("done-here", merged="merge")
        self.start()
        board.keep_for_status(self.ctx(), ["a note the last start kept"])

        said = self.status()
        saved = heading_over(said, "a note the last start kept")
        live = heading_over(said, "TREES NOBODY IS IN")
        self.assertTrue(saved, f"the saved notice is not printed:\n{said}")
        self.assertTrue(live, f"precondition: the merged tree is named:\n{said}")
        self.assertNotEqual(saved, live, "what the last start saved and what status worked out "
                                         "now are printed under one heading")
        self.assertIn("start", saved.lower(), f"the saved heading does not say who saved it: {saved}")
        self.assertIn("now", live.lower(), f"the live heading does not say it is current: {live}")


class TestASavedCopyOfALiveLineIsNotPrinted(StatusCase):
    def test_a_tree_named_by_the_saved_copy_that_took_new_work_is_not_offered(self):
        tree = self.a_tree("picked-up-again", merged="merge")
        self.start()
        self.saved_by_a_start_before_the_upgrade(
            "a note the last start kept",
            "\nTREES NOBODY IS IN: 1 whose branch is already in the trunk — picked-up-again "
            "(picked-up-again); nothing in them is unmerged, so `claude-bp sweep` removes them "
            "and loses nothing, or one by one `git -C /x worktree remove <path>`.")
        self.new_work(tree, "picked-up-again")
        left_alone(tree)

        said = self.status()
        self.assertIn("a note the last start kept", said, "precondition: the saved notices are read")
        self.assertNotIn("TREES NOBODY IS IN", said,
                         "a saved copy offered for removal a tree holding work the trunk lacks")

    def test_a_saved_scratch_todo_line_is_not_printed_beside_the_live_one(self):
        self.start()
        self.saved_by_a_start_before_the_upgrade(
            "a note the last start kept",
            "1 scratch TODO file(s) tracked outside the work ledger — "
            "`claude-bp-plan adopt --brief docs/TODO-gone.md` to migrate")

        said = self.status()
        self.assertIn("a note the last start kept", said, "precondition: the saved notices are read")
        self.assertNotIn("TODO-gone.md", said, "a saved copy named a scratch TODO file that is gone")


class TestTheHealthLineCountsTheSessionsListed(StatusCase):
    def test_the_live_session_count_is_the_sessions_listed_beside_live_housekeeping(self):
        """Review of 0161: the worked-out lines were held in the name the session list was, and the
        health line counted them instead ("0 live session(s)" under a listed session)."""
        self.a_tree("done-here", merged="merge")
        self.start("s8")
        self.start("s9")

        said = self.status()
        self.assertIn("TREES NOBODY IS IN", said, "precondition: status worked a line out now")
        lines = said.splitlines()
        at = lines.index("SESSIONS")
        listed = []
        for line in lines[at + 1:]:
            if not line.strip() or not line[0].isspace():
                break
            listed.append(line)
        self.assertTrue(listed and "none live" not in listed[0], f"precondition: a session is listed:\n{said}")
        counted = re.search(r"health: (\d+) live session\(s\)", said)
        self.assertIsNotNone(counted, f"no health line:\n{said}")
        self.assertEqual(len(listed), int(counted[1]),
                         f"the health line counts other than the sessions listed:\n{said}")


if __name__ == "__main__":
    unittest.main()
