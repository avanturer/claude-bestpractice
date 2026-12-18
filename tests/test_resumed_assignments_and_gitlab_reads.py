"""One assignment follows the worker while tool call IDs change across turns."""

import time

from helpers import a_transcript, reported, sid, spawn_result, spawned
from test_subagents import SpawnCase

from vibecode_bestway import publication, subagents


class TestLifecycle(SpawnCase):
    def setUp(self):
        super().setUp()
        self.now = time.time() - 10
        self.path = self.tmp / "turn.jsonl"
        self.sent = {"subagent_type": subagents.IMPLEMENTER, "prompt": 'Own: ["src", "@game"]'}
        start = spawned("launch", self.now)
        start["message"]["content"][0]["input"] = self.sent
        resume = spawn_result("resume", self.now + 5)
        resume["toolUseResult"] = {"resumedAgentId": "worker"}
        self.history = [start, spawn_result("launch", self.now + 1, agent="worker"),
                        reported("launch", self.now + 2, "worker"), resume]

    def another(self):
        proc = self.gate(self.sent, tool_use_id="replacement", transcript_path=str(self.path))
        self.assertEqual(0, proc.returncode, proc.stderr)
        return self.decision(proc)[0]

    def test_resume_on_a_later_turn_keeps_the_owner(self):
        a_transcript(self.path, *self.history)
        subagents.note_settled(self.ctx(), sid(self.repo, "s1"), str(self.path), self.now + 3)
        self.assertEqual("deny", self.another())

    def test_completion_under_the_resume_id_releases_the_original_scope(self):
        a_transcript(self.path, *self.history, reported("resume", self.now + 6, "worker"))
        self.assertNotEqual("deny", self.another())

    def test_help_and_reads_are_classified_with_the_same_gitlab_options_as_merges(self):
        for command in ("glab mr merge 7 --help", "glab merge-request merge --help",
                        "glab -R group/repo mr view 7", "glab mr --repo=team/project view 5"):
            self.assertFalse(publication._visible(command.split()), command)
        for command in ("glab -R team/project mr merge 7", "glab mr merge 7 --yes",
                        "glab mr merge 7 --message --help", "glab mr merge 7 -- --help"):
            with self.subTest(command=command):
                self.assertTrue(publication._visible(command.split()))
                self.assertTrue(publication._gitlab_merge("Bash", command.split()))
