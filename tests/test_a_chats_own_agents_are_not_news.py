"""A chat is not told about its own agents, and its board does not list them as other sessions.

An agent sent off with `isolation: "worktree"` edits in a tree of its own under its chat's harness
id, and its hooks run inside the chat's CLI, so a note queued for it is drained into the chat's own
socket: the agent never reads it, the chat does. Two agents of one chat writing one file put
"session claude-bestpractice-91 (cbf4625e) on worktree-agent-a01f… is editing plugin/bin/pre-tool
too. Separate trees, so this is a merge rather than an overwrite" into the chat that sent both,
about itself, dozens of times in one day. The chat merges what each brings back; there was
nothing in it to learn. Another chat in another tree is still told, both ways.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from helpers import BIN, session_record_for, sid

from claude_bestpractice import inbox, sessions
from claude_bestpractice.gitctx import resolve

from test_gates import GateCase

# What `resolve_owner` reports where /proc cannot name the CLI: the hook's own shell, marked as
# proving nothing. No process has these, so no two records are united by their pids.
UNRESOLVED = 999_999_970


class AChatWithAgents(GateCase):
    """A chat in a tree of its own, and two agents of it in the trees `worktree-create` made."""

    def setUp(self) -> None:
        super().setUp()
        self.write("src/shared.py", "x = 1\n")
        self.commit("a file two trees will write")
        self.chat_tree = self.add_worktree("feature")
        self.at(self.chat_tree, "session-start", "chat-1", hook_event_name="SessionStart",
                source="startup")
        self.agents = [self.agents_tree(f"agent-a{n}") for n in (1, 2)]

    def at(self, tree, gate: str, session: str, **event) -> subprocess.CompletedProcess:
        return self.gate(gate, {"session_id": session, "cwd": str(tree), **event})

    def agents_tree(self, name: str) -> Path:
        made = self.at(self.chat_tree, "worktree-create", "chat-1",
                       hook_event_name="WorktreeCreate", name=name)
        tree = Path(made.stdout.strip())
        self.assertTrue(tree.is_dir(), f"precondition: worktree-create made a tree: {made.stderr}")
        return tree

    def edit(self, tree, session: str, agent_id: str = "") -> None:
        event = {"hook_event_name": "PreToolUse", "tool_name": "Edit",
                 "tool_input": {"file_path": str(tree / "src/shared.py"), "new_string": "y = 2"}}
        if agent_id:
            event["agent_id"] = agent_id
        self.at(tree, "pre-tool", session, **event)

    def told(self, tree, session: str) -> list[str]:
        return [note.get("text", "") for note in inbox.pending(self.ctx(), sid(tree, session))
                if "is editing src/shared.py too" in note.get("text", "")]

    def everything_the_chat_was_told(self) -> list[str]:
        return [text for tree in (self.chat_tree, *self.agents) for text in self.told(tree, "chat-1")]


class TestTheChatIsNotToldOfItsOwnAgents(AChatWithAgents):
    def test_two_agents_of_one_chat_on_one_file_queue_nothing(self):
        self.edit(self.chat_tree, "chat-1")
        for n, tree in enumerate(self.agents, start=1):
            self.edit(tree, "chat-1", agent_id=f"a{n}")
        self.assertEqual([], self.everything_the_chat_was_told())

    def test_another_chat_on_the_same_file_is_still_told_both_ways(self):
        self.edit(self.agents[0], "chat-1", agent_id="a1")
        neighbour = self.add_worktree("neighbour")
        self.at(neighbour, "session-start", "chat-2", hook_event_name="SessionStart",
                source="startup")
        self.edit(neighbour, "chat-2")
        self.assertTrue(self.told(neighbour, "chat-2"), "the other chat heard nothing")
        self.assertTrue(self.everything_the_chat_was_told(), "this chat heard nothing")


class TestTheChatsAgentsAreNotOtherSessions(AChatWithAgents):
    """Where the pids cannot unite them — no /proc, a tree made by hand — the agents' records
    were listed on the chat's board as OTHER LIVE SESSIONS, under the chat's own name."""

    def setUp(self) -> None:
        super().setUp()
        for n, tree in enumerate(self.agents):
            ctx = resolve(tree)
            record = session_record_for(ctx, sid(tree, "chat-1"), UNRESOLVED + n)
            record.pid_trust = sessions.PID_TRUST_PARENT
            sessions.register(ctx, record)
        ctx = resolve(self.chat_tree)
        record = sessions.get(ctx, sid(self.chat_tree, "chat-1"))
        record.pid, record.pid_trust = UNRESOLVED + 9, sessions.PID_TRUST_PARENT
        sessions.register(ctx, record)

    def board(self) -> str:
        proc = self.at(self.chat_tree, "session-start", "chat-1", hook_event_name="SessionStart",
                       source="compact")
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def status(self) -> str:
        env = {**os.environ, "CLAUDE_CODE_SESSION_ID": "chat-1"}
        proc = subprocess.run([sys.executable, str(BIN / "claude-bp"), "status"],
                              capture_output=True, text=True, cwd=str(self.chat_tree), env=env,
                              timeout=120)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return proc.stdout[proc.stdout.index("SESSIONS"):].split("\n\n")[0]

    def test_the_board_names_them_as_this_chats_agents(self):
        body = self.board()
        self.assertIn("OTHER LIVE SESSIONS: none", body)
        self.assertIn("THIS CHAT'S AGENTS (2)", body)
        for tree in self.agents:
            self.assertIn(tree.name, body)

    def test_a_real_sibling_is_still_another_session(self):
        neighbour = self.add_worktree("neighbour")
        self.at(neighbour, "session-start", "chat-2", hook_event_name="SessionStart",
                source="startup")
        body = self.board()
        self.assertIn("OTHER LIVE SESSIONS (1)", body)
        self.assertIn(sid(neighbour, "chat-2")[:8], body)

    def test_status_marks_this_chat_and_names_its_agents(self):
        rows = self.status()
        self.assertIn("[this chat]", rows)
        self.assertIn("this chat's agents in: " + ", ".join(sorted(t.name for t in self.agents)),
                      rows)
        for tree in self.agents:
            self.assertEqual(1, rows.count(tree.name), rows)
