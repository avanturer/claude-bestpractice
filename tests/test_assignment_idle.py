"""An idle writer owes neither a replay of unrelated activity nor a stale refusal."""

import time
from unittest import mock

from helpers import a_transcript, spawn_result, spawned
from test_lite_hooks_cost_only_their_start_and_say_no_card import HooksCase

from vibecode_bestway import subagents


class TestIdleAssignments(HooksCase):
    def setUp(self):
        super().setUp()
        self.lite()
        self.path = a_transcript(self.tmp / "turn.jsonl")
        self.sent = {"subagent_type": subagents.IMPLEMENTER, "prompt": 'Own: ["src"]'}
        self.base = dict(session_id="S", transcript_path=str(self.path))

    def test_only_assignment_history_reaches_the_activity_reader(self):
        noise = spawn_result("unrelated", time.time())
        owner = spawned("writer", time.time())
        owner["message"]["content"][0]["input"] = self.sent
        a_transcript(self.path, *([noise] * 100), owner, spawn_result("writer", time.time(), agent="worker"))
        with mock.patch.object(subagents, "_read_activity", wraps=subagents._read_activity) as read:
            found = subagents.standing(str(self.path), scopes={})
        self.assertEqual(subagents.AT_WORK, found["writer"][0])
        self.assertEqual(2, read.call_count)

    def test_resumed_worker_ends_on_the_next_empty_stop(self):
        def denied(key, name="Agent", sent=None):
            event = dict(self.base, hook_event_name="PreToolUse", tool_use_id=key,
                         tool_name=name, tool_input=sent or self.sent)
            proc = self.run_hook("pre-tool", event)
            self.assertEqual(0, proc.returncode, proc.stderr)
            return self.hook_decision(proc) == "deny"

        def stop():
            event = dict(self.turn_ends(), **self.base, background_tasks=[])
            proc = self.timed("evidence-gate-after-the-turn", event)
            self.assertEqual(0, proc.returncode, proc.stderr)

        self.assertFalse(denied("launch"))
        after = dict(self.base, hook_event_name="PostToolUse", tool_use_id="launch", tool_name="Agent",
                     tool_input=self.sent, tool_response={"status": "async_launched", "agentId": "worker"})
        proc = self.run_hook("pr-opened", after)
        self.assertEqual(0, proc.returncode, proc.stderr)
        stop()
        self.assertFalse(denied("reply", "SendMessage", {"to": "worker", "message": "continue"}))
        resumed = spawn_result("reply", time.time())
        resumed["toolUseResult"] = {"resumedAgentId": "worker"}
        a_transcript(self.path, resumed)
        self.assertTrue(denied("overlap"))
        stop()
        self.assertFalse(denied("replacement"))
