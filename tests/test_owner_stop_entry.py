"""Stop's task snapshot belongs to the event, even when the check finishes later."""

import time

from helpers import a_transcript, make_repo, sid
from test_subagents import SpawnCase

from vibecode_bestway import store, subagents, worktree


class TestStopEntry(SpawnCase):
    def setUp(self):
        super().setUp()
        self.path = str(a_transcript(self.tmp / "turn.jsonl"))
        self.home = self.repo
        self.second = make_repo(self.tmp, name="second")
        self.ctx_a = self.ctx()
        self.identity = sid(self.repo, "lead")

    def denied(self, key):
        proc = self.gate({"subagent_type": subagents.IMPLEMENTER, "prompt": 'Own: ["@game"]'},
                         session_id="lead", tool_use_id=key, transcript_path=self.path)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return self.decision(proc)[0] == "deny"

    def finish(self):
        event = {"session_id": "lead", "transcript_path": self.path, "hook_event_name": "Stop",
                 "stop_hook_active": False, "last_assistant_message": "done", "background_tasks": []}
        self.assertFalse(self.denied("first"))
        proc = self.run_hook("evidence-gate-after-the-turn", event)
        self.assertIn(proc.returncode, (0, 2), proc.stderr)
        self.repo = self.second
        self.assertFalse(self.denied("replacement"))

    def test_lite_without_a_recorded_tree(self):
        store.write_json(store.tier_b(self.ctx_a, "profile.json"), {"profile": "lite"})
        self.finish()

    def test_redirected_from_the_main_checkout(self):
        self.assertIsNotNone(worktree.provision(self.ctx_a, "build a local component", self.identity))
        self.assertTrue(worktree.working_context(self.ctx_a, self.identity).is_worktree)
        self.finish()

    def test_late_settlement_does_not_release_the_next_turn(self):
        subagents.note_the_stop(self.ctx_a, self.identity, [], transcript_path=self.path)
        self.repo = self.second
        self.assertFalse(self.denied("new"))
        subagents.note_settled(self.ctx_a, self.identity, self.path, time.time())
        self.assertTrue(self.denied("duplicate"))
        self.repo = self.home
        self.assertTrue(self.denied("duplicate-here"))
