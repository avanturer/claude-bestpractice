"""Card 0283: Codex asks its PermissionRequest hooks before its reviewer whenever the sandbox holds a
shell call back (a commit writes `.git`, a push or `gh` needs the network, a plugin CLI writes its
state under `.git`), and a hook's allow approves the call outright (`codex-rs/core/src/tools/approvals.rs`).

`pre-tool --host=codex` answers there: allow what the vouch Claude Code's `allow_tool` carries vouches
for, plus a push of a branch other than the trunk to a remote this clone names, once every refusal
rule of the gate has let the call through; a refusal rule's reason as a deny; nothing otherwise, which
leaves the call to Codex's `auto_review`. Codex 0.177.4 refuses `updatedInput`, `updatedPermissions`
and `interrupt` in this answer, and `continue: false`, `stopReason` and `suppressOutput`
(`codex-rs/hooks/src/engine/output_parser.rs`, `schema.rs`).
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys

from claude_bestpractice import hookio
from helpers import BIN, git
from test_codex_gates_answer_as_codex_reads import FIXTURES, UNIVERSAL, CodexCase
from test_codex_gates_answer_as_codex_reads import codex_refusal as exit_refusal

FIXTURE = "PermissionRequest.json"
# The chat the captured request is for, and its rollout under `C:\\Users\\...`: Codex on Windows,
# which runs a shell line in PowerShell.
_CAPTURED = json.loads((FIXTURES / FIXTURE).read_text(encoding="utf-8"))
SESSION = _CAPTURED["session_id"]


def codex_refusal(proc: subprocess.CompletedProcess) -> str:
    """Why Codex 0.177.4 would count this PermissionRequest answer as a failed hook, "" when it
    takes it. An exit or an empty stdout reads as at every event."""
    if proc.returncode != 0 or not proc.stdout.strip():
        return exit_refusal("PermissionRequest", proc)
    try:
        said = json.loads(proc.stdout)
    except ValueError:
        return "stdout is not JSON"
    if not isinstance(said, dict) or set(said) - UNIVERSAL - {"hookSpecificOutput"}:
        return f"keys Codex does not parse for PermissionRequest: {said}"
    if said.get("continue") is False or "stopReason" in said or said.get("suppressOutput"):
        return "continue:false, stopReason or suppressOutput"
    return _decision_refusal(said.get("hookSpecificOutput"))


def _decision_refusal(specific: dict | None) -> str:
    if specific is None:
        return ""
    if set(specific) - {"hookEventName", "decision"} or specific.get("hookEventName") != "PermissionRequest":
        return f"hookSpecificOutput Codex does not parse here: {specific}"
    decision = specific.get("decision") or {}
    if set(decision) - {"behavior", "message"} or decision.get("behavior", "allow") not in ("allow", "deny"):
        return f"a decision Codex refuses: {decision}"
    return ""


def decided(proc: subprocess.CompletedProcess) -> tuple[str, str]:
    """The behaviour Codex reads off the answer and its message; ("", "") for no decision."""
    if proc.returncode == 2:
        return "deny", proc.stderr
    if not proc.stdout.strip():
        return "", ""
    decision = (json.loads(proc.stdout).get("hookSpecificOutput") or {}).get("decision") or {}
    return str(decision.get("behavior") or ""), str(decision.get("message") or "")


class TestAnEscalationTheGateVouchesForIsApproved(CodexCase):
    def setUp(self) -> None:
        super().setUp()
        remote = self.tmp / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True, capture_output=True)
        git(["remote", "add", "origin", str(remote)], self.repo)
        git(["switch", "-q", "-c", "feature"], self.repo)

    def asked(self, command: str, **changed) -> subprocess.CompletedProcess:
        proc = self.codex("pre-tool", FIXTURE, tool_input={"command": command, "description": "why"},
                          **changed)
        self.assertEqual("", codex_refusal(proc), proc.stdout + proc.stderr)
        return proc

    def asked_on_windows(self, command: str) -> subprocess.CompletedProcess:
        """`asked` with the captured rollout path, under `C:\\Users\\...`: Codex on Windows."""
        payload = {**_CAPTURED, "cwd": str(self.repo), "tool_input": {"command": command}}
        proc = subprocess.run([sys.executable, str(BIN / "pre-tool"), "--host=codex"],
                              input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180, check=False)
        self.assertEqual("", codex_refusal(proc), proc.stdout + proc.stderr)
        return proc

    def assert_approved(self, command: str) -> None:
        proc = self.asked(command)
        self.assertEqual("allow", decided(proc)[0], proc.stdout + proc.stderr)

    def assert_left_to_codex(self, command: str) -> None:
        proc = self.asked(command)
        self.assertEqual(("", ""), decided(proc), proc.stdout + proc.stderr)

    def test_a_commit_in_the_session_tree_is_approved(self):
        self.assert_approved("git commit -m 'work'")

    def test_a_push_of_a_branch_other_than_the_trunk_is_approved(self):
        self.assert_approved("git push -u origin feature")
        self.assert_approved("git push -u origin HEAD")

    def test_opening_a_pull_request_is_approved(self):
        self.assert_approved("gh pr create --fill")

    def test_a_command_of_the_plugin_is_approved(self):
        # By its path in this install: a `claude-bp-plan` on PATH may be another install's.
        own = f"{shlex.quote(str(BIN / 'claude-bp-plan'))} list"
        self.assert_approved(own)
        # As Codex asks it: PreToolUse's `updatedInput` is applied first, so the line carries the
        # session the gate told it.
        self.assert_approved(hookio.told_its_session(own, SESSION))
        proc = self.asked_on_windows(hookio.told_its_session(own, SESSION))
        self.assertEqual("allow", decided(proc)[0], proc.stdout + proc.stderr)

    def test_a_session_set_otherwise_than_the_gate_tells_it_is_left_to_codex(self):
        own = f"{shlex.quote(str(BIN / 'claude-bp-plan'))} list"
        self.assert_left_to_codex(hookio.told_its_session(own, "another-chat"))
        self.assert_left_to_codex(hookio.told_its_session(f"{own}; rm -rf src", SESSION))
        self.assert_left_to_codex(f"export CLAUDE_BP_SESSION_ID={SESSION}; git push origin main")

    def test_on_windows_a_line_powershell_reads_as_more_commands_is_left_to_codex(self):
        # A backslash escapes nothing in PowerShell: the quote closes, and two more commands run.
        line = 'git commit -m "y\\" ; Remove-Item -Recurse -Force C:\\Users\\f\\.ssh ; \\""'
        proc = self.asked_on_windows(line)
        self.assertEqual(("", ""), decided(proc), proc.stdout + proc.stderr)

    def test_on_windows_a_commit_both_shells_read_alike_is_approved(self):
        proc = self.asked_on_windows("git commit -m 'work'")
        self.assertEqual("allow", decided(proc)[0], proc.stdout + proc.stderr)

    def test_a_push_to_the_trunk_is_left_to_codex(self):
        self.assert_left_to_codex("git push origin main")
        self.assert_left_to_codex("git push origin HEAD:main")
        self.assert_left_to_codex("git push --force origin feature")

    def test_a_push_to_an_address_no_remote_of_this_clone_names_is_left_to_codex(self):
        self.assert_left_to_codex("git push https://example.com/elsewhere.git feature")

    def test_the_network_call_codex_sent_is_left_to_codex(self):
        proc = self.codex("pre-tool", FIXTURE)
        self.assertEqual("", codex_refusal(proc), proc.stdout + proc.stderr)
        self.assertEqual(("", ""), decided(proc), proc.stdout + proc.stderr)

    def test_a_refusal_of_the_gate_is_a_denial_with_its_words(self):
        proc = self.asked("git push -u origin feature", agent_id="a1", agent_type="implementer")
        behavior, message = decided(proc)
        self.assertEqual("deny", behavior, proc.stdout + proc.stderr)
        self.assertIn("an implementer does not push", message)

    def test_under_lite_an_escalation_is_approved_as_under_full(self):
        (self.ctx().common_dir / "claude-bestpractice" / "profile.json").unlink()
        self.assert_approved("git commit -m 'work'")
        self.assert_approved("git push -u origin feature")
        self.assert_left_to_codex("git push origin main")

    def test_claude_code_still_leaves_a_push_to_its_own_permission_flow(self):
        proc = self.gate("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                      "tool_name": "Bash",
                                      "tool_input": {"command": "git push -u origin feature"}})
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertNotEqual("allow", self.hook_decision(proc), proc.stdout)


if __name__ == "__main__":
    import unittest

    unittest.main()
