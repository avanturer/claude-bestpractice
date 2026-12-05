"""Card 0180, follow-up: a probe that times out leaves no session behind either.

`rulescope._probe_one` learned its session's id only from what `claude -p` printed, so a probe
killed at `PROBE_TIMEOUT` (240 s) printed nothing, its persisted transcript stayed in the founder's
Sessions list, and only repair 0082 took it, once per clone. The probe now picks the id and passes it
as `--session-id`, and removes that session whatever came back.

`claude` is a stub script on disk: it writes a transcript under the id it was given, as Claude Code
does, then sleeps past a patched timeout or exits printing nothing. No real session starts.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

from test_a_rule_probe_leaves_no_session import OTHER, ProbeCase

from claude_bestpractice import rulescope

STUB = """#!{python}
import os, re, sys, time
from pathlib import Path
args = sys.argv[1:]
session = args[args.index("--session-id") + 1]
folder = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / re.sub(r"[^A-Za-z0-9]", "-", os.getcwd())
(folder / session / "subagents").mkdir(parents=True, exist_ok=True)
(folder / f"{{session}}.jsonl").write_text('{{"type": "user"}}\\n')
Path({given!r}).write_text(session)
time.sleep({sleep})
"""


class TestAProbeThatGetsNoAnswer(ProbeCase):
    def setUp(self) -> None:
        super().setUp()
        self.given = self.tmp / "given-session-id"

    def claude(self, sleep: int) -> str:
        stub = self.tmp / "bin" / "claude"
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text(STUB.format(python=sys.executable, given=str(self.given), sleep=sleep))
        stub.chmod(0o755)
        return str(stub)

    def left(self) -> Path:
        session = self.given.read_text()
        return self.projects() / self.key / f"{session}.jsonl"

    def test_a_probe_that_times_out_removes_its_transcript(self) -> None:
        with mock.patch.object(rulescope, "PROBE_TIMEOUT", 3):
            verdict = rulescope._probe_one(self.ctx_, self.rule, "mobile/app.json", self.claude(60))
        self.assertEqual("no answer in 3 s", verdict)
        self.assertTrue(self.given.exists(), "the stub never ran: nothing was proved")
        self.assertTrue(self.gone(self.left()), "the timed-out probe's session stayed")
        self.assertTrue(self.neighbour.exists())
        self.assertTrue((self.neighbour.parent / OTHER).exists())

    def test_a_probe_that_prints_nothing_removes_its_transcript(self) -> None:
        verdict = rulescope._probe_one(self.ctx_, self.rule, "mobile/app.json", self.claude(0))
        self.assertEqual("not loaded", verdict, "the transcript under the id it chose is read")
        self.assertTrue(self.given.exists(), "the stub never ran: nothing was proved")
        self.assertTrue(self.gone(self.left()), "the probe's session stayed")
        self.assertTrue(self.neighbour.exists())


if __name__ == "__main__":
    unittest.main()
