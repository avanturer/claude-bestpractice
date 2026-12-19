"""One chat can release its shared run in a different clone from the next owner."""

import time

from helpers import a_transcript, make_repo, sid
from test_subagents import SpawnCase

from vibecode_bestway import subagents


class TestSharedHandoff(SpawnCase):
    def setUp(self):
        super().setUp()
        self.path = str(a_transcript(self.tmp / "chat.jsonl"))
        self.first = self.ctx()
        self.identity = sid(self.repo, "lead")
        self.sent = {"subagent_type": subagents.IMPLEMENTER, "prompt": 'Own: ["@game"]'}
        self.assertNotEqual("deny", self.ask("first"))
        proc = self.run_hook("pr-opened", {
            "session_id": "lead", "transcript_path": self.path, "hook_event_name": "PostToolUse",
            "tool_name": "Agent", "tool_use_id": "first", "tool_input": self.sent,
            "tool_response": {"status": "async_launched", "agentId": "worker"},
        })
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.repo = make_repo(self.tmp, name="second")
        self.assertEqual("deny", self.ask("second"))

    def ask(self, call):
        proc = self.gate(self.sent, session_id="lead", tool_use_id=call, transcript_path=self.path)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return self.decision(proc)[0]

    def test_only_the_same_chats_final_stop_releases_the_run(self):
        running = [{"id": "worker", "status": "running"}]
        subagents.note_the_stop(self.first, self.identity, running, transcript_path=self.path)
        subagents.note_the_stop(self.first, sid(self.first.worktree_root, "sibling"), [],
                                transcript_path=self.path)
        self.assertEqual("deny", self.ask("third"))
        subagents.note_the_stop(self.first, self.identity, [], transcript_path=self.path)
        self.assertNotEqual("deny", self.ask("fourth"))

    def test_a_settled_turn_without_a_notification_also_releases_the_run(self):
        subagents.note_settled(self.first, self.identity, self.path, time.time())
        self.assertNotEqual("deny", self.ask("third"))
