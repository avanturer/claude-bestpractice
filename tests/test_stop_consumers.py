"""Checkpoint, merge and Lite all observe the same end of an assignment."""

import time

from helpers import a_transcript, gate_module, sid, spawn_result, spawned
from test_lite_hooks_cost_only_their_start_and_say_no_card import BEFORE_THE_LIBRARY, HooksCase, loaded

from vibecode_bestway import subagents


class TestStopConsumers(HooksCase):
    def setUp(self):
        super().setUp()
        self.path = str(a_transcript(self.tmp / "turn.jsonl"))
        self.session = sid(self.repo, "S")
        self.sent = {"subagent_type": subagents.IMPLEMENTER, "prompt": 'Own: ["src"]'}

    def test_delayed_check_keeps_new_work_visible_for_merge_and_checkpoint(self):
        gate = gate_module("evidence-gate")
        time.sleep(0.01)
        now = time.time()
        a_transcript(self.path, spawned("a", now), spawn_result("a", now, agent="worker"))
        time.sleep(0.01)
        gate._bump_blocks(self.ctx(), self.session_record(self.session), 0, transcript_path=self.path)
        self.assertTrue(subagents.chat_at_work(self.ctx(), self.session, self.path))
        self.assertTrue(subagents.chat_agents(self.ctx(), self.session, self.path)[0])

    def test_older_stops_cannot_replace_newer_evidence(self):
        ctx = self.ctx()
        for stamp in (200, 100):
            subagents.note_the_stop(ctx, self.session, [], stamp, self.path)
            subagents.note_settled(ctx, self.session, self.path, stamp, observed_at=stamp)
        self.assertEqual(200, subagents.last_stop(ctx, self.session, self.path).at)
        self.assertEqual(200, subagents.settled_at(ctx, self.session, self.path))

    def idle_after(self, status):
        self.lite()
        base = dict(transcript_path=self.path, session_id="S")
        call = dict(base, tool_name="Agent", tool_input=self.sent, tool_use_id="first")
        before = self.run_hook("pre-tool", dict(call, hook_event_name="PreToolUse"))
        self.assertNotEqual("deny", self.hook_decision(before))
        after = self.run_hook("pr-opened", dict(call, hook_event_name="PostToolUse",
                              tool_response={"status": status, "agentId": "worker"}))
        self.assertEqual(0, after.returncode, after.stderr)
        event = dict(self.turn_ends(), **base, background_tasks=[])
        if status == "async_launched":
            self.assertEqual(0, self.timed("evidence-gate-after-the-turn", event).returncode)
        proc = self.timed("evidence-gate-after-the-turn", event)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(set(), loaded(proc) - BEFORE_THE_LIBRARY)

    def test_no_imports_after_a_foreground_reply(self):
        self.idle_after("completed")

    def test_no_imports_after_a_background_handoff(self):
        self.idle_after("async_launched")
