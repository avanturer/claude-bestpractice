"""An exclusive run follows the chat even when its writers use different clones."""

import time

from helpers import a_transcript, make_repo, spawn_result, spawned
from test_subagents import SpawnCase

from vibecode_bestway import subagents


class TestSharedRun(SpawnCase):
    def setUp(self):
        super().setUp()
        self.other = make_repo(self.tmp, name="second")
        self.sent = {"subagent_type": subagents.IMPLEMENTER, "prompt": 'Own: ["src", "@game"]'}
        self.path = a_transcript(self.tmp / "chat.jsonl")

    def launch(self, call):
        proc = self.gate(self.sent, tool_use_id=call, transcript_path=str(self.path))
        self.assertEqual(0, proc.returncode, proc.stderr)
        return self.decision(proc)[0]

    def test_from_the_transcript(self):
        start = spawned("first", time.time())
        start["cwd"] = str(self.other)
        start["message"]["content"][0]["input"] = self.sent
        a_transcript(self.path, start, spawn_result("first", time.time(), agent="worker"))
        self.assertEqual("deny", self.launch("second"))

    def test_from_the_pretool_reservation(self):
        self.assertNotEqual("deny", self.launch("first"))
        self.repo = self.other
        self.assertEqual("deny", self.launch("second"))
        self.sent["prompt"] = 'Own: ["src"]'
        self.assertNotEqual("deny", self.launch("third"))
