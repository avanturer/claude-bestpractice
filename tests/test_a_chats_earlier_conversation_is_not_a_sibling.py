"""A chat's own earlier conversation in the same CLI is never another live session (#?).

> On Windows, after `/resume`, the board listed the chat's own earlier record as another live
> session: the new CLI fired its startup hook under a new harness id, then the resume hook under
> the old one, from one process with one start time.

The board (`render`), the roster `SendMessage` reads and the founder's glance each asked "is that
record this session?" their own way: `render` by `sessions.identities` without its past, the
other two by the harness id. A record this very CLI left under another conversation id passed
all three. They now ask one listing, `identities` with `its_past`: one process is one session,
whatever conversation it holds, while a `claude -p` the chat started (its own CLI pid) and any
other process are still listed.
"""

from __future__ import annotations

import os
import subprocess

from helpers import RepoCase, session_record_for, sid

from claude_bestpractice import board, hookio, sessions
from claude_bestpractice.gitctx import resolve


class TheChatsEarlierConversation(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        ctx = self.ctx()
        # The chat now, and the record its CLI wrote a moment earlier under another
        # conversation id: one OWNER pid, one start time.
        self.me = self.register(ctx, sid(self.repo, "harness-now"), "chat-now", os.getpid())
        self.register(ctx, sid(self.repo, "harness-before"), "chat-before", os.getpid())
        # Another session, in another process.
        self.register(ctx, sid(self.repo, "harness-other"), "someone-else", self.a_process())
        # A `claude -p` this chat started: its harness id, its own CLI, in a tree of its own.
        tree = self.add_worktree("child-tree")
        self.register(resolve(tree), sid(tree, "harness-now"), "chat-child", self.a_process())

    def a_process(self) -> int:
        proc = subprocess.Popen(["sleep", "300"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc.pid

    def register(self, ctx, session_id: str, name: str, pid: int) -> sessions.SessionRecord:
        rec = session_record_for(ctx, session_id, pid)
        rec.name = name
        rec.pid_trust = sessions.PID_TRUST_OWNER
        rec.pid_fingerprint = sessions.pid_fingerprint(pid)
        sessions.register(ctx, rec)
        return rec

    def test_the_board_does_not_list_it(self):
        ctx = self.ctx()
        said = board.render(ctx, self.me, sessions.live_sessions(ctx), 0)
        self.assertNotIn("chat-before", said)
        self.assertIn("someone-else", said)
        self.assertIn("chat-child", said)

    def test_the_roster_does_not_list_it(self):
        said = board.roster(self.ctx(), "harness-now")
        self.assertNotIn("chat-before", said)
        self.assertNotIn("chat-now", said)
        self.assertIn("someone-else", said)
        self.assertIn("chat-child", said)

    def test_the_glance_does_not_list_it(self):
        rows = "\n".join(board.glance(self.ctx(), "harness-now")["rows"])
        self.assertNotIn("chat-before", rows)
        self.assertNotIn("chat-now", rows)
        self.assertIn("someone-else", rows)
        self.assertIn("chat-child", rows)

    def test_asked_from_the_earlier_conversation_it_is_the_same_one_session(self):
        said = board.roster(self.ctx(), "harness-before")
        self.assertNotIn("chat-now", said)
        self.assertNotIn("chat-before", said)
        self.assertIn("someone-else", said)
