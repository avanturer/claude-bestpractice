"""Card 0218's repair (product.md: every change ships its repair): the transcripts this repository's
own live checks left before 2.31.0 made each remove its own.

`make checkup` and `tools/capture_payloads.py` start `claude -p` in a repository under a directory of
the temp directory (`claude-bp-checkup-*`, `payload-capture-*`), so Claude Code keeps each transcript
in a project folder named for that path: 112 of the 114 headless chats in the founder's Sessions list
in 30 days. Repair 0084 removes those, and only those a subprocess started (`derived-from` says
`via: subprocess`). A synthetic config directory only (`CLAUDE_CONFIG_DIR`); never the real one.
"""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from test_a_rule_probe_leaves_no_session import SessionsCase, derived, prompt, transcript

from claude_bestpractice import migrate, rulescope

REPAIR = "0084-take-out-the-sessions-the-checkups-left"
ROOT = Path(__file__).resolve().parent.parent


def folder(path: str) -> str:
    """The project folder Claude Code keeps a session started in `path` under."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


class TestTheRepairTakesOnlyTheChecksSessions(SessionsCase):
    def repair(self) -> str:
        self.assertIn(REPAIR, migrate._REPAIRS)
        return migrate._REPAIRS[REPAIR][1](self.ctx())

    def test_the_checks_sessions_go_and_nothing_else(self):
        temp = tempfile.gettempdir()
        checkup = folder(f"{temp}/claude-bp-checkup-a1b2c3/a-scenario")
        capture = folder(f"{temp}/payload-capture-x9y8/repo")
        gone = [self.session(checkup, "c1", transcript(derived(), prompt("do the scenario"))),
                self.session(checkup, "c2", transcript(derived(), prompt("next step")), sidecar=False),
                self.session(capture, "p1", transcript(derived(), prompt("touch a file")))]
        kept = [
            # a person's own session in such a folder: nothing started it from a subprocess
            self.session(checkup, "person", transcript(prompt("look at this"))),
            # started otherwise than by a subprocess
            self.session(capture, "forked", transcript(derived("fork"), prompt("x"))),
            # a subprocess's session in the founder's own project
            self.session(folder("/home/someone/dev/fuddy"), "elsewhere", transcript(derived(), prompt("x"))),
            # a folder that only looks alike
            self.session(folder(f"{temp}/claude-bp-checkupX"), "alike", transcript(derived(), prompt("x"))),
            self.session(folder(f"{temp}/other-claude-bp-checkup-1"), "inside", transcript(derived(), prompt("x"))),
        ]
        memory = self.projects() / checkup / "memory" / "MEMORY.md"
        memory.parent.mkdir(parents=True)
        memory.write_text("kept\n", encoding="utf-8")

        said = self.repair()

        self.assertEqual([], [p.name for p in gone if not self.gone(p)])
        self.assertEqual([], [p.name for p in kept if not p.exists() or not (p.parent / p.stem).exists()])
        self.assertTrue(memory.is_file(), "something other than a transcript went")
        self.assertIn("3", said)

    def test_nothing_to_take(self):
        self.assertEqual("", self.repair())
        self.session(folder(f"{tempfile.gettempdir()}/claude-bp-checkup-1/r"), "person",
                     transcript(prompt("hello")))
        self.assertEqual("", self.repair())

    def test_the_prefixes_are_the_ones_the_checks_use(self):
        for tool, prefix in (("tools/checkup.py", "claude-bp-checkup-"),
                             ("tools/capture_payloads.py", "payload-capture-")):
            with self.subTest(tool=tool):
                self.assertIn(f'prefix="{prefix}"', (ROOT / tool).read_text(encoding="utf-8"))
                self.assertIn(prefix, rulescope.CHECKUP_TEMP_PREFIXES)


if __name__ == "__main__":
    unittest.main()
