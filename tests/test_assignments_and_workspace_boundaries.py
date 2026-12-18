"""Cross-entry checks for ownership and the actual working folder."""

import os
import time
from unittest import mock

from helpers import a_transcript, hooks_at_once, make_repo, reported, spawn_result, spawned
from test_a_review_counts_by_the_diff_it_names import ReviewCase
from test_codex_gates_answer_as_codex_reads import CodexCase
from test_subagents import SpawnCase

from vibecode_bestway import defects, mergecheck, workspace


class TestScriptOwners(SpawnCase):
    def setUp(self):
        super().setUp()
        self.path = a_transcript(self.tmp / "chat.jsonl", spawned("script", time.time()))
        self.sent = {"subagent_type": "vibecode-bestway:implementer",
                     "prompt": 'Own: ["src/Runner.cs", "@game"]'}
        self.before = {"session_id": "lead", "transcript_path": str(self.path),
                       "hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": self.sent}

    def denied(self, **changes):
        proc = self.run_hook("pre-tool", {**self.before, "tool_use_id": "second", **changes})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return self.decision(proc)[0] == "deny"

    def test_simultaneous_script_calls_have_one_winner_without_transcript_entries(self):
        replies = hooks_at_once("pre-tool", [dict(self.before, tool_use_id=i)
                                             for i in ("repl_a", "repl_b")], self.repo)
        self.assertEqual(1, sum("deny" in reply for reply in replies))

    def test_background_result_identifies_the_writer_and_final_notification_releases(self):
        self.assertFalse(self.denied(tool_use_id="repl_a"))
        self.run_hook("pr-opened", {**self.before, "tool_use_id": "repl_a",
                                    "hook_event_name": "PostToolUse",
                                    "tool_response": {"status": "async_launched", "agentId": "worker"}})
        edit = {"tool_name": "Edit", "tool_input": {"file_path": str(self.repo / "src/Runner.cs")}}
        self.assertTrue(self.denied(**edit))
        self.assertFalse(self.denied(**edit, agent_id="worker"))
        self.assertTrue(self.denied())
        a_transcript(self.path, reported("repl_a", time.time(), "worker"))
        self.assertFalse(self.denied())

    def test_a_script_failure_or_synchronous_finish_releases_its_reservation(self):
        for kind in ("PostToolUseFailure", "PostToolUse"):
            self.assertFalse(self.denied(tool_use_id=kind))
            self.assertTrue(self.denied())
            self.run_hook("pr-opened", {**self.before, "tool_use_id": kind,
                                        "hook_event_name": kind, "tool_response": {"status": "completed"}})
        self.assertFalse(self.denied())

    def test_resuming_the_original_owner_reopens_its_assignment(self):
        now = time.time()
        start = spawned("a", now)
        start["message"]["content"][0]["input"] = self.sent
        result = spawn_result("resume", now + 3)
        result["toolUseResult"] = {"resumedAgentId": "worker", "revivedAgentId": "worker"}
        a_transcript(self.path, start, spawn_result("a", now + 1, agent="worker"),
                     reported("a", now + 2, "worker"), result)
        self.assertTrue(self.denied())

    def test_paths_in_other_repositories_do_not_collide(self):
        now = time.time()
        start = spawned("a", now)
        start["cwd"] = str(make_repo(self.tmp, name="other"))
        start["message"]["content"][0]["input"] = self.sent
        a_transcript(self.path, start, spawn_result("a", now, agent="worker"))
        self.assertFalse(self.denied(tool_input={**self.sent, "prompt": 'Own: ["src"]'}))


class TestNestedWorkspace(CodexCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"CODEX_HOME": str(self.tmp / "codex")})
        env.start()
        self.addCleanup(env.stop)
        self.parent = self.ctx()
        self.outer = self.repo / "private"
        self.outer.mkdir()
        (self.outer / "AGENTS.md").write_text("Local workspace rules", encoding="utf-8")
        self.repo = make_repo(self.outer)
        workspace.bind(self.ctx().common_dir, str(self.outer))

    def test_a_nested_folder_cannot_file_in_its_parent(self):
        with mock.patch("os.getcwd", return_value=str(self.outer)):
            self.assertEqual(defects.OFF, defects.mode(self.parent))
            with mock.patch.object(defects, "_file") as file:
                defects.record(self.parent, "gate", ValueError("unavailable"))
                file.assert_not_called()

    def test_merge_help_never_requests_publication(self):
        self.assert_let_through(self.codex("pre-tool", "PreToolUse.Bash.json",
                                          tool_input={"command": "glab mr merge --help"}))

    def test_explicit_external_merge_targets_cannot_use_the_local_grant(self):
        for name, tool in (("Bash", {"command": "glab mr merge 7 --repo beta/other"}),
                           ("mcp__gitlab__merge_merge_request", {"project_id": "beta/other"})):
            proc = self.codex("pre-tool", "PreToolUse.Bash.json", tool_name=name, tool_input=tool)
            self.assert_refused(proc, "checkout")


class TestFailedStart(ReviewCase):
    def test_a_manual_diff_id_cannot_restore_an_unrecorded_reviewer(self):
        self.ready()
        with mock.patch.object(mergecheck, "note_the_diff", return_value=False):
            brief = mergecheck.note_a_review(self.ctx(), "independent-reviewer", "agent")
        self.assertIn("fresh reviewer", brief)
        self.assertIn("without a verdict", brief)
