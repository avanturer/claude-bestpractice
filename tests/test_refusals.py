"""A block from this plugin is the session's to resolve, never the founder's to hear first.

Both halves are proven through the real executables: the instruction attached to the
refusal, and the Stop gate that refuses a turn which ended on a block nothing was done
about. A rule that only holds in the message text is a rule the model may read; this one
has a gate under it.
"""

from __future__ import annotations

import json
import unittest

from helpers import BIN, RepoCase, sid

from claude_bestpractice import defects, sessions


class RefusalCase(RepoCase):
    def start(self, session_id: str = "s1"):
        return self.run_hook(
            "session-start",
            {"session_id": session_id, "hook_event_name": "SessionStart", "source": "startup"},
        )

    def refused_write(self, session_id: str = "s1"):
        """A write with a credential in it — refused by a rule nobody argues with."""
        return self.run_hook("pre-tool", {
            "session_id": session_id,
            "hook_event_name": "PreToolUse",
            "tool_name": "Write",
            "tool_input": {
                "file_path": str(self.repo / "src" / "config.py"),
                "content": 'API_TOKEN = "' + "ghp" + "_" + "Zr8Kq2Wm5Np7Tx3Lv9BcXa4Yd6Fh1Jk0Qs5U" + '"\n',
            },
        })

    def write_to_protected_state(self, session_id: str = "s1"):
        """A refusal that genuinely waits on a person: the config is the founder's file."""
        return self.run_hook("pre-tool", {
            "session_id": session_id,
            "hook_event_name": "PreToolUse",
            "tool_name": "Write",
            "tool_input": {
                "file_path": str(self.repo / ".claude" / "claude-bestpractice" / "config.json"),
                "content": "{}",
            },
        })

    def stop(self, session_id: str = "s1"):
        return self.run_hook("evidence-gate", {
            "session_id": session_id, "hook_event_name": "Stop", "stop_hook_active": False,
        })

    def reason(self, proc) -> str:
        if not proc.stdout.strip():
            return ""
        return json.loads(proc.stdout).get("hookSpecificOutput", {}).get(
            "permissionDecisionReason", ""
        )

    def record(self, session_id: str = "s1"):
        return sessions.get(self.ctx(), sid(self.repo, session_id))

    def run_cli(self, name: str, *args: str):
        import subprocess
        import sys

        return subprocess.run(
            [sys.executable, str(BIN / name), *args],
            capture_output=True, text=True, cwd=str(self.repo), timeout=180,
        )


class TheRefusalSaysWhoseItIs(RefusalCase):
    def test_a_refusal_carries_the_standing_instruction(self):
        self.start()
        why = self.reason(self.refused_write())

        self.assertIn("A GATE refused this, not the founder", why)
        self.assertIn("claude-bp-report defect", why)

    def test_the_way_out_it_names_is_a_command_that_runs(self):
        """Card 0067: three refusals sent the session to a command that does not exist.
        A named escape that errors is worse than none, so the escape is executed here."""
        proc = self.run_cli(
            "claude-bp-report", "defect",
            "the path gate read an SQL operator as a redirect and refused a psql call",
            "--gate", "pre-tool",
        )
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertEqual(1, len(defects.unsent(self.ctx())))

    def test_a_report_that_says_nothing_is_not_recorded(self):
        """And the exit code says so. It was 0, which a session reads as "filed"."""
        proc = self.run_cli("claude-bp-report", "defect", "broken")
        self.assertEqual(1, proc.returncode)
        self.assertIn("say what was refused", proc.stdout)
        self.assertEqual([], defects.unsent(self.ctx()))

    def test_a_refusal_the_founder_owns_carries_no_instruction(self):
        """`protect_trunk` and the merge approval genuinely wait on a person. Telling a
        session to resolve those itself would be this plugin arguing with decision 0006.
        """
        self.start()
        why = self.reason(self.write_to_protected_state())
        self.assertIn("enforcement state", why)
        self.assertNotIn("A GATE refused this, not the founder", why)


class TheTurnEndsOnARefusalUnasked(RefusalCase):
    """A refusal already says what to do. The Stop gate asked again, once, of every turn that
    ended on one (decision 0014's second half); it is gone (decision 0144)."""

    def test_a_turn_that_ends_on_a_refusal_ends(self):
        self.start()
        self.refused_write()

        proc = self.stop()
        self.assertNotEqual(2, proc.returncode, proc.stderr)
        self.assertNotIn("nothing was done about", proc.stderr)


if __name__ == "__main__":
    unittest.main()
