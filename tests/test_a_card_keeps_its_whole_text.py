"""Card 0206: a card keeps its whole title and done-when; a view shortens at a word boundary.

Implementers of cards 0189, 0191 and 0192 read a DONE WHEN cut mid-word ("db/pos", "still running
ther"), and a design chat's card title was cut mid-word at every SessionStart: `plan._render`
cut both at `MAX_TITLE_CHARS` before writing the card, so the rest was gone, and every view cut
again with a bare `[:80]`.
"""
from __future__ import annotations

import subprocess
import sys

from helpers import BIN, RepoCase

from claude_bestpractice import board, migrate, plan, sessions

TITLE = ("Card text truncated mid-word where implementers found the DONE WHEN cut off through the "
         "same driver path worktree and still running there while the design chat repeated it at "
         "every SessionStart again")
DONE_WHEN = ("a long title and its done-when are stored whole in the card file and are read back "
             "whole by show while every view shortens them at a word boundary with an ellipsis "
             "and never inside a word")


class WholeTextCase(RepoCase):
    def setUp(self):
        super().setUp()
        # The fixture proves something only where an old cut fell inside a word.
        for text, widths in ((TITLE, (70, 80, 90, plan.MAX_TITLE_CHARS)),
                             (DONE_WHEN, (plan.MAX_TITLE_CHARS, board.HELD_DONE_WHEN_CHARS))):
            for n in widths:
                self.assertTrue(text[n - 1] != " " and text[n] != " ", (n, text[:n]))

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "claude-bp-plan"), *args],
                              capture_output=True, text=True, cwd=str(self.repo), timeout=120)

    def assertShownAtAWord(self, view: str, whole: str):
        """`view` holds a head of `whole` that ends at a word, then "…"; never a cut word."""
        start = view.find(whole[:30])
        self.assertNotEqual(-1, start, view)
        shown = view[start:]
        if shown.startswith(whole):
            return
        self.assertIn("…", shown, view)
        head = shown.split("…", 1)[0].rstrip()
        self.assertTrue(whole.startswith(head), (head, view))
        self.assertEqual(" ", whole[len(head)], f"cut inside a word: {head!r}")


class TestTheCardKeepsTheWholeText(WholeTextCase):
    def test_add_stores_a_long_title_and_done_when_whole(self):
        filed = self.run_cli("add", TITLE, "--done-when", DONE_WHEN, "--paths", "src/app.py")
        self.assertEqual(0, filed.returncode, filed.stdout + filed.stderr)
        [card] = plan.load_all(self.ctx())
        self.assertEqual(TITLE, card.title)
        self.assertEqual(DONE_WHEN, card.done_when)
        shown = self.run_cli("show", card.id).stdout
        self.assertIn(TITLE, shown)
        self.assertIn(DONE_WHEN, shown)

    def test_update_stores_them_whole(self):
        card = plan.add(self.ctx(), "short", done_when="stated", paths=["src/app.py"])
        updated = self.run_cli("update", card.id, "--title", TITLE, "--done-when", DONE_WHEN)
        self.assertEqual(0, updated.returncode, updated.stdout + updated.stderr)
        card = plan.find(self.ctx(), card.id)
        self.assertEqual((TITLE, DONE_WHEN), (card.title, card.done_when))

    def test_a_move_keeps_them_whole(self):
        ctx = self.ctx()
        card = plan.add(ctx, TITLE, done_when=DONE_WHEN, paths=["src/app.py"])
        plan.claim(ctx, card.id, "alpha", "main")
        card = plan.find(ctx, card.id)
        self.assertEqual((plan.DOING, TITLE, DONE_WHEN), (card.state, card.title, card.done_when))


class TestARepairKeepsAFoundersTitleWhole(WholeTextCase):
    def test_a_long_title_a_founders_message_gave_is_not_cut_back(self):
        """The repair that retitles a founder's card compared against the title cut at
        `MAX_TITLE_CHARS`, so a whole title would be cut again on the next upgrade."""
        ctx = self.ctx()
        card = plan.add(ctx, TITLE, source=plan.FROM_THE_FOUNDER)
        migrate._retitle_cards_a_block_titled(ctx)
        self.assertEqual(TITLE, plan.find(ctx, card.id).title)


class TestShorten(WholeTextCase):
    def test_a_text_that_fits_is_as_it_is(self):
        self.assertEqual("short title", plan.shorten("short title", 80))

    def test_a_long_text_ends_at_a_word_with_an_ellipsis(self):
        for most in (70, 80, 90, 120):
            out = plan.shorten(TITLE, most)
            self.assertLessEqual(len(out), most)
            self.assertTrue(out.endswith("…"), out)
            self.assertShownAtAWord(out, TITLE)

    def test_one_word_longer_than_the_room_is_cut_with_an_ellipsis(self):
        out = plan.shorten("x" * 300, 80)
        self.assertEqual("x" * 79 + "…", out)


class TestEveryViewShortensAtAWord(WholeTextCase):
    def held(self):
        ctx = self.ctx()
        rec = self.session_record("alpha")
        sessions.register(ctx, rec)
        card = plan.add(ctx, TITLE, done_when=DONE_WHEN, paths=["src/app.py"])
        plan.claim(ctx, card.id, "alpha", "main")
        return ctx, rec, plan.find(ctx, card.id)

    def test_the_board(self):
        ctx, _, _ = self.held()
        self.assertShownAtAWord(plan.render_for_board(ctx), TITLE)

    def test_the_cards_this_session_holds(self):
        ctx, rec, _ = self.held()
        [line] = board._held_lines(ctx, rec)
        self.assertShownAtAWord(line, TITLE)
        self.assertShownAtAWord(line, DONE_WHEN)

    def test_what_a_session_is_doing(self):
        ctx, rec, _ = self.held()
        doing = board.doing(ctx, rec)
        self.assertLessEqual(len(doing), plan.MAX_TITLE_CHARS + 10)
        self.assertShownAtAWord(doing, TITLE)

    def test_the_closure_demand(self):
        _, _, card = self.held()
        self.assertShownAtAWord(plan.closure_demand([card]), TITLE)

    def test_the_list(self):
        self.held()
        self.assertShownAtAWord(self.run_cli("list").stdout, TITLE)
