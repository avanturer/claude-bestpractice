"""A card the chat parks is the chat's own, as one it adds is (card 0164, review of card 0151).

Card 0151 made `claude-bp-plan park` record the chat that parked it in `opened_by`, as `add` does:
the gate hands a waiting card only to the chat that filed it, and a card with no filer to nobody.
No test parked a card, so dropping that one argument broke nothing, and the chat's own parked card
would then have taken none of its agents' writes.
"""

from __future__ import annotations

from helpers import sid
from test_another_chats_waiting_card_is_not_taken import NEW_TEST, AnotherChatsCard

from claude_bestpractice import plan

NOTE = ("The facts card is half built: the reader is written, the renderer is not. Ruled out: "
        "keeping the facts in the brief, which the planner already tried and dropped.")


class TestAParkedCardIsItsChats(AnotherChatsCard):
    def parked(self, where, session, *paths: str) -> plan.Task:
        """`session` parks a card naming `paths` from `where`; it waits in `next`, nobody's."""
        done = self.cli(where, session, "park", "A3c facts as a card", "--paths", ",".join(paths),
                        "--note", NOTE, "--done-when", "the facts reach the customer")
        self.assertEqual(0, done.returncode, done.stderr)
        card = plan.find(self.ctx(), done.stdout.split()[1])
        self.assertIsNotNone(card, done.stdout)
        self.assertEqual((plan.NEXT, ""), (card.state, card.owner))
        return card

    def test_park_records_the_chat_that_parked_it(self):
        card = self.parked(self.repo, "S", "tests")
        self.assertEqual(sid(self.repo, "S"), card.opened_by)

    def test_the_chats_own_parked_card_takes_its_agents_write(self):
        card = self.parked(self.repo, "S", "tests")
        self.assert_claimed(card, self.agent_writes(self.agents_tree(), NEW_TEST))

    def test_another_chats_parked_card_is_not_taken(self):
        intake = self.intake_tree()
        self.hook("session-start", intake, "O", hook_event_name="SessionStart")
        card = self.parked(intake, "O", "tests")
        self.assert_left_as_it_was(card, self.agent_writes(self.agents_tree(), NEW_TEST))
