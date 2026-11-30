"""A file a session writes beyond its card is written on the card, and is still drift.

An end-to-end checkup's session held a card naming `tests/slug.test.ts` and wrote
`src/slug.ts` too, unrefused, as it should be: any card in `doing` covers any write, and what a
write beyond its files is, is the Stop gate's drift check to say. But the card still named the
test alone, so `claude-bp-plan show` and the board told every sibling the wrong files.

Written beside the card's files and not into them: the files are what the drift gate measures
against (`evidence-gate`, `declared`) and what a delivery closes the card by (`plan.carried_by`),
so adding each write to them would have declared every drift as it happened.
"""

from __future__ import annotations

from claude_bestpractice import plan

from test_the_task_is_the_card import CONFIG, TheCase


class TestAWriteBeyondTheCardIsOnTheCard(TheCase):
    def written(self, rel: str, text: str) -> None:
        """A Write the way the harness makes one: the gate, then the file."""
        proc = self.gate("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / rel), "content": text},
        })
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        self.write(rel, text)

    def test_the_file_is_on_the_card_beside_its_files(self):
        card = self.claim_a_task("s1", "src/score.py")
        self.written(CONFIG, "data_hash: new\n")
        now = plan.find(self.ctx(), card.id)
        self.assertEqual(["src/score.py"], now.paths)
        self.assertEqual([CONFIG], now.also_wrote)
        self.assertIn(CONFIG, plan.show(now))
        self.assertIn(CONFIG, plan.render_for_board(self.ctx()))

    def test_it_survives_the_cards_moves(self):
        card = self.claim_a_task("s1", "src/score.py")
        self.written(CONFIG, "data_hash: new\n")
        plan.amend(self.ctx(), card.id, done_when="the score is v2")
        self.assertEqual([CONFIG], plan.find(self.ctx(), card.id).also_wrote)
        plan.pause(self.ctx(), card.id, "the founder's answer on the config", "s1")
        self.assertEqual([CONFIG], plan.find(self.ctx(), card.id).also_wrote)

    def test_a_file_the_card_names_is_not_written_down_again(self):
        card = self.claim_a_task("s1", "src/score.py")
        self.written("src/score.py", "VERSION = 2\n")
        self.assertEqual([], plan.find(self.ctx(), card.id).also_wrote)

    def test_the_stop_puts_it_among_the_cards_files(self):
        card = self.claim_a_task("s1", "src/score.py")
        self.written(CONFIG, "data_hash: new\n")
        self.stop()
        self.assertIn(CONFIG, plan.find(self.ctx(), card.id).paths)

    def test_once_declared_it_is_among_the_files_alone(self):
        card = self.claim_a_task("s1", "src/score.py")
        self.written(CONFIG, "data_hash: new\n")
        plan.amend(self.ctx(), card.id, paths=["src/score.py", CONFIG])
        self.assertNotIn("ALSO WROTE", plan.show(plan.find(self.ctx(), card.id)))
