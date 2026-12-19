"""Work that starts after Stop entry is outside the observation, even without a task list."""

from helpers import a_transcript, gate_module, sid
from test_lite_hooks_cost_only_their_start_and_say_no_card import BEFORE_THE_LIBRARY, HooksCase, loaded
from test_subagents import SpawnCase

from vibecode_bestway import subagents


class TestStopClock(SpawnCase):
    def setUp(self):
        super().setUp()
        self.path = str(a_transcript(self.tmp / "turn.jsonl"))
        self.session = sid(self.repo, "lead")

    def denied(self, key):
        proc = self.gate({"subagent_type": subagents.IMPLEMENTER, "prompt": 'Own: ["@game"]'},
                         session_id="lead", tool_use_id=key, transcript_path=self.path)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return self.decision(proc)[0] == "deny"

    def test_a_late_stop_without_a_list_cannot_release_a_new_owner(self):
        gate = gate_module("evidence-gate")
        self.assertFalse(self.denied("replacement"))
        gate._bump_blocks(self.ctx(), self.session_record(self.session), 0, transcript_path=self.path)
        self.assertTrue(self.denied("duplicate"))

    def test_a_new_settled_turn_without_a_list_releases_an_older_owner(self):
        self.assertFalse(self.denied("original"))
        subagents.note_the_stop(self.ctx(), self.session, [{"id": "worker", "status": "running"}],
                                transcript_path=self.path)
        gate_module("evidence-gate")._bump_blocks(
            self.ctx(), self.session_record(self.session), 0, transcript_path=self.path)
        self.assertFalse(self.denied("replacement"))


class TestIdleStop(HooksCase):
    def test_empty_list_and_real_transcript_remain_cheap_without_an_owner(self):
        self.lite()
        self.started()
        event = dict(self.turn_ends(), background_tasks=[],
                     transcript_path=str(a_transcript(self.tmp / "turn.jsonl")))
        proc = self.timed("evidence-gate-after-the-turn", event)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(set(), loaded(proc) - BEFORE_THE_LIBRARY)
