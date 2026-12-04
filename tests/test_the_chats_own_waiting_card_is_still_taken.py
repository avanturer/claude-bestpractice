"""A waiting card the chat filed itself still takes its agents' writes (card 0151, #368).

Card 0151 keeps another chat's waiting cards from the gate. What stays: a chat's planner files the
package's card from its own tree, on its own branch, naming the test it wrote (0036 was filed so),
and the chat's implementer, writing a file that card names from a tree of its own, is put on that
card rather than on one titled from the founder's message; and a card the chat's lead filed naming a
folder takes a new file its agent writes there.
"""

from __future__ import annotations

from helpers import sid
from test_another_chats_waiting_card_is_not_taken import NEW_TEST, AnotherChatsCard

from claude_bestpractice import plan


class TestTheChatsOwnWaitingCardIsTaken(AnotherChatsCard):
    def filed_by_this_chat(self, where, *paths: str) -> plan.Task:
        added = self.cli(where, "S", "add", "A3c facts as a card", "--paths", ",".join(paths),
                         "--done-when", "the customer sees the facts in a card built by code")
        self.assertEqual(0, added.returncode, added.stderr)
        return plan.find(self.ctx(), added.stdout.split()[0])

    def assert_claimed(self, card: plan.Task, proc) -> None:
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        self.assertIn(f"card {card.id}", proc.stdout)
        self.assertEqual(plan.DOING, plan.find(self.ctx(), card.id).state)

    def test_the_card_its_planner_filed_in_its_tree_takes_the_implementers_write(self):
        planner = self.agents_tree("agent-planner")
        card = self.filed_by_this_chat(planner, "src/agent/cards.py", NEW_TEST)
        self.assertEqual("agent-planner", card.branch)
        implementer = self.agents_tree("agent-implementer")
        self.assert_claimed(card, self.agent_writes(implementer, "src/agent/cards.py"))

    def test_the_card_its_lead_filed_naming_a_folder_takes_a_new_file_there(self):
        card = self.filed_by_this_chat(self.repo, "tests")
        self.assert_claimed(card, self.agent_writes(self.agents_tree(), NEW_TEST))

    def test_claim_still_hands_another_chats_waiting_card_to_whoever_asks(self):
        """Only the gate's choice narrows: a chat asking for the card by its number gets it."""
        other = self.filed_by_another_chat(self.intake_tree(), "src/web", "tests", "docs")
        tree = self.agents_tree()
        claimed = self.cli(tree, "S", "claim", other.id)
        self.assertEqual(0, claimed.returncode, claimed.stderr)
        card = plan.find(self.ctx(), other.id)
        self.assertEqual((plan.DOING, sid(tree, "S")), (card.state, card.owner))
