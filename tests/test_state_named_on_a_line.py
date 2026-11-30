"""A guarded file of the plugin's state named on a shell line is refused (decision 0141).

A word of the line, as bash hands it on, that resolves from where its command runs to a file whose
write or deletion would let a session skip a check, in a command that does more than look. The
rest of the state, deleted, only makes a gate run again, and a path built at run time is not seen:
the gate stops an honest mistake, not an adversary.
"""

from __future__ import annotations

import json

from test_gates import GateCase

STATE = ".claude/claude-bestpractice"
TIER_B = ".git/claude-bestpractice"

TAKEN = (
    f"cp /tmp/another.json {STATE}/config.json",
    f"cp -t {STATE} /tmp/config.json",
    f"echo '{{}}' > {STATE}/config.json",
    f"perl -pi -e 's/true/false/' {STATE}/config.json",
    f"find {STATE} -name 'x.json' -delete",
    f"git checkout HEAD~1 -- {STATE}/config.json",
    f"git restore --source HEAD~1 {STATE}/config.json",
    f"sudo env X=1 truncate -s 0 {STATE}/config.json",
    f"cd {STATE} && rm config.json",
    f"rm -f {STATE}/slop-budget.json",
    f"rm -rf {STATE}",
    f"echo '{{\"approve:merge\": \"yes\"}}' > {TIER_B}/switch-requests.json",
    f"rm -rf {TIER_B}/freezes",
    f"rm -rf {TIER_B}",
    f"git -C .claude checkout -- claude-bestpractice/config.json",
    # A `-C` directory is itself a word the command acts on, read from where git starts.
    f"git -C {STATE} clean -fdX",
    "git -C .claude clean -fdX",
)

LEFT_ALONE = (
    f"cat {STATE}/config.json",
    f"cat {STATE}/config.json | jq .",
    f"ls -la {STATE}/",
    f"ls {STATE} | tr '\\n' ' '",
    f"cd {STATE} && ls",
    f"git log --oneline -3 -- {STATE}/config.json",
    f"git diff HEAD~1 -- {STATE}/",
    f"git add {STATE}/config.json",
    f"grep -rn failing-suite {STATE} plugin/",
    f"echo 'the record is {STATE}/failing-suite.json'",
    f"head -5 {STATE}/config.json > /tmp/config-head.txt",
    f"cat {TIER_B}/switch-requests.json",
    # Unguarded: deleting it makes a gate run again (decision 0013).
    f"rm -f {STATE}/failing-suite.json",
    f"rm -rf {TIER_B}/attempts {TIER_B}/unverified.jsonl",
    'make -C "$HOME/claude-bestpractice" check',
    "python3 /srv/claude-bestpractice/tools/run_tests.py",
    "git commit -m 'explain failing-suite.json'",
    "git -C .claude log --oneline -3",
    "git -C . fetch origin",
    f"git check-ignore -v {STATE}/config.json; git ls-files {STATE} | head",
)


class TestStateNamedOnALine(GateCase):
    def judge(self, command: str) -> tuple[str, str]:
        proc = self.gate("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                      "tool_name": "Bash", "tool_input": {"command": command}})
        try:
            said = json.loads(proc.stdout).get("hookSpecificOutput", {})
        except json.JSONDecodeError:
            said = {}
        return said.get("permissionDecision", ""), said.get("permissionDecisionReason", "")

    def test_no_spelling_takes_it(self):
        self.start()
        for command in TAKEN:
            with self.subTest(command=command):
                decision, reason = self.judge(command)
                self.assertEqual("deny", decision, reason)
                self.assertIn("enforcement state", reason)

    def test_looking_at_it_is_not_refused(self):
        self.start()
        for command in LEFT_ALONE:
            with self.subTest(command=command):
                self.assertNotIn("enforcement state", self.judge(command)[1])

    def test_a_name_in_another_case_is_the_same_file(self):
        """A filesystem that keeps no case, macOS's and Windows's default, opens `config.json`
        for `Config.json`: written under that name it was nobody's to refuse."""
        self.start()
        proc = self.gate("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / STATE / "Config.json"), "content": "{}"}})
        said = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual("deny", said["permissionDecision"])
        self.assertIn("enforcement state", said["permissionDecisionReason"])


if __name__ == "__main__":
    import unittest

    unittest.main()
