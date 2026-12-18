"""Cross-host probes for the review and publication decisions made in a linked checkout."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from unittest import mock

from helpers import BIN, gate_module, make_repo
from test_a_review_counts_by_the_diff_it_names import ReviewCase
from test_codex_gates_answer_as_codex_reads import CodexCase

from vibecode_bestway import defects, hookio, mergecheck, workspace


class TestReviewRegistration(ReviewCase):
    def test_read_only_storage_never_promises_a_registered_id(self):
        self.ready()
        state = mergecheck._reviews_file(self.ctx(), "feat/x")
        state.parent.mkdir(parents=True, exist_ok=True)
        # A directory where the file belongs reproduces a denied write even as root or on Windows.
        state.mkdir()
        proc = subprocess.run(
            [sys.executable, str(BIN / "vbw"), "diff-id"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertNotEqual(0, proc.returncode)
        self.assertEqual("", proc.stdout)
        self.assertIn("register", proc.stderr.lower())
        self.assertNotIn("Traceback", proc.stderr)
        state.rmdir()
        self.assertIn("The current diff", self.brief("a1"))

    def test_a_reviewer_is_warned_when_its_start_cannot_be_saved(self):
        self.ready()
        with mock.patch.object(mergecheck, "note_the_diff", return_value=False):
            brief = mergecheck.note_a_review(self.ctx(), "independent-reviewer", "a1")
        self.assertIn("register", brief.lower())
        self.assertNotIn("The current diff", brief)
        self.assertIn("vbw diff-id", brief)

    def test_mac_role_commands_use_the_running_interpreter(self):
        brief = gate_module("subagent-brief")
        event = hookio.HookEvent({"agent_type": "independent-reviewer", "cwd": "/example/repo"})
        with (
            mock.patch.object(hookio, "codex", return_value=True),
            mock.patch.object(sys, "platform", "darwin"),
        ):
            text = brief._lead(event)
        self.assertIn(sys.executable, text)
        self.assertIn(str(BIN / "vbw"), text)


class TestLinkedActions(CodexCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"CODEX_HOME": str(self.tmp / "private")})
        env.start()
        self.addCleanup(env.stop)
        self.outer = self.tmp / "work"
        self.outer.mkdir()
        (self.outer / "AGENTS.md").write_text("Local workspace rules", encoding="utf-8")
        self.repo = make_repo(self.outer)
        workspace.bind(self.ctx().common_dir, str(self.outer))

    def test_codex_status_distinguishes_the_current_scope_from_hook_execution(self):
        def status(folder):
            with mock.patch.dict(
                os.environ, {"PATH": os.path.dirname(shutil.which("git")), "CODEX_CLI_PATH": ""}
            ):
                return subprocess.run(
                    [sys.executable, str(BIN / "vbw"), "codex", "status"],
                    cwd=folder,
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=True,
                ).stdout

        self.assertIn("workspace: not linked", status(make_repo(self.tmp, name="unrelated")))
        self.assertIn("outside Git", status(self.outer))
        linked = status(self.repo)
        self.assertIn(str(self.outer.resolve()), linked)
        self.assertIn("profile: ", linked)
        self.assertIn("hook execution: unverified", linked)

    def tool(self, line, name="Bash"):
        return self.codex(
            "pre-tool",
            "PreToolUse.Bash.json",
            session_id="office",
            tool_name=name,
            tool_input={"command": line},
        )

    def say(self, text, chat="office"):
        proc = self.codex("prompt-capture", "UserPromptSubmit.json", session_id=chat, prompt=text)
        self.assertEqual(0, proc.returncode, proc.stderr)

    def approve_publication(self, line, name):
        proc = self.tool(line, name)
        self.assert_refused(proc, "+publish ")
        self.say(re.search(r"\+publish [a-f0-9]{12}", self.hook_reason(proc)).group())

    def test_linked_reports_never_enter_a_shared_send_queue(self):
        ctx = self.ctx()
        with (
            mock.patch.object(defects, "from_a_release", return_value=True),
            mock.patch.object(defects, "gh_account", return_value=defects.REPORT_REPO.split("/")[0]),
        ):
            self.assertEqual(defects.OFF, defects.mode(ctx))
            self.configure(report_defects="auto")
            self.assertEqual(defects.OFF, defects.mode(ctx))
            with mock.patch("os.getcwd", return_value=str(self.outer)):
                self.assertEqual(defects.OFF, defects.mode(None))
            self.repo = make_repo(self.tmp, name="unrelated")
            self.assertEqual(defects.AUTO, defects.mode(self.ctx()))

    def test_report_sender_is_refused_before_any_own_command_approval(self):
        for command in ("vbw-report send", "vbw-report.cmd send", 'python3 "bin/vbw-report" send'):
            self.assert_refused(self.tool(command), "report")
        proc = subprocess.run(
            [sys.executable, str(BIN / "vbw-report"), "send"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertIn("off", proc.stdout)

    def test_gitlab_publication_is_not_merge_consent(self):
        for line, name in (
            ("glab mr merge 7", "Bash"),
            ("glab mr merge 7 --yes", "Bash"),
            ("merge", "mcp__gitlab__merge_merge_request"),
        ):
            self.say("+merge", "someone-else")
            self.approve_publication(line, name)
            self.assert_refused(self.tool(line, name), "+merge")
            self.say("+merge")
            self.approve_publication(line, name)
            self.assert_let_through(self.tool(line, name))
            self.approve_publication(line, name)
            self.assert_refused(self.tool(line, name), "+merge")
        self.assert_let_through(self.tool("glab mr view 7"))


class TestOwnerContinuity(CodexCase):
    def test_lead_keeps_shared_writes_together_across_rounds_and_restarts(self):
        for source in ("startup", "resume", "compact"):
            proc = self.codex("session-start", "SessionStart.json", source=source)
            self.assertEqual(0, proc.returncode, proc.stderr)
            lead = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
            policy = " ".join(lead.split(hookio.PROVENANCE)[0].lower().split())
            self.assertIn("same files", policy)
            self.assertIn("same owner", policy)
            self.assertIn("reuse", policy)
            self.assertIn("followup_task", policy)
            self.assertIn("after a clean review", policy)

    def test_an_owner_does_not_get_told_to_start_more_implementers(self):
        brief = gate_module("subagent-brief")
        event = hookio.HookEvent({"agent_type": "implementer", "cwd": str(self.repo)})
        for codex in (True, False):
            with mock.patch.object(hookio, "codex", return_value=codex):
                lead = brief._lead(event)
            self.assertNotIn("owners use", lead.lower())
            self.assertIn("lead assigns", lead.lower())
