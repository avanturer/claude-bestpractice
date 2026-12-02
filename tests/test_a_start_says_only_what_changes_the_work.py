"""A session start says only what changes the work; briefs carry no one-word replies (card 0101, D8).

The start and every compaction added 5.6-7.5k characters of housekeeping: +65 branches, the sweep,
the gitignore rule, what an upgrade repaired, a blob hash for every changed file. It pulled the model
toward tidying instead of working. Agents were handed the founder's «статус» and «+merge» as if
they were the ask.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import unittest

from helpers import BIN, RepoCase

from claude_bestpractice import board, verbatim


class StartCase(RepoCase):
    def start(self, session: str = "s1", source: str = "startup") -> str:
        proc = self.run_hook("session-start", {"session_id": session,
                                               "hook_event_name": "SessionStart", "source": source})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]


class TestHousekeepingGoesToTheStatus(StartCase):
    def test_what_holds_until_somebody_acts_is_kept_and_not_injected(self):
        self.write("tests/test_x.py", "def test_x():\n    assert True\n")
        body = self.start()
        kept = board.housekeeping(self.ctx())
        self.assertTrue(kept, "the fixture proves nothing: this start had no housekeeping")
        for note in kept:
            self.assertNotIn(note, body)
        self.assertIn("before every push", "\n".join(kept))
        self.assertNotIn("before every push", body)

    def test_the_status_prints_it(self):
        self.write("tests/test_x.py", "def test_x():\n    assert True\n")
        self.start()
        status = subprocess.run([sys.executable, str(BIN / "claude-bp"), "status"],
                                capture_output=True, text=True, cwd=str(self.repo), timeout=120)
        self.assertIn("HOUSEKEEPING", status.stdout)
        self.assertIn("before every push", status.stdout)

    def test_no_count_of_what_was_left_off(self):
        self.write("tests/test_x.py", "def test_x():\n    assert True\n")
        body = self.start()
        self.assertNotIn("more notice(s)", body)
        self.assertNotIn("left off this start", body)

    def test_what_only_the_founder_can_settle_is_said_once_per_clone(self):
        """Not housekeeping: a record git cannot see is lost work (#464 review)."""
        self.assertIn("no knowledge layer here yet", self.start())
        self.assertNotIn(board.FOUNDERS_TODO, self.start("s2"))


class TestWhatChangesTheWorkIsStillSaid(StartCase):
    def test_the_board(self):
        self.assertIn("OTHER LIVE SESSIONS", self.start())

    def test_a_config_that_does_not_parse(self):
        self.write(".claude/claude-bestpractice/config.json", "{not json")
        self.assertIn("config:", self.start())


class TestRestoredNamesPathsOnly(StartCase):
    def test_paths_without_hashes_at_most_fifteen(self):
        self.start()
        for index in range(20):
            self.write(f"src/f{index:02d}.py", f"x = {index}\n")
        proc = self.run_hook("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                            "trigger": "auto"})
        self.assertEqual(0, proc.returncode, proc.stderr)
        body = self.start(source="compact")
        restored = body.split("RESTORED AFTER COMPACTION", 1)[1]
        named = re.findall(r"(?m)^- src/f\d\d\.py$", restored)
        self.assertEqual(15, len(named), restored)
        self.assertIn("- ... and 5 more", restored)
        self.assertIsNone(re.search(r" @ [0-9a-f]{12}", restored), restored)


class TestBriefsLeaveOutOneWordReplies(RepoCase):
    ASK = "Сделай экран входа по коду из письма, без пароля"

    def kept(self, *texts: str) -> str:
        for index, text in enumerate(texts):
            verbatim.keep(self.ctx(), "chat", text, at=time.time() + index)
        return verbatim.for_an_agent(self.ctx(), "chat", 3_000)

    def test_one_or_two_words_are_left_out(self):
        brief = self.kept(self.ASK, "статус", "+merge", "ок", "давай следующий пункт плана")
        self.assertIn(self.ASK, brief)
        self.assertIn("давай следующий пункт плана", brief)
        for word in ("статус", "+merge", "\nок"):
            self.assertNotIn(word, brief)

    def test_a_chat_of_replies_alone_hands_nothing(self):
        self.assertEqual("", self.kept("статус", "+merge"))

    def test_the_record_still_holds_them(self):
        """Only the brief changes: what is kept, and what the gates read, is as before."""
        self.kept(self.ASK, "+merge")
        self.assertEqual([self.ASK, "+merge"], verbatim.said(self.ctx(), "chat"))


if __name__ == "__main__":
    unittest.main()
