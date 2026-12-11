"""A `claude -p` child inherits the chat's session id, and its Stop's settle is not the chat's.

The Stop gate stamps `sessions.SETTLED_AT` on the shared session record, so a child's settled Stop
moved what the chat's own Stop gate read as "since this chat's last turn ended". The merge path
already reads the settle kept with the transcript (`subagents.settled_at`, #318); these are the
Stop gate's own two readers of it: the pause test and the pause's agents.
"""

from __future__ import annotations

import time

from helpers import gate_module, sid

from claude_bestpractice import plan, sessions

from test_a_pause_keeps_its_agents import AGENT, PauseCase


class TestAChildsSettleMovesNoReaderOfTheStopGate(PauseCase):

    def a_child_settles(self, at: float) -> None:
        """A `claude -p` child of this chat let its own turn end: on the shared record only."""
        ctx = self.ctx()
        rec = sessions.get(ctx, sid(self.repo, "s1"))
        sessions.touch(ctx, rec.session_id,
                       tool_signatures={**rec.tool_signatures, sessions.SETTLED_AT: at})

    def test_a_card_closed_this_turn_is_a_finish_whatever_a_child_settled(self):
        ctx = self.ctx()
        me = sid(self.repo, "s1")
        plan.complete(ctx, self.card.id, me)
        other = plan.add(ctx, "the next piece", paths=["next.py"], done_when="stated")
        plan.claim(ctx, other.id, me, ctx.branch)
        plan.pause(ctx, other.id, self.WORDS, me)
        self.a_child_settles(time.time() + 5)

        gate = gate_module("evidence-gate")
        rec = sessions.get(ctx, me)
        self.assertIsNone(gate._ends_on_a_pause(ctx, rec, [], str(self.transcript)),
                          "a card this chat closed since its own last settle makes the turn a finish")

    def test_an_agent_stopped_for_this_pause_is_kept_whatever_a_child_settled(self):
        self.task_stop()
        self.a_child_settles(time.time() + 0.5)
        time.sleep(1.1)
        self.pause()

        self.stop()

        self.assertIn(f"`{AGENT}`", self.card_now().body)
