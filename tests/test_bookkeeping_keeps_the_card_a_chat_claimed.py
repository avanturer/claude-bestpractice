"""Card 0167, what stays: the one card a chat claimed still takes what it writes.

Card 0167 stops the Stop gate and `plan.note_written` putting a file on the first card a session
holds whatever that card is: a file a waiting card names by its own path is left to it, and a file
no card names goes only on the card held for this tree's branch, else for the trunk. What must not
move with it, and passes before the change as after it:

- the card a chat claimed in the main checkout, on the trunk, before it entered its own tree (#131)
  takes what it writes there, at the finish and at each write;
- the one card held for this tree's branch takes what the session writes;
- a card that is closed, or that names only a folder above the file, takes nothing from that card.
"""

from __future__ import annotations

import time

from helpers import RepoCase, add_origin, git, sid

from claude_bestpractice import plan

from test_gates import GateCase

HERE = "feat/32-cards"
TRUNK = "main"


class KeptCase(GateCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("app.py", "VERSION = 1\n")
        self.commit("a project to work on")
        add_origin(self.repo, self.tmp)
        git(["switch", "-q", "-c", HERE], self.repo)
        self.start()

    def holds(self, title: str, branch: str, *paths: str) -> plan.Task:
        ctx = self.ctx()
        card = plan.add(ctx, title, paths=list(paths), done_when="stated", branch=branch)
        taken, error = plan.claim(ctx, card.id, sid(self.repo, "s1"), branch)
        self.assertIsNotNone(taken, error)
        return card

    def finished(self):
        time.sleep(0.02)
        return self.stop()

    def paths_of(self, card: plan.Task) -> list[str]:
        return list(plan.find(self.ctx(), card.id).paths)


class TestTheOneCardTakesWhatTheSessionWrites(KeptCase):
    def test_a_card_claimed_on_the_trunk_takes_what_the_session_writes_on_its_branch(self):
        card = self.holds("claimed in the main checkout", TRUNK, "notes/a.md")
        self.write("src/b.py", "x = 1\n")

        proc = self.finished()

        self.assertIn("src/b.py", self.paths_of(card), proc.stderr)

    def test_the_card_held_for_this_branch_takes_what_the_session_writes(self):
        card = self.holds("this tree's card", HERE, "notes/a.md")
        self.write("src/b.py", "x = 1\n")

        proc = self.finished()

        self.assertIn("src/b.py", self.paths_of(card), proc.stderr)

    def test_a_waiting_card_naming_only_a_folder_above_the_file_leaves_it_to_the_held_card(self):
        card = self.holds("this tree's card", HERE, "notes/a.md")
        plan.add(self.ctx(), "the whole source tree, some day", paths=["src"], done_when="stated",
                 branch="feat/someday")
        self.write("src/b.py", "x = 1\n")

        proc = self.finished()

        self.assertIn("src/b.py", self.paths_of(card), proc.stderr)

    def test_a_closed_card_naming_the_file_leaves_it_to_the_held_card(self):
        ctx = self.ctx()
        old = plan.add(ctx, "an old card", paths=["src/b.py"], done_when="stated", branch="feat/old")
        plan.claim(ctx, old.id, "another-session", "feat/old")
        closed, error = plan.complete(ctx, old.id, "another-session")
        self.assertIsNotNone(closed, error)
        card = self.holds("this tree's card", HERE, "notes/a.md")
        self.write("src/b.py", "x = 1\n")

        proc = self.finished()

        self.assertIn("src/b.py", self.paths_of(card), proc.stderr)


class TestTheOneCardNotesEachWrite(RepoCase):
    SESSION = "s1-tree"

    def setUp(self) -> None:
        super().setUp()
        add_origin(self.repo, self.tmp)
        git(["switch", "-q", "-c", HERE], self.repo)

    def test_a_card_claimed_on_the_trunk_notes_a_write_on_the_sessions_branch(self):
        ctx = self.ctx()
        card = plan.add(ctx, "claimed in the main checkout", paths=["notes/a.md"],
                        done_when="stated", branch=TRUNK)
        plan.claim(ctx, card.id, self.SESSION, TRUNK)

        plan.note_written(self.ctx(), self.SESSION, ["src/b.py"])

        self.assertIn("src/b.py", plan.find(self.ctx(), card.id).also_wrote)


if __name__ == "__main__":
    import unittest

    unittest.main()
