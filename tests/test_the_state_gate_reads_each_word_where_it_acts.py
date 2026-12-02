"""Card 0050: what the reviews of 2.25.0 left in the state gate (decision 0141).

Four answers `plugin/bin/pre-tool` gave wrong on 2.29.4, each asked here as the harness asks it:

- A guarded file named glued to its long option (`git diff --output=<file>`,
  `sort --output=<file>`) is written, and was let through; the spaced spelling is refused.
- A redirection on a `git -C <dir>` line is opened by the shell, from where the shell stands, and
  was judged from `<dir>`: `git -C sub log > ../.claude/claude-bestpractice/config.json` writes
  outside the repository and was refused.
- An `O` inside the value an option takes stuck to it (`git log -SOME`, `git commit -m'Our
  change'`) was read as git's `-O` door, and a read of the state was refused.
- A `-C` directory holding the state, for a git subcommand that leaves every file of the working
  tree as it is (`fetch`, `push`), was refused as an act on the state.

Each test names what must stay as it is beside what the card changes, and lists every wrong answer.
"""

from __future__ import annotations

import json

from test_gates import GateCase

STATE = ".claude/claude-bestpractice"
TIER_B = ".git/claude-bestpractice"


class StateGateCase(GateCase):
    maxDiff = None

    def setUp(self) -> None:
        super().setUp()
        self.start()
        (self.repo / "sub").mkdir()

    def judge(self, command: str) -> tuple[str, str]:
        proc = self.gate("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                      "tool_name": "Bash", "tool_input": {"command": command}})
        try:
            said = json.loads(proc.stdout).get("hookSpecificOutput", {})
        except json.JSONDecodeError:
            said = {}
        return said.get("permissionDecision", ""), said.get("permissionDecisionReason", "")

    def wrong(self, refused: tuple[str, ...], let_through: tuple[str, ...]) -> list[str]:
        """Each command the gate answers otherwise than named, with what it said. One list, not
        subtests: a test whose subtests fail is still reported passed, and a freeze reads that."""
        out = []
        for command in refused:
            decision, reason = self.judge(command)
            if decision != "deny" or "enforcement state" not in reason:
                out.append(f"should be refused: {command} -> {decision or 'no answer'}")
        for command in let_through:
            decision, reason = self.judge(command)
            if decision == "deny":
                out.append(f"should go through: {command} -> {reason.splitlines()[0]}")
        return out


class TestAPathGluedToItsFlag(StateGateCase):
    def test_a_guarded_file_after_an_equals_sign_is_refused_as_the_spaced_one_is(self):
        self.assertEqual([], self.wrong(
            refused=(f"git diff --output {STATE}/config.json",
                     f"sort -o {STATE}/config.json /tmp/x",
                     f"git diff --output={STATE}/config.json",
                     f"git diff --output={STATE}/slop-budget.json",
                     f"git diff --output={TIER_B}/switch-requests.json",
                     f"sort --output={STATE}/config.json /tmp/x"),
            let_through=("git diff --output=/tmp/x.patch",
                         f"git log --format=%H -- {STATE}/config.json")))


class TestARedirectionAfterGitC(StateGateCase):
    def test_a_redirection_is_judged_from_where_the_shell_stands(self):
        self.assertEqual([], self.wrong(
            refused=(f"git -C sub log > {STATE}/config.json",
                     f"cd sub && git log > ../{STATE}/config.json"),
            let_through=(f"git -C sub log > ../{STATE}/config.json",
                         f"git -C sub log 2> ../{STATE}/config.json")))


class TestAStuckValueIsNoDoor(StateGateCase):
    def test_an_o_inside_a_value_stuck_to_its_option_is_not_git_s_o_door(self):
        self.assertEqual([], self.wrong(
            refused=(f"git grep -Otouch x -- {STATE}/config.json",
                     f"git grep -nO x -- {STATE}/config.json"),
            let_through=(f"git log -S OME -- {STATE}/config.json",
                         f"git log -SOME -- {STATE}/config.json",
                         f"git log -GOME -- {STATE}/config.json",
                         f"git commit -m'Our change' -- {STATE}/config.json")))


class TestAGitCThatLeavesTheTreeAsItIs(StateGateCase):
    def test_fetch_and_push_from_a_folder_holding_the_state_go_through(self):
        self.assertEqual([], self.wrong(
            refused=("git -C .claude pull",
                     "git -C .claude clean -fdX",
                     "git -C .claude checkout -- claude-bestpractice/config.json"),
            let_through=("git -C .claude fetch origin",
                         "git -C .claude push origin HEAD:refs/heads/x")))


if __name__ == "__main__":
    import unittest

    unittest.main()
