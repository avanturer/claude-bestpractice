"""An agent's tree is swept on a settle of the chat that sent the agent, never of a `claude -p`
child that inherited the chat's session id.

`sessions.settled_since` read `SETTLED_AT` off the shared session record, which a child's settled
Stop writes too (#318): a child finishing while the chat's agent was still at work made the agent's
tree read as finished. A hook fired inside an agent carries the chat's `transcript_path`
(captured on Claude Code 2.1.345), so the record the agent's first call adopts keeps it, and the
settle is read off that transcript's Stop (`subagents.settled_at`).
"""

from __future__ import annotations

import os
import time
import unittest

from helpers import sid
from test_a_landed_agents_tree_is_swept import LandedAgentTree

from claude_bestpractice import sessions, subagents, worktree
from claude_bestpractice.gitctx import resolve


class TheChatsOwnSettle(LandedAgentTree):

    def setUp(self) -> None:
        super().setUp()
        self.transcript = (self.tmp / "chat.jsonl").as_posix()
        self.child = (self.tmp / "child.jsonl").as_posix()
        for path in (self.transcript, self.child):
            open(path, "w", encoding="utf-8").close()
        # The agent's first call adopts its record in the tree, with the chat's transcript.
        sessions.unregister(self.ctx(), self.agent.session_id)
        adopted = sessions.adopt(resolve(self.tree), sid(self.tree, "C"), self.transcript)
        self.agent = sessions.amend(self.ctx(), adopted.session_id, pid=os.getpid(),
                                    pid_fingerprint=sessions.pid_fingerprint(os.getpid()),
                                    heartbeat_at=time.time() - 3 * 3600)
        self.assertIn(self.agent.session_id,
                      {rec.session_id for rec in sessions.live_sessions(self.ctx())},
                      "precondition: the agent's record reads live")

    def test_a_childs_settle_leaves_the_agents_tree_standing(self):
        at = time.time() - 3600
        self.settle(at)
        subagents.note_settled(self.ctx(), self.chat.session_id, self.child, at)
        removed, _kept, _left = worktree.sweep_named(self.ctx())
        self.assertEqual([], removed)
        self.assertTrue(self.tree.is_dir())

    def test_the_chats_settle_by_its_transcript_frees_the_tree(self):
        subagents.note_settled(self.ctx(), self.chat.session_id, self.transcript,
                               time.time() - 3600)
        self.assertEqual([(str(self.tree), "agent-a1", "")],
                         worktree.needs_a_decision(self.ctx()))


if __name__ == "__main__":
    unittest.main()
