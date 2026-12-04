"""A hand-off reaches the session as Stop feedback, not as a hook error. Claude Code 2.1.332 runs an
`asyncRewake` Stop hook in the turn under a `claude -p` that takes no streamed input, where an
exit of 2 is a blocking error: every "pull request #1 is open, passes every check" of the
end-to-end checkup of 2.25.0 came with "stop hook problem", in five sessions. A refusal stays one."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import BIN
from test_pullrequest import PRCase

from claude_bestpractice import evidence, hookio, hostos

LIB = BIN.parent / "lib"


def under_a_cli(flags: list[str], program: list[str], stdin: str = "",
                env: dict | None = None, cwd=None) -> subprocess.CompletedProcess:
    """`program` run by a stand-in for Claude Code started with `flags`, as it runs a hook."""
    where = Path(tempfile.mkdtemp(prefix="claude-bestpractice-cli-"))
    cli = where / "2.1.332"
    # The flags first, as Claude Code's own argv has them, then what the stand-in runs; not the
    # last command of the script, so the shell stays its parent rather than exec-ing it. It names
    # itself in `CLAUDE_PID`, as Claude Code does on every hook, and is called as a CLI started
    # by its real path is (decision 0134).
    cli.write_text(f'#!/bin/sh\nshift {len(flags)}\nCLAUDE_PID=$$ "$@"\nstatus=$?\nexit $status\n',
                   encoding="utf-8")
    cli.chmod(0o755)
    try:
        return subprocess.run([str(cli), *flags, *program], input=stdin, capture_output=True,
                              text=True, timeout=180, env=env, cwd=cwd)
    finally:
        hostos.remove_tree(where)


def told(flags: list[str], call: str) -> subprocess.CompletedProcess:
    code = ("from claude_bestpractice import hookio\nhookio.after_the_turn()\n"
            f"hookio.{call}('pull request #1 is open, passes every check.')\n")
    return under_a_cli(flags, [sys.executable, "-c", code],
                       env={**os.environ, "PYTHONPATH": str(LIB)})


class TestWhetherClaudeCodeWaits(unittest.TestCase):
    def test_a_print_run_without_streamed_input_waits(self):
        for argv in (["claude", "-p", "do it"], ["claude", "--print", "x", "--output-format",
                                                 "stream-json", "--verbose"],
                     ["node", "/usr/lib/node_modules/@anthropic-ai/claude-code/cli.js", "-p", "x"]):
            with self.subTest(argv=argv):
                self.assertTrue(hookio.waits_for_the_hook(argv))

    def test_a_chat_or_streamed_input_does_not(self):
        for argv in (["claude"], ["claude", "--resume", "abc"],
                     ["claude", "-p", "--input-format", "stream-json"],
                     ["claude", "-p", "--input-format=stream-json"], []):
            with self.subTest(argv=argv):
                self.assertFalse(hookio.waits_for_the_hook(argv))


class TestAHandOffAfterTheTurn(unittest.TestCase):
    def test_is_feedback_where_claude_code_waits(self):
        proc = told(["-p", "the task"], "tell")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("passes every check",
                      json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"])

    def test_still_wakes_a_chat(self):
        proc = told([], "tell")
        self.assertEqual(2, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("passes every check", proc.stderr)

    def test_a_question_is_feedback_where_claude_code_waits(self):
        proc = told(["-p", "the task"], "ask")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)

    def test_a_refusal_is_still_a_block(self):
        proc = told(["-p", "the task"], "block")
        self.assertEqual(2, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("passes every check", proc.stderr)


class TestTheStopGatesDemandForAPullRequest(PRCase):
    def finished(self) -> None:
        self.write("src/app.py", "x = 1\n")
        self.commit("add the app module")
        evidence.record_green(self.ctx(), ["pytest"])

    def stop_under(self, flags: list[str]) -> subprocess.CompletedProcess:
        event = {"cwd": str(self.repo), "session_id": "s1", "hook_event_name": "Stop",
                 "stop_hook_active": False}
        return under_a_cli(flags, [sys.executable, str(BIN / "evidence-gate-after-the-turn")],
                           stdin=json.dumps(event), cwd=str(self.repo))

    def test_is_feedback_under_a_print_run(self):
        self.finished()
        self.start()
        proc = self.stop_under(["-p", "add the app module"])
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("Open it now",
                      json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"])

    def test_wakes_a_chat_as_before(self):
        self.finished()
        self.start()
        proc = self.stop_under([])
        self.assertEqual(2, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("Open it now", proc.stderr)


if __name__ == "__main__":
    unittest.main()
