"""Card 0179: the sweep removes a tree whose work has landed and that only a finished agent of a
live chat ever used.

Found on a founder's clone: `claude-bp sweep` read 37 of 41 trees as delivered and removed none.
Every one was the tree `worktree-create` made for an agent of the one chat that ran all night,
and the record the agent's tool calls left there names that chat's CLI, which still ran: a live
session "in" the tree by record alone. Decision 0077 removes such a tree at the chat's Stop, but
that ran before the agent's work had landed, and nothing asked again.
"""

from __future__ import annotations

import os
import time
import unittest

from helpers import RepoCase, git, session_record_for, sid

from claude_bestpractice import sessions, worktree


class LandedAgentTree(RepoCase):
    """A chat C, live in the main checkout, and the tree `worktree-create` made for one of its
    agents, whose work reached the trunk as a squash commit."""

    def setUp(self) -> None:
        super().setUp()
        self.write("src/app.py", "x = 1\n")
        self.commit("a history to branch from")
        self.trunk()
        self.tree = self.add_worktree("agent-a1")
        (self.tree / "src").mkdir(parents=True, exist_ok=True)
        (self.tree / "src" / "agent.py").write_text("y = 2\n", encoding="utf-8")
        git(["add", "-A"], self.tree)
        git(["commit", "-qm", "the agent's work"], self.tree)
        git(["merge", "--squash", "-q", "agent-a1"], self.repo)
        git(["commit", "-qm", "the agent's work (#1)"], self.repo)
        self.trunk()
        worktree.record(self.ctx(), "agent-a1", self.tree.as_posix(), "agent-a1", True,
                        harness_id="C")
        self.left_alone()
        now = time.time()
        self.chat = self.live(self.repo, "C", heartbeat=now)
        self.agent = self.live(self.tree, "C", heartbeat=now - 3 * 3600)

    def trunk(self) -> None:
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.repo)

    def left_alone(self) -> None:
        """Past the board's quiet window: nothing has touched the tree in hours."""
        long_ago = time.time() - worktree._QUIET_SECONDS - 60
        meta = worktree._gitdir_of(self.tree)
        for path in (self.tree, *((meta / "HEAD", meta / "index", meta / "logs" / "HEAD")
                                  if meta else ())):
            if path.exists():
                os.utime(path, (long_ago, long_ago))

    def live(self, tree, harness: str, heartbeat: float):
        """A record of chat `harness` in `tree`, naming this running process as its CLI."""
        record = session_record_for(self.ctx(), sid(tree, harness))
        record.worktree = tree.as_posix()
        record.pid_fingerprint = sessions.pid_fingerprint(record.pid)
        sessions.register(self.ctx(), record)
        record = sessions.amend(self.ctx(), record.session_id, heartbeat_at=heartbeat)
        self.assertIn(record.session_id,
                      {rec.session_id for rec in sessions.live_sessions(self.ctx())},
                      "precondition: the record reads live")
        return record

    def settle(self, at: float) -> None:
        """The chat's Stop let a turn end with none of its agents at work, at `at`."""
        sessions.amend(self.ctx(), self.chat.session_id,
                       tool_signatures={sessions.SETTLED_AT: at})


class TestTheSweepTakesAFinishedAgentsTree(LandedAgentTree):

    def test_a_landed_tree_only_a_finished_agent_used_is_removed(self):
        self.settle(time.time() - 3600)
        removed, _kept, left = worktree.sweep_named(self.ctx())
        self.assertEqual([str(self.tree)], removed, left)
        self.assertFalse(self.tree.exists())

    def test_the_board_names_it_as_nobodys(self):
        self.settle(time.time() - 3600)
        self.assertEqual([(str(self.tree), "agent-a1", "")],
                         worktree.needs_a_decision(self.ctx()))

    def test_an_agent_the_chat_has_not_settled_since_keeps_its_tree(self):
        """No turn of the chat has ended with its agents done since the agent last wrote:
        the agent may be at work in it still."""
        self.settle(time.time() - 4 * 3600)
        removed, _kept, _left = worktree.sweep_named(self.ctx())
        self.assertEqual([], removed)
        self.assertTrue(self.tree.is_dir())

    def test_a_chat_that_never_settled_keeps_its_agents_tree(self):
        removed, _kept, _left = worktree.sweep_named(self.ctx())
        self.assertEqual([], removed)
        self.assertTrue(self.tree.is_dir())

    def test_the_chat_standing_in_the_tree_since_keeps_it(self):
        """The chat entered its agent's tree: its own Stop writes that record after settling."""
        settled = time.time() - 3600
        self.settle(settled)
        sessions.touch(self.ctx(), self.agent.session_id)
        removed, _kept, _left = worktree.sweep_named(self.ctx())
        self.assertEqual([], removed)
        self.assertTrue(self.tree.is_dir())

    def test_another_chat_in_the_agents_tree_keeps_it(self):
        self.settle(time.time() - 3600)
        other = self.live(self.tree, "D", heartbeat=time.time() - 3 * 3600)
        sessions.amend(self.ctx(), other.session_id,
                       tool_signatures={sessions.SETTLED_AT: time.time() - 3600})
        removed, _kept, _left = worktree.sweep_named(self.ctx())
        self.assertEqual([], removed)
        self.assertTrue(self.tree.is_dir())

    def test_a_tree_the_chat_made_for_itself_is_still_its_own(self):
        """A tree recorded for the session, not for its agents, is a session's own tree: the
        sweep leaves it to its session, however long ago the chat settled."""
        worktree.record(self.ctx(), "agent-a1", self.tree.as_posix(), "agent-a1", True,
                        session_id=self.agent.session_id)
        self.settle(time.time() - 3600)
        removed, _kept, _left = worktree.sweep_named(self.ctx())
        self.assertEqual([], removed)
        self.assertTrue(self.tree.is_dir())


if __name__ == "__main__":
    unittest.main()
