"""Card 0295: under Codex on Windows every command the plugin tells the model is one PowerShell runs.

A live Codex 0.177.4 session on Windows was told `vbw-plan pause 0003 --blocker "…"` by the
Stop gate and `vbw-report defect <<'EOF'` by a refusal's footer. Neither ran: the CLIs are on
no PATH of Codex's PowerShell, a heredoc is bash, and the `.cmd` shim by its full path found no
Python the sandbox user may read. What ran, after four probing calls, was the shim by its full path,
called with `&` and run escalated. Codex's start told the model to use `EnterWorktree`, a tool
Codex does not have. Claude Code, and Codex elsewhere, are told what they were.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest

from helpers import BIN
from test_codex_gates_answer_as_codex_reads import FIXTURES, TOKEN, CodexCase
from test_codex_powershell_writes import PowerShellCase

from vibecode_bestway import defects, hookio, hostos

# The Stop gate's words in the live session (s6a-red.rollout.jsonl), as it said them.
STOP_SAID = ("If the founder asked to stop before this is finished, pause the card with their words "
             "as the blocker. A pause claims nothing is done, so nothing is run for it until the "
             "card is claimed and finished again:\n"
             "  vbw-plan pause 0003 --blocker \"<the founder's words>\"\n\n"
             "Your description of what you did is not evidence and was not read.")


def shim(cli: str) -> str:
    return f'& "{BIN / (cli + ".cmd")}"'


class TestPowerShellRunsWhatItIsTold(unittest.TestCase):
    def test_a_stop_gates_command_names_the_shim_by_its_full_path(self):
        said = hookio.as_powershell_runs_it(STOP_SAID)
        self.assertIn(f"  {shim('vbw-plan')} pause 0003 --blocker \"<the founder's words>\"",
                      said)
        self.assertNotIn(" vbw-plan pause", said)

    def test_a_report_is_an_argument_not_a_heredoc(self):
        footer = "".join(f"    {line}\n" for line in defects.HOW_TO_REPORT.splitlines())
        said = hookio.as_powershell_runs_it(footer)
        self.assertEqual(f"    {shim('vbw-report')} defect '{defects.REPORT_PLACEHOLDER}'\n", said)

    def test_what_names_no_command_of_the_plugin_is_left_as_it_is(self):
        for text in ("see .claude/vibecode-bestway/config.json", "bin\\vbw-plan.cmd",
                     "vbw-nosuchcli add x", "VBW_SESSION_ID"):
            with self.subTest(text=text):
                self.assertEqual(text, hookio.as_powershell_runs_it(text))


class TestARefusalUnderCodexOnWindows(PowerShellCase):
    relax_git_policy = False

    def test_a_planner_without_a_card_on_the_board_gets_both_launchers_and_its_tree(self):
        payload = json.loads((FIXTURES / "SubagentStart.json").read_text(encoding="utf-8"))
        payload.update(cwd=str(self.repo), agent_type="planner")
        proc = subprocess.run([sys.executable, str(BIN / "subagent-brief"), "--host=codex"],
                              input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180, check=False)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        lead, _, data = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"].partition(
            hookio.PROVENANCE)
        for cli in ("vbw", "vbw-plan"):
            self.assertIn(shim(cli), lead)
        self.assertEqual(1, lead.count("require_escalated"))
        self.assertIn(payload["agent_id"].replace("-", "")[-16:], data)

    def test_its_footer_runs_in_powershell_escalated(self):
        proc = self.pwsh(f'Set-Content -Path .env -Value "GITHUB_TOKEN={TOKEN}"')
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)
        reason = self.hook_reason(proc)
        self.assertIn(f"{shim('vbw-report')} defect '", reason)
        self.assertNotIn("<<'EOF'", reason)
        self.assertIn("require_escalated", reason)

    def test_the_start_names_no_enterworktree(self):
        """The real start's payload, its rollout under `C:\\Users\\...`, in a main checkout."""
        payload = json.loads((FIXTURES / "SessionStart.json").read_text(encoding="utf-8"))
        payload.update(cwd=str(self.repo))
        proc = subprocess.run([sys.executable, str(BIN / "session-start"), "--host=codex"],
                              input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180, check=False)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        said = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("worktree:", said)
        self.assertNotIn("EnterWorktree", said)


class TestElsewhereNothingChanges(CodexCase):
    @unittest.skipIf(hostos.windows(), "Windows runs the PowerShell launchers")
    def test_a_posix_writer_can_find_the_installed_commands_without_path(self):
        proc = self.codex("subagent-brief", "SubagentStart.json", agent_type="implementer")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        lead = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"].split(hookio.PROVENANCE)[0]
        self.assertIn(str(BIN), lead)
        self.assertNotIn(".cmd", lead)
        self.assertNotIn("require_escalated", lead)

    def test_a_codex_refusal_on_a_posix_host_keeps_its_heredoc(self):
        proc = self.codex("pre-tool", "PreToolUse.Bash.json",
                          tool_input={"command": f'echo "GITHUB_TOKEN={TOKEN}" > .env'})
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)
        self.assertIn("vbw-report defect <<'EOF'", self.hook_reason(proc))


if __name__ == "__main__":
    unittest.main()
