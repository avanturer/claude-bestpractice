"""A redirect's target is read as the shell reads it, quotes and all.

The write scan read the command with its quoted spans blanked, so `> 'dir'/'f'.txt` left `/` for
the target pattern, and `/` is a parent of the plugin's state: a run of `tools/drill.py` whose
output went to the scratchpad was refused as a write to "the plugin's own enforcement state".
"""

from __future__ import annotations

from helpers import RepoCase

SCRATCH = "/tmp/claude-1000/-home-x-claude-bestpractice/abc/scratchpad"


class TestAQuotedRedirectNamesItsFile(RepoCase):
    def ask(self, line: str):
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "cwd": str(self.repo), "tool_input": {"command": line}})
        return self.hook_decision(proc), self.hook_reason(proc) or ""

    def setUp(self) -> None:
        super().setUp()
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        self.claim_a_task("s1", "x.py")

    def test_output_put_in_a_quoted_scratch_path_passes(self):
        line = (f"cd '{self.repo}'; python3 tools/drill.py '/home/x/clone' --out '{SCRATCH}'/'drill-yk'"
                f" --days 14 > '{SCRATCH}'/'drill-yk'.txt 2>&1; echo rc=$?")
        self.assertNotEqual("deny", self.ask(line)[0])

    def test_a_quoted_rm_operand_names_its_file(self):
        """Card 0109: `rm` read its operands off the blanked text, so `'<dir>'/x` was `/x`."""
        for line in ("rm -f '/tmp/x'/'y'", f"rm -rf '{SCRATCH}'/'drill-yk'"):
            self.assertNotEqual("deny", self.ask(line)[0], line)
        decision, reason = self.ask("rm -f '.git/claude-bestpractice'/sessions")
        self.assertEqual("deny", decision)
        self.assertIn(str(self.repo / ".git" / "claude-bestpractice" / "sessions"), reason)

    def test_the_state_is_still_refused(self):
        for line in ("rm -rf .git/claude-bestpractice/sessions",
                     "echo {} > '.git/claude-bestpractice'/'sessions/a.json'",
                     "echo {} > \"./.git/claude-bestpractice\"/'sessions/b.json'"):
            decision, reason = self.ask(line)
            self.assertEqual("deny", decision, line)
            self.assertIn("enforcement state", reason, line)
