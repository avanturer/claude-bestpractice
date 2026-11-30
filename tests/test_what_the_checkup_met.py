"""What an end-to-end checkup of 2.25.0 met in real headless sessions (card 0034).

Each class is one finding: the plugin's own remedy put to the founder as a permission
question, a test run whose output was piped into `tail` treated as an unknown command, two
refusals of one write arriving one at a time, and a card written straight into the ledger.
"""

from __future__ import annotations

import os
import stat
import unittest
from unittest import mock

from claude_bestpractice import config, vouch
from helpers import RepoCase

# A PATH holding the system's programs and not this plugin's `bin/`: the hook process's, seen
# with `--plugin-dir`, where Claude Code puts `bin/` on the session's PATH alone.
WITHOUT_OUR_BIN = os.pathsep.join(p for p in ("/usr/local/bin", "/usr/bin", "/bin")
                                  if os.path.isdir(p))
CARD = ".claude/claude-bestpractice/plan/next/9999-fake.md"


class OnAPathWithoutOurBin(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        patched = mock.patch.dict(os.environ, {"PATH": WITHOUT_OUR_BIN})
        patched.start()
        self.addCleanup(patched.stop)
        vouch._in_our_bin.cache_clear()
        self.addCleanup(vouch._in_our_bin.cache_clear)

    def vouches(self, line: str) -> str:
        cfg = config.load(self.ctx())
        return vouch.for_bash(self.ctx(), line, ["make", "test"], self.repo,
                              require_worktree=cfg.require_worktree,
                              protect_trunk=cfg.protect_trunk)


class TestTheRemedyARefusalNamesIsVouchedByItsBareName(OnAPathWithoutOurBin):
    """`claude-bp-plan claim 0001`, as the card gate prints it, got "This command requires
    approval" three times in acceptEdits mode and the session stopped to ask the founder: the
    bare name was looked up on the hook's PATH, which lacked this plugin's `bin/` (decision
    0017: a gate does not block its own remedy)."""

    def test_the_bare_name_a_refusal_prints(self):
        for line in ("claude-bp-plan claim 0001",
                     'claude-bp-plan update 0001 --paths src/a.py --done-when "it runs"',
                     "claude-bp status"):
            with self.subTest(line=line):
                self.assertIn(vouch.OWN, self.vouches(line))

    def test_the_real_hook_allows_it(self):
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "claude-bp-plan claim 0001"}},
            env={**os.environ, "PATH": WITHOUT_OUR_BIN})
        self.assertEqual("allow", self.hook_decision(proc), proc.stdout + proc.stderr)

    def test_a_name_this_plugin_does_not_ship_is_not_ours(self):
        self.assertEqual("", self.vouches("claude-bp-nothing-of-ours claim 0001"))

    def test_a_copy_of_the_name_found_first_elsewhere_is_still_not_ours(self):
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        impostor = elsewhere / "claude-bp-plan"
        impostor.write_text("#!/bin/sh\nexit 0\n")
        impostor.chmod(impostor.stat().st_mode | stat.S_IEXEC)
        with mock.patch.dict(os.environ, {"PATH": f"{elsewhere}{os.pathsep}{WITHOUT_OUR_BIN}"}):
            vouch._in_our_bin.cache_clear()
            self.assertEqual("", self.vouches("claude-bp-plan claim 0001"))


class TestTheProjectsCheckPipedIntoAReaderIsStillTheCheck(OnAPathWithoutOurBin):
    """`python3 -m pytest -q 2>&1 | tail -3` got no allow while `claude-bp status` said this
    project's checks are vouched "in any spelling": `2>&1` was read as a redirection to a file."""

    def test_stderr_joined_to_stdout_and_piped_into_a_reader(self):
        for line in ("python3 -m pytest -q 2>&1 | tail -3", "make test 2>&1 | grep -i fail",
                     "python3 -m pytest -q 2>&1", "pytest -q 2>&1 | head -20"):
            with self.subTest(line=line):
                self.assertIn("evidence gate", self.vouches(line))

    def test_a_redirection_into_a_file_is_still_not_vouched(self):
        for line in ("python3 -m pytest -q >& out.txt", "python3 -m pytest -q 2>&1 > out.txt",
                     "python3 -m pytest -q 2>&1 | tee out.txt", "pytest -q 2>&1 >&3"):
            with self.subTest(line=line):
                self.assertEqual("", self.vouches(line))


class TestTheMainCheckoutRefusalSaysTheCardToo(RepoCase):
    """A 20 KB heredoc was generated three times: refused for the main checkout, then for no
    card, then passed. One refusal says both, so one retry suffices."""

    relax_git_policy = False

    def working_on(self) -> None:
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        self.run_hook("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                         "prompt": "add a csv export"})

    def write_here(self):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "export.py"), "content": "x = 1\n"}})

    def test_with_no_card_the_one_refusal_names_the_card_command(self):
        self.working_on()
        proc = self.write_here()
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout)
        reason = self.hook_reason(proc)
        self.assertIn("main checkout", reason)
        self.assertIn("nothing on the board says this session is working", reason)
        self.assertIn("claude-bp-plan claim", reason)

    def test_with_a_card_held_it_says_nothing_of_one(self):
        self.working_on()
        self.claim_a_task("s1", "export.py")
        proc = self.write_here()
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout)
        self.assertIn("main checkout", self.hook_reason(proc))
        self.assertNotIn("nothing on the board", self.hook_reason(proc))


class TestACardIsWrittenOnlyByThePlanCommand(RepoCase):
    """`Write` and `echo >` into `plan/next/9999-fake.md` passed the gate. The ledger is
    the only board (decision 0005), and `claude-bp-plan` writes it in its own process."""

    def call(self, tool: str, tool_input: dict, cwd=None):
        return self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                          "tool_name": tool, "tool_input": tool_input}, cwd=cwd)

    def assertRefusedNamingThePlanCommand(self, proc):
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)
        self.assertIn("claude-bp-plan", self.hook_reason(proc))

    def test_a_structured_write_of_a_card(self):
        self.assertRefusedNamingThePlanCommand(
            self.call("Write", {"file_path": str(self.repo / CARD), "content": "fake card\n"}))

    def test_a_shell_write_of_a_card(self):
        self.assertRefusedNamingThePlanCommand(
            self.call("Bash", {"command": f"echo 'fake card' > {CARD}"}))

    def test_an_edit_of_a_card_the_plan_command_filed(self):
        task = self.claim_a_task("s1", "src/a.py")
        card = next((self.repo / ".claude/claude-bestpractice/plan").rglob(f"{task.id}-*.md"))
        self.assertRefusedNamingThePlanCommand(self.call("Edit", {
            "file_path": str(card), "old_string": "stated", "new_string": "anything"}))

    def test_the_main_checkouts_ledger_written_from_a_worktree(self):
        tree = self.add_worktree("feat-x")
        self.assertRefusedNamingThePlanCommand(self.call(
            "Bash", {"command": f"echo 'fake card' > {os.path.relpath(self.repo / CARD, tree)}"},
            cwd=tree))

    def test_reading_the_board_is_not_refused(self):
        self.claim_a_task("s1", "src/a.py")
        proc = self.call("Bash", {"command": "cat .claude/claude-bestpractice/plan/doing/*.md"})
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))

    def test_the_plan_command_still_files_and_claims(self):
        task = self.claim_a_task("s1", "src/a.py")
        self.assertTrue(any((self.repo / ".claude/claude-bestpractice/plan").rglob(f"{task.id}-*.md")))


if __name__ == "__main__":
    unittest.main()
