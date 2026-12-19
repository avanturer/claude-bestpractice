"""Claude Code sends a readable brief and tool id even for concurrent Agent calls."""

import json
import time

from helpers import a_transcript, reported, spawn_result, spawned
from test_subagents import SpawnCase


class TestOneWriter(SpawnCase):
    def setUp(self):
        super().setUp()
        self.path = self.tmp / "chat.jsonl"
        self.now = time.time()
        self.first = self.ask("a", "src/Runner.cs", "@game")

    def ask(self, call, *paths):
        entry = spawned(call, self.now)
        entry["message"]["content"][0]["input"] = {
            "subagent_type": "vibecode-bestway:implementer",
            "prompt": 'Fix it.\nOwn: ' + json.dumps(paths) + '\nRun tests.',
        }
        return entry

    def send(self, entry):
        block = entry["message"]["content"][0]
        proc = self.gate(block["input"], tool_use_id=block["id"], transcript_path=str(self.path))
        self.assertEqual(0, proc.returncode, proc.stderr)
        return self.decision(proc)[0]

    def test_one_owner_even_in_the_same_batch(self):
        second = self.ask("b", "src")
        a_transcript(self.path, self.first, second)
        self.assertNotEqual("deny", self.send(self.first))
        self.assertEqual("deny", self.send(second))
        self.assertNotEqual("deny", self.send(self.ask("c", "src2")))
        self.assertEqual("deny", self.send(self.ask("d", "@game")))

    def test_failed_or_completed_work_is_free(self):
        next_call = self.ask("b", "./src/Runner.cs")
        run = spawn_result("a", self.now, agent="worker")
        a_transcript(self.path, self.first, run)
        self.assertEqual("deny", self.send(next_call))
        a_transcript(self.path, self.first, run, reported("a", self.now, "worker"))
        self.assertNotEqual("deny", self.send(next_call))
        a_transcript(self.path, self.first, spawn_result("a", self.now, error=True))
        self.assertNotEqual("deny", self.send(next_call))

    def test_missing_or_unusable_scope_cannot_start_a_plugin_writer(self):
        for paths in ([], ["../src"], ["/tmp"], ["src/*.cs"]):
            self.assertEqual("deny", self.send(self.ask("a", *paths)))

    def test_lead_cannot_edit_the_live_owners_files(self):
        run = spawn_result("a", self.now, agent="worker")
        a_transcript(self.path, self.first, run)

        def edit(path, agent=""):
            proc = self.gate({"file_path": str(self.repo / path)}, tool_name="Edit", agent_id=agent,
                             transcript_path=str(self.path))
            self.assertEqual(0, proc.returncode, proc.stderr)
            return self.decision(proc)[0]

        self.assertEqual("deny", edit("src/Runner.cs"))
        self.assertNotEqual("deny", edit("src/Runner.cs", "worker"))
        self.assertNotEqual("deny", edit("src/Bench.cs"))
        a_transcript(self.path, self.first, run, reported("a", self.now, "worker"))
        self.assertNotEqual("deny", edit("src/Runner.cs"))
