"""Card 0206, its follow-up: the brief, the checkpoint and the Stop's line shorten a card's title
and done-when at a word, never inside one.

Card 0206 kept a card's text whole and taught every view `plan.shorten`; four were left cutting with a
bare slice or printing the title raw: the subagent brief, the checkpoint's carried card and its
compaction instructions, and the Stop's "now names what this session wrote".
"""
from __future__ import annotations

from helpers import gate_module
from test_a_card_keeps_its_whole_text import WholeTextCase

from claude_bestpractice import plan, sessions

LONG_TITLE = " ".join(["Implementers read the title of a card that ran on and on"] * 6)
LONG_DONE_WHEN = " ".join(["the done-when of a card runs long and is read whole by the show"] * 8)


class TestTheRestShortenAtAWord(WholeTextCase):
    def setUp(self):
        super().setUp()
        # The fixture proves something only where an old cut fell inside a word.
        for text, n in ((LONG_TITLE, 80), (LONG_TITLE, plan.MAX_TITLE_CHARS), (LONG_DONE_WHEN, 240)):
            self.assertTrue(text[n - 1] != " " and text[n] != " ", (n, text[:n]))

    def held(self):
        ctx = self.ctx()
        rec = self.session_record("alpha")
        sessions.register(ctx, rec)
        card = plan.add(ctx, LONG_TITLE, done_when=LONG_DONE_WHEN, paths=["src/app.py"])
        plan.claim(ctx, card.id, "alpha", ctx.branch)
        return ctx, rec, plan.find(ctx, card.id)

    def test_the_subagent_brief(self):
        ctx, rec, _ = self.held()
        brief = gate_module("subagent-brief").the_card_it_works_under(ctx, rec.session_id)
        [line] = brief.split("\n")
        self.assertShownAtAWord(line, LONG_TITLE)
        self.assertShownAtAWord(line, LONG_DONE_WHEN)

    def test_the_card_the_checkpoint_carries(self):
        _, _, card = self.held()
        lines = gate_module("checkpoint")._card_lines(card, [])
        self.assertLessEqual(len(lines[0]), 40 + plan.MAX_TITLE_CHARS)
        self.assertShownAtAWord(lines[0], LONG_TITLE)
        [done] = [line for line in lines if "done when:" in line]
        head, rest = done.split("done when: ", 1)[1].split(" […", 1)
        self.assertTrue(LONG_DONE_WHEN.startswith(head), done)
        self.assertEqual(" ", LONG_DONE_WHEN[len(head)], f"cut inside a word: {head!r}")
        self.assertIn(f"claude-bp-plan show {card.id}", rest)

    def test_what_the_summary_is_told_to_keep(self):
        ctx, rec, _ = self.held()
        told = gate_module("checkpoint")._what_the_summary_keeps(ctx, rec)
        [line] = [line for line in told.split("\n") if line.startswith("In play: card")]
        self.assertShownAtAWord(line, LONG_TITLE)
        self.assertShownAtAWord(line, LONG_DONE_WHEN)

    def test_the_line_saying_a_card_names_what_the_session_wrote(self):
        ctx, rec, card = self.held()
        said = gate_module("evidence-gate")._put_on_the_board(ctx, rec, ["src/other.py"], None, "")
        self.assertIn(f"card {card.id}", said)
        self.assertNotIn(LONG_TITLE, said)
        self.assertShownAtAWord(said, LONG_TITLE)
