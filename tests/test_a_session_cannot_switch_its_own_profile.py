"""Card 0220, found at integration: a session cannot drop full's gates by switching its own clone.

The profile decides which gates run (decision 0197), so it is the founder's to switch. Two ways round
that were open: Tier B `profile.json` written directly (a Write, an `echo >`, a `tee`), and
`claude-bp profile lite` run with `CLAUDECODE` stripped (`env -u CLAUDECODE …`), where the command
itself can no longer tell it runs under Claude Code. pre-tool refuses both: the file is guarded Tier B
state, and a shell line that runs `claude-bp profile <name>`, in any shape the shell reader knows, is
let through only on the founder's own line `profile <name>`. The founder's terminal never passes
through pre-tool, so it needs nothing.
"""

from __future__ import annotations

import json

from test_gates import GateCase

from claude_bestpractice import store

TIER_B = ".git/claude-bestpractice"

SWITCHES = (
    "claude-bp profile lite",
    "env -u CLAUDECODE claude-bp profile lite",
    "CLAUDECODE= claude-bp profile lite",
    "bash -c 'env -u CLAUDECODE claude-bp profile lite'",
    "sh -c \"cd /tmp && claude-bp profile lite\"",
    "(env -u CLAUDECODE claude-bp profile lite)",
    "if true; then claude-bp profile lite; fi",
    "python3 /home/x/.claude/plugins/cache/claude-bestpractice/bestpractice/2.32.0/bin/claude-bp profile lite",
    "git status && env -i PATH=$PATH claude-bp profile lite",
)

WRITES = (
    f"echo '{{\"profile\": \"lite\"}}' > {TIER_B}/profile.json",
    f"printf '%s' '{{\"profile\": \"lite\"}}' | tee {TIER_B}/profile.json",
    f"rm -f {TIER_B}/profile.json",
)

LEFT_ALONE = (
    "claude-bp profile",
    "env -u CLAUDECODE claude-bp profile",
    "claude-bp status",
    f"cat {TIER_B}/profile.json",
    "echo 'run claude-bp profile lite from a terminal'",
    "grep -rn 'claude-bp profile lite' README.md",
    "git status",
)


class ProfileGateCase(GateCase):

    def judge(self, tool: str, tool_input: dict) -> tuple[str, str]:
        proc = self.gate("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                      "tool_name": tool, "tool_input": tool_input})
        try:
            said = json.loads(proc.stdout).get("hookSpecificOutput", {})
        except json.JSONDecodeError:
            said = {}
        return said.get("permissionDecision", ""), said.get("permissionDecisionReason", "")

    def shell(self, command: str) -> tuple[str, str]:
        return self.judge("Bash", {"command": command})

    def say(self, line: str) -> None:
        """The founder's message, as `prompt-capture` hears it."""
        proc = self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                            "prompt": line})
        self.assertEqual(0, proc.returncode, proc.stderr)


class TestTheProfileFileIsGuarded(ProfileGateCase):

    def test_a_write_tool_cannot_write_it(self):
        self.start()
        target = store.tier_b(self.ctx(), "profile.json")
        decision, reason = self.judge("Write", {"file_path": str(target),
                                                "content": '{"profile": "lite"}'})
        self.assertEqual("deny", decision, reason)
        self.assertIn("enforcement state", reason)

    def test_no_shell_write_takes_it(self):
        self.start()
        for command in WRITES:
            with self.subTest(command=command):
                decision, reason = self.shell(command)
                self.assertEqual("deny", decision, reason)
                self.assertIn("enforcement state", reason)


class TestOnlyTheFoundersLineSwitches(ProfileGateCase):

    def test_a_switch_in_any_shape_is_refused_unasked(self):
        self.start()
        for command in SWITCHES:
            with self.subTest(command=command):
                decision, reason = self.shell(command)
                self.assertEqual("deny", decision, reason)
                self.assertIn("profile lite", reason)

    def test_the_founders_line_lets_that_switch_through(self):
        self.start()
        self.say("profile lite")
        for command in SWITCHES:
            with self.subTest(command=command):
                decision, reason = self.shell(command)
                self.assertNotEqual("deny", decision, reason)

    def test_the_line_for_one_profile_does_not_switch_to_the_other(self):
        self.start()
        self.say("profile full")
        decision, reason = self.shell("env -u CLAUDECODE claude-bp profile lite")
        self.assertEqual("deny", decision, reason)
        self.assertIn("profile lite", reason)
        decision, reason = self.shell("env -u CLAUDECODE claude-bp profile full")
        self.assertNotEqual("deny", decision, reason)

    def test_under_lite_the_way_back_needs_the_line_too(self):
        self.start()
        store.write_json(store.tier_b(self.ctx(), "profile.json"), {"profile": "lite"})
        decision, reason = self.shell("env -u CLAUDECODE claude-bp profile full")
        self.assertEqual("deny", decision, reason)
        self.assertIn("profile full", reason)

    def test_a_look_and_unrelated_lines_pass(self):
        self.start()
        for command in LEFT_ALONE:
            with self.subTest(command=command):
                decision, reason = self.shell(command)
                self.assertNotEqual("deny", decision, reason)
