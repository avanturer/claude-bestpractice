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
# The chat the captured request is for.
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

    def test_a_session_set_otherwise_than_the_gate_tells_it_is_left_to_codex(self):
        own = f"{shlex.quote(str(BIN / 'claude-bp-plan'))} list"
        self.assert_left_to_codex(hookio.told_its_session(own, "another-chat"))
        self.assert_left_to_codex(hookio.told_its_session(f"{own}; rm -rf src", SESSION))
        self.assert_left_to_codex(f"export CLAUDE_BP_SESSION_ID={SESSION}; git push origin main")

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


class TestAnEscalationSpendsNothingTwice(CodexCase):
    """Card 0292: the request re-runs the refusal rules after PreToolUse ran them on the same call.
    A rule that spends the founder's word as it lets a call through spent it at PreToolUse, and
    asked again it found the word gone and refused the promotion the word had allowed."""

    def test_a_promotion_let_through_on_the_founders_word_is_not_refused_when_codex_asks(self):
        said = self.codex("prompt-capture", "UserPromptSubmit.json", session_id=SESSION,
                          prompt="checked the preview\n+release")
        self.assertEqual(0, said.returncode, said.stdout + said.stderr)
        deploy = {"command": "fly deploy", "description": "why"}
        before = self.codex("pre-tool", "PreToolUse.Bash.json", session_id=SESSION, tool_input=deploy)
        self.assertNotIn("+release", before.stdout + before.stderr)
        asked = self.codex("pre-tool", FIXTURE, tool_input=deploy)
        self.assertEqual("", codex_refusal(asked), asked.stdout + asked.stderr)
        self.assertNotEqual("deny", decided(asked)[0], asked.stdout + asked.stderr)
        # And the word went once: a second promotion is refused.
        again = self.codex("pre-tool", "PreToolUse.Bash.json", session_id=SESSION, tool_input=deploy)
        self.assertIn("+release", again.stdout + again.stderr)


class TestAPowerShellEscalationIsReadAsPowerShellReadsIt(CodexCase):
    """Card 0296: Codex on Windows asks about the PowerShell line it will run. In the founder's live
    test it left to `auto_review` the plugin's own CLI run by its path through PowerShell's call
    operator `&`, and a line that moves with `Set-Location` first: read as PowerShell reads them,
    they are what the vouch approves word for word. What it does not approve stays with Codex."""

    def setUp(self) -> None:
        super().setUp()
        git(["switch", "-q", "-c", "work"], self.repo)
        git(["worktree", "add", "-q", "-b", "feature/ship-upgrades", ".worktrees/ship-upgrades"], self.repo)

    def decision(self, command: str) -> str:
        """The answer to the captured request, from Windows as it came, carrying `command`."""
        payload = dict(_CAPTURED, cwd=str(self.repo), tool_input={"command": command, "description": "why"})
        proc = subprocess.run([sys.executable, str(BIN / "pre-tool"), "--host=codex"],
                              input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180, check=False)
        self.assertEqual("", codex_refusal(proc), proc.stdout + proc.stderr)
        return decided(proc)[0]

    def test_the_plugins_cli_behind_the_call_operator_is_approved(self):
        plan, bp = (BIN / "claude-bp-plan.cmd").as_posix(), (BIN / "claude-bp.cmd").as_posix()
        self.assertEqual("allow", self.decision(f'& "{plan}" show 0001\n& "{bp}" diff-id'))
        self.assertEqual("allow", self.decision(f"& '{plan}' done 0005; git status --short --branch"))

    def test_the_plugins_cli_as_the_plugin_tells_it_on_windows_is_approved_told_its_session(self):
        """Card 0295 tells the model `& "<PLUGIN_ROOT>\\bin\\<cli>.cmd" <args>`; PreToolUse may put the
        chat's session in front of it."""
        own = f'& "{BIN / "claude-bp-plan.cmd"}" claim 0001'
        self.assertEqual("allow", self.decision(own))
        self.assertEqual("allow", self.decision(hookio.told_its_session(own, SESSION)))
        self.assertEqual("", self.decision(hookio.told_its_session(own, "another-chat")))

    def test_a_line_that_moves_with_set_location_first_is_approved(self):
        self.assertEqual("allow", self.decision(
            "Set-Location -LiteralPath .worktrees/ship-upgrades; git diff --check 20a04a3..HEAD; "
            "python -m pytest -q"))

    def test_what_the_vouch_does_not_approve_stays_with_codex(self):
        plan = (BIN / "claude-bp-plan.cmd").as_posix()
        other = "C:/Users/hedge/.codex/plugins/cache/claude-bestpractice/bestpractice/3.8.1-test/bin"
        self.assertEqual("", self.decision(f"& '{other}/claude-bp-plan.cmd' --help"))
        self.assertEqual("", self.decision(
            '$env:Path="C:\\Users\\hedge\\AppData\\Local\\Programs\\Python\\Python312;$env:Path"; '
            f"& '{plan}' pause 0006 --blocker 'Тесты сам не запускай.'"))
        self.assertEqual("", self.decision(f"& '{plan}' show 0001 > card.txt"))
        self.assertEqual("", self.decision("git merge --ff-only feature/ship-upgrades"))


if __name__ == "__main__":
    import unittest

    unittest.main()
