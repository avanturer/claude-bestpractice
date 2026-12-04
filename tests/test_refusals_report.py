"""`make refusals`: each rule's refusals, and the share retried as written or answered by the founder.

The founder's measure of a stable plugin is the wrong refusals per gate; the defect reports
undercount them (355 wrong `loop_detect` refusals in two weeks, no issue). Card 0108.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import helpers  # noqa: E402,F401  (puts the plugin's library on the path)
import refusals  # noqa: E402

from claude_bestpractice import hostos  # noqa: E402

DENIED = "Permission denied for Bash: PreToolUse:Bash hook error: claude-bestpractice: "


def call(ident: str, command: str) -> dict:
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": ident, "name": "Bash", "input": {"command": command}}]}}


def refused(ident: str, reason: str) -> dict:
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": ident, "is_error": True, "content": DENIED + reason}]}}


def founder(text: str) -> dict:
    return {"type": "user", "origin": {"kind": "human"}, "message": {"content": text}}


class Transcripts(unittest.TestCase):
    """One transcript of these records, written twice as a resumed session copies it."""

    def write(self, lines: list[dict]) -> None:
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(hostos.remove_tree, self.home)
        project = self.home / "projects" / "p"
        project.mkdir(parents=True)
        body = "\n".join(json.dumps(line) for line in lines) + "\n"
        # Each refusal counts once.
        for name in ("one.jsonl", "two.jsonl"):
            (project / name).write_text(body, encoding="utf-8")

    def tally(self) -> dict:
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.home)
        self.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR")
        return dict(refusals.tally(refusals.transcripts(14)))


class TestTheTable(Transcripts):
    def setUp(self) -> None:
        self.write([
            call("a", "git status"), refused("a", "has now been run 4 times in a row"),
            call("b", "git status"), refused("b", "has now been run 5 times in a row"),
            call("c", "ls"),
            call("d", "cd /repo && ls"), refused("d", "this would leave the shell in `/repo`, the "),
            founder("why was that refused?"),
            {"type": "user", "uuid": "s1", "message": {"content":
                "Stop hook feedback:\nclaude-bestpractice: this turn is ending on a red suite"}},
        ])

    def test_a_rule_is_its_first_words_with_what_varies_taken_out(self):
        self.assertEqual("has now been run times in", refusals.rule("has now been run 4 times in a row"))
        self.assertEqual("this would leave the shell in", refusals.rule(
            "this would leave the shell in `/x/y`, which is"))

    def test_each_rule_counts_its_refusals_its_retries_and_the_founders_word(self):
        table = self.tally()
        self.assertEqual([2, 1, 0], table[("PreToolUse", "has now been run times in")])
        self.assertEqual([1, 0, 1], table[("PreToolUse", "this would leave the shell in")])
        self.assertEqual([1, 0, 0], table[("Stop", "this turn is ending on a")])

    def test_the_tool_prints_one_table(self):
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.home)}
        proc = subprocess.run([sys.executable, str(ROOT / "tools" / "refusals.py"), "--min", "1"],
                              capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("refusals: 4 over 14 day(s)", proc.stdout)
        self.assertIn("50%", proc.stdout)


def script(ident: str) -> dict:
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": ident, "name": "REPL", "input": {"code": "await $`git status`"}}]}}


def inner(record: dict) -> dict:
    """A call a Code Mode script made, or its result, as Claude Code records it on its own."""
    return {**record, "isVirtual": True}


def quoted(ident: str, text: str, *, error: bool = False) -> dict:
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": ident, "is_error": error, "content": text}]}}


class TestOnlyTheRefusalItselfCounts(Transcripts):
    """Card 0108, review of #471: a refusal is counted where Claude Code reports it, once, and
    every one inside a Code Mode script is; quoted anywhere else it is not a refusal."""

    def setUp(self) -> None:
        self.write([
            script("s1"),
            inner(call("repl_1", "git status")), inner(refused("repl_1", "has now been run 4 times in a row")),
            inner(call("repl_2", "git status")), inner(refused("repl_2", "has now been run 5 times in a row")),
            # The script's own result quotes both, and is not two more.
            quoted("s1", "Error: " + DENIED + "has now been run 4 times\n" + DENIED + "has now been run 5"),
            script("s2"),
            inner(call("repl_3", "git status")),
            # A Read of a transcript, and a grep that failed, each with a refusal inside it.
            call("r", "cat t.jsonl"), quoted("r", "line 4: " + DENIED + "the subject is 80 characters"),
            call("g", "grep -r hook ."), quoted("g", "x.log: " + DENIED + "the subject is 80", error=True),
            # A Stop refusal as a task notification counts; the same words in a summary, a
            # message from another session, or a tool result do not.
            {"type": "user", "uuid": "s2", "origin": {"kind": "task-notification"}, "message": {
                "content": "<task-notification>\n<summary>Stop hook feedback</summary>\n"
                           "</task-notification>\nclaude-bestpractice: pull request is open and waiting"}},
            {"type": "user", "uuid": "s3", "message": {"content":
                "This session is being continued. Stop hook feedback: claude-bestpractice: pull request is open"}},
            {"type": "user", "uuid": "s4", "message": {"content": [{"type": "text", "text":
                "Stop hook feedback:\nclaude-bestpractice: pull request is open and waiting"}]}},
        ])

    def test_each_refusal_inside_a_script_counts_and_is_compared_with_the_scripts_next_call(self):
        table = self.tally()
        self.assertEqual([2, 2, 0], table.pop(("PreToolUse", "has now been run times in")))
        self.assertEqual([1, 0, 0], table.pop(("Stop", "pull request is open and waiting")))

    def test_a_refusal_quoted_in_a_read_a_grep_or_a_message_is_not_one(self):
        table = self.tally()
        table.pop(("PreToolUse", "has now been run times in"))
        table.pop(("Stop", "pull request is open and waiting"))
        self.assertEqual({}, table)
