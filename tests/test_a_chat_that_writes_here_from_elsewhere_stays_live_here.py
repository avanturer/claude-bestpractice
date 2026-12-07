"""What the review of card 0231 found the rule took from chats still at work here.

A chat whose project and shell are in another repository writes a file here by its path: pre-tool
counts the call as this repository's (decision 0045), registers the chat here and takes the lease.
Claude Code then writes that call's result, its hooks' lines and the turn's end with the shell's
directory, the other repository, after the record's heartbeat. Those lines are no act of the chat:
it is gone from here only once a later act of its own (a tool call, a prompt) says it works
elsewhere. And a chat whose pid was never confirmed as its CLI (macOS, an unconfirmed Windows
one) is still kept here by its project, found in the registry by its id.
"""

from __future__ import annotations

import json
import time
import uuid

from helpers import stamped
from test_a_session_that_left_a_repository_is_not_live_there import ElsewhereCase

from claude_bestpractice import sessions
from claude_bestpractice.gitctx import resolve


class ChatLines(ElsewhereCase):
    def line(self, where, at, kind, **fields) -> None:
        entry = {"parentUuid": None, "isSidechain": False, "type": kind, "uuid": str(uuid.uuid4()),
                 "timestamp": stamped(at), "userType": "external", "entrypoint": "cli",
                 "cwd": str(where), "sessionId": self.chat, "version": "2.1.337", **fields}
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, separators=(",", ":")) + "\n")

    def what_follows_a_call(self, where, at) -> None:
        """The result of a call, its hooks' line, the model's text, the turn's end."""
        self.line(where, at, "user", message={"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "toolu_1", "content": "written"}]})
        self.line(where, at + 0.1, "attachment", attachment={"type": "hook_success"})
        self.line(where, at + 0.2, "assistant", message={"role": "assistant", "content": [
            {"type": "text", "text": "Done."}]})
        self.line(where, at + 0.3, "system", subtype="stop_hook_summary")

    def a_call(self, where, at) -> None:
        self.line(where, at, "assistant", message={"role": "assistant", "content": [
            {"type": "tool_use", "id": "toolu_2", "name": "Bash", "input": {"command": "ls"}}]})


class TestAChatWritingHereByPathStaysLiveHere(ChatLines):

    def setUp(self) -> None:
        super().setUp()
        self.lists(self.own)
        self.a_call(self.own, time.time() - 60)
        self.rec = self.registered_in(self.repo)

    def test_what_follows_its_call_here_does_not_take_it_out(self):
        self.what_follows_a_call(self.own, self.rec.heartbeat_at + 1)
        self.assertIn(self.rec.session_id, self.live())
        self.assertEqual([], self.reaped_by_a_start_here())

    def test_a_later_call_of_its_own_elsewhere_does(self):
        self.what_follows_a_call(self.own, self.rec.heartbeat_at + 1)
        self.a_call(self.own, self.rec.heartbeat_at + 2)
        self.assertNotIn(self.rec.session_id, self.live())

    def test_a_prompt_elsewhere_does(self):
        self.line(self.own, self.rec.heartbeat_at + 1, "user",
                  message={"role": "user", "content": "now the other thing"})
        self.assertNotIn(self.rec.session_id, self.live())


class TestAnUnconfirmedCliStillHasItsProject(ChatLines):

    def test_a_chat_of_this_repository_looking_elsewhere_with_a_cd(self):
        tree = self.add_worktree("its-tree")
        self.lists(tree)
        rec = self.registered_in(tree)
        rec = sessions.amend(resolve(tree), rec.session_id, pid_trust=sessions.PID_TRUST_PARENT)
        self.a_call(self.own, rec.heartbeat_at + 1)
        self.assertIn(rec.session_id, self.live(tree))
        self.assertEqual([], self.reaped_by_a_start_here())
