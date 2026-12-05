"""The one card a session holds is named in its agents' briefs as the session's, not the agent's (card 0169).

Live on 05.12 in a founder's repository (#497): the chat holding one card started reviewers for
other packages from its own tree, `.claude/worktrees/s2` on `feat/32-cards`, and sent each to read
an implementer's tree. Thirteen were briefed "This agent works under card 0023 ... Its files: ...;
files beyond them count as drift": 0023 was another chat's intake card, by then carrying a planner's
branch (card 0151 fixed how the chat came to hold it). Two more, the delta reviews of packages D2 and
A2b, were briefed "This agent works under card 0036" after the chat claimed its own card on the very
branch the tree stood on: a review of another package was told its files were drift. The hook is
not told what an agent was sent to do, so it says of one card what it already says of two (#368):
the session that started the agent holds it.

What stays: several cards (`test_a_write_goes_on_the_card_that_covers_it.py`), no card, and the
card's facts and the line naming its spec (`test_subagents.py`, `TheAgentIsToldItsCard`).
"""

from __future__ import annotations

import json

from helpers import RepoCase, sid

from claude_bestpractice import plan

# The branch card 0023 carried when the reviewers were briefed: the planner's tree it was moved to.
ANOTHER_TREES_BRANCH = "worktree-agent-a6d5ae18d9e4e5dce"


class OneCardHeld(RepoCase):
    """Chat S, started in this tree, holding one card."""

    def setUp(self) -> None:
        super().setUp()
        self.run_hook("session-start", {"session_id": "S", "hook_event_name": "SessionStart",
                                        "source": "startup"})

    def held(self, branch: str) -> plan.Task:
        """S claims one card on `branch`, as `claude-bp-plan claim` stamps it."""
        ctx = self.ctx()
        card = plan.add(ctx, "A3c facts as a card", paths=["src/agent/cards.py", "src/agent/turn.py"],
                        done_when="the customer's message carries the code's card")
        plan.claim(ctx, card.id, sid(self.repo, "S"), branch)
        self.assertEqual([card.id], [held.id for held in plan.held_by(ctx, sid(self.repo, "S"))])
        return plan.find(ctx, card.id)

    def brief(self, agent_type: str) -> str:
        """What SubagentStart hands an agent of `agent_type` S starts from this tree."""
        proc = self.run_hook("subagent-brief", {"session_id": "S", "hook_event_name": "SubagentStart",
                                                "agent_id": "a1", "agent_type": agent_type})
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertTrue(proc.stdout.strip(), proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def assert_named_as_the_sessions(self, card: plan.Task, brief: str) -> None:
        """The card's facts as they are said of each of several, and nothing calling it the agent's."""
        self.assertNotIn("This agent works under card", brief)
        self.assertIn(
            f"The session that started this agent holds card {card.id}, \"A3c facts as a card\", "
            "done when the customer's message carries the code's card. "
            "Its files: src/agent/cards.py, src/agent/turn.py; files beyond them count as drift. "
            f"Its spec and handoff: claude-bp-plan show {card.id}", brief)


class TestTheOneCardIsTheSessions(OneCardHeld):
    def test_a_reviewer_is_not_told_a_card_on_another_trees_branch_is_its_own(self):
        """The thirteen: the card carried a planner's branch, the reviewer stood on the chat's."""
        card = self.held(ANOTHER_TREES_BRANCH)
        self.assertNotEqual(card.branch, self.ctx().branch)
        self.assert_named_as_the_sessions(card, self.brief("bestpractice:independent-reviewer"))

    def test_a_reviewer_on_the_cards_own_branch_is_not_told_it_is_its_own(self):
        """The D2 and A2b delta reviews: started from the chat's tree on the card's branch, and sent
        to read an implementer's tree, which the hook is not told."""
        card = self.held(self.ctx().branch)
        self.assertEqual(card.branch, self.ctx().branch)
        self.assert_named_as_the_sessions(card, self.brief("bestpractice:independent-reviewer"))

    def test_an_agent_of_any_kind_is_told_the_same(self):
        """Not a reviewer's wording: a general-purpose agent in the chat's tree is told it too."""
        card = self.held(self.ctx().branch)
        self.assert_named_as_the_sessions(card, self.brief("general-purpose"))
