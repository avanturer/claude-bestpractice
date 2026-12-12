"""`tools/reading.py`: what the main session read itself, and who wrote the committed lines.

The sentence that sends bulk reading to agents was deleted on a miscount (decision 0205); this is the
count the next such decision rests on, so it must not take an agent's report for the session's reading.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import helpers

sys.path.insert(0, str(helpers.REPO_ROOT / "tools"))

import reading  # noqa: E402

from claude_bestpractice import hostos  # noqa: E402

SINCE, UNTIL = "2026-12-10T00:00:00.000Z", "2026-12-20T00:00:00.000Z"
AFTER, BEFORE = "2026-12-11T00:00:00.000Z", "2026-12-09T00:00:00.000Z"


def called(ident: str, name: str, when: str = AFTER, **asked: str) -> dict:
    return {"type": "assistant", "uuid": f"u-{ident}", "timestamp": when, "message": {"id": f"m-{ident}", "content": [
        {"type": "tool_use", "id": ident, "name": name, "input": asked}]}}


def answered(ident: str, text: str) -> dict:
    return {"type": "user", "uuid": f"r-{ident}", "timestamp": AFTER, "message": {"content": [
        {"type": "tool_result", "tool_use_id": ident, "content": text}]}}


def event(kind: str, body: str) -> str:
    return f'<event nonce="n" kind="{kind}" eval="1" status="settled">\n{body}\n</event>'


class TestTheReport(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(hostos.remove_tree, self.home)

    def write(self, name: str, lines: list[dict]) -> Path:
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
        return path

    def test_scripts_and_tools_are_its_reading_and_agents_reports_are_not(self):
        large = "x" * 30_000
        path = self.write("chat.jsonl", [
            called("a", "Read"), answered("a", large),
            called("b", "Agent"), answered("b", large),
            called("c", "Poll"), answered("c", event("repl-eval", large) + "\n" + event("agent", large)),
            {"type": "attachment", "uuid": "folded", "timestamp": AFTER, "attachment": {
                "type": "poll_events", "envelopes": [event("repl-eval", large), event("agent", large)]}},
        ])
        seen: set[str] = set()
        counted = reading.reading(path, SINCE, UNTIL, seen)
        self.assertEqual((counted["calls"], counted["large"]), (3, 3))
        self.assertAlmostEqual(counted["read"], 45_000, delta=100)
        # A resumed chat copies the records before it; they count once.
        self.assertFalse(+reading.reading(path, SINCE, UNTIL, seen))

    def test_a_committed_line_is_its_first_writers(self):
        main = self.write("chat.jsonl", [
            called("a", "Edit", new_string="the main session wrote this"),
            called("b", "Write", content="an agent wrote this line first"),
            called("c", "Edit", when=BEFORE, new_string="written before the date asked"),
            called("d", "Edit", new_string="written before the date asked")])
        self.write("chat/subagents/agent-1.jsonl", [
            called("e", "Write", when="2026-12-10T12:00:00.000Z", content="an agent wrote this line first")])
        repo = helpers.make_repo(self.home)
        (repo / "new.txt").write_text("the main session wrote this\nan agent wrote this line first\n"
                                      "written before the date asked\na generator wrote this line\n", encoding="utf-8")
        for args in (["add", "new.txt"], ["commit", "--no-verify", "-qm", "new"]):
            subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                           env={**os.environ, "GIT_COMMITTER_DATE": AFTER, "GIT_AUTHOR_DATE": AFTER})
        who = reading.committed(str(repo), SINCE, UNTIL, reading.authors([main], SINCE, UNTIL))
        self.assertEqual({name: who[name] for name in ("main", "agent", "earlier", "unmatched")},
                         {"main": 1, "agent": 1, "earlier": 1, "unmatched": 1})


if __name__ == "__main__":
    unittest.main()
