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

import refusals  # noqa: E402

DENIED = "Permission denied for Bash: PreToolUse:Bash hook error: claude-bestpractice: "


def call(ident: str, command: str) -> dict:
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": ident, "name": "Bash", "input": {"command": command}}]}}


def refused(ident: str, reason: str) -> dict:
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": ident, "is_error": True, "content": DENIED + reason}]}}


def founder(text: str) -> dict:
    return {"type": "user", "origin": {"kind": "human"}, "message": {"content": text}}


class TestTheTable(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.home)], check=False))
        lines = [
            call("a", "git status"), refused("a", "has now been run 4 times in a row"),
            call("b", "git status"), refused("b", "has now been run 5 times in a row"),
            call("c", "ls"),
            call("d", "cd /repo && ls"), refused("d", "this would leave the shell in `/repo`, the "),
            founder("why was that refused?"),
            {"type": "user", "uuid": "s1", "message": {"content":
                "Stop hook feedback:\nclaude-bestpractice: this turn is ending on a red suite"}},
        ]
        project = self.home / "projects" / "p"
        project.mkdir(parents=True)
        body = "\n".join(json.dumps(line) for line in lines) + "\n"
        # The same transcript twice, as a resumed session copies it: each refusal counts once.
        for name in ("one.jsonl", "two.jsonl"):
            (project / name).write_text(body, encoding="utf-8")

    def tally(self) -> dict:
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.home)
        self.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR")
        return dict(refusals.tally(refusals.transcripts(14)))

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
