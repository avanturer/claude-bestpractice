"""Card 0230: under lite nothing demands a card for a write; cards are made and claimed explicitly.

Measured 06.12-07.12 in ror2_mods (lite, Windows, 2.32.0): the main session wrote 110 files and no card
was ever claimed. The founder, 07.12: under lite a write claims no card on its own; the session or
the planner makes and claims one (`claude-bp-plan add`/`claim`, the planner's spec on the card), and
nothing demands a card for a write. So under lite a write without a card is let through, the Stop
asks for none and the start nudges toward none.

Card 0236 reverses the planner's flow under lite, by the founder's word on 07.12: «lite режим без
карточек». Under lite `claude-bp-plan add` makes no card and `claude-bp freeze` freezes nothing, each
saying so in one line and exiting 0; under full the flow — add, claim, freeze a failing test, show —
works as before.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from helpers import BIN, sid
from test_lite_keeps_the_pipeline_and_drops_the_time_costs import LiteCase, context_of
from test_the_tests_are_frozen_before_the_code import NEW_SYMBOL, _pytest_runs

from claude_bestpractice import plan

SESSION = "S"
# A package with one function and a conftest that puts it on the import path.
PROJECT = {
    "app/__init__.py": "",
    "app/core.py": "def old():\n    return 1\n",
    "tests/conftest.py": "import pathlib, sys\n"
                         "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))\n",
}


class LiteCards(LiteCase):

    def setUp(self) -> None:
        super().setUp()
        for relpath, text in PROJECT.items():
            self.write(relpath, text)
        self.commit("product code")
        self.lite()

    def cli(self, program: str, *args: str) -> subprocess.CompletedProcess:
        """A plugin command run inside session S, as its Bash call runs it."""
        env = {**os.environ, "CLAUDE_CODE_SESSION_ID": SESSION}
        return subprocess.run([sys.executable, str(BIN / program), *args], cwd=str(self.repo),
                              capture_output=True, text=True, timeout=300, env=env)

    def stopped(self) -> subprocess.CompletedProcess:
        proc = self.gate("evidence-gate", {"session_id": SESSION, "hook_event_name": "Stop",
                                           "stop_hook_active": False})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return proc


class TestAWriteUnderLite(LiteCards):

    def test_a_write_after_the_founders_ask_claims_no_card(self):
        self.started(SESSION)
        self.asked("Add a login screen", SESSION)

        proc = self.before_it_writes("app/core.py", SESSION)

        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)
        self.assertNotIn("is on card", context_of(proc), proc.stdout)
        self.assertEqual([], plan.load_all(self.ctx()), "a card was made for the write")
        self.write("app/core.py", "def old():\n    return 3\n")
        self.assertNotIn("card", self.stopped().stdout.lower())

    def test_a_write_with_no_card_is_not_refused_and_nothing_asks_for_one(self):
        self.started(SESSION)
        proc = self.before_it_writes("app/core.py", SESSION)
        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)
        self.write("app/core.py", "def old():\n    return 3\n")

        stop = self.stopped()
        self.assertNotIn("block", stop.stdout, stop.stdout)
        self.assertNotIn("card", stop.stdout.lower(), stop.stdout)
        said = self.started(SESSION)
        self.assertNotIn("claude-bp-plan claim", said, said)
        self.assertNotIn("no card covers", said, said)


class TestThePlannersFlowUnderLite(LiteCards):

    def test_add_makes_no_card_and_freeze_freezes_nothing(self):
        self.started(SESSION)
        for line in ('claude-bp-plan add "The new symbol" --paths app/core.py,tests/test_new.py '
                     '--done-when "new() is 2"', "claude-bp freeze 0001 tests/test_new.py"):
            proc = self.call("Bash", {"command": line}, SESSION)
            self.assertNotEqual("deny", self.hook_decision(proc), f"{line}: {proc.stdout}")

        added = self.cli("claude-bp-plan", "add", "The new symbol", "--paths", "app/core.py,tests/test_new.py",
                         "--done-when", "new() is 2")
        self.assertEqual(0, added.returncode, added.stdout + added.stderr)
        self.assertEqual(1, len(added.stdout.strip().splitlines()), added.stdout)
        self.assertEqual([], plan.load_all(self.ctx()), "lite made a card")

        self.write("tests/test_new.py", NEW_SYMBOL)
        frozen = self.cli("claude-bp", "freeze", "0001", "tests/test_new.py")
        self.assertEqual(0, frozen.returncode, frozen.stdout + frozen.stderr)
        self.assertEqual(1, len(frozen.stdout.strip().splitlines()), frozen.stdout)
        shown = self.cli("claude-bp", "freeze")
        self.assertNotIn("frozen for card", shown.stdout, shown.stdout + shown.stderr)


@unittest.skipUnless(_pytest_runs(), "the freeze runs the acceptance tests with python3's pytest")
class TestThePlannersFlowUnderFull(LiteCards):

    def setUp(self) -> None:
        super().setUp()
        self.full()

    def test_add_claim_freeze_and_show_work(self):
        self.started(SESSION)
        added = self.cli("claude-bp-plan", "add", "The new symbol", "--paths", "app/core.py,tests/test_new.py",
                         "--done-when", "new() is 2")
        self.assertEqual(0, added.returncode, added.stdout + added.stderr)
        card_id = next(task.id for task in plan.load_all(self.ctx()) if task.title == "The new symbol")
        claimed = self.cli("claude-bp-plan", "claim", card_id)
        self.assertEqual(0, claimed.returncode, claimed.stdout + claimed.stderr)
        self.assertEqual(sid(self.repo, SESSION), plan.find(self.ctx(), card_id).owner)

        self.write("tests/test_new.py", NEW_SYMBOL)
        frozen = self.cli("claude-bp", "freeze", card_id, "tests/test_new.py")
        self.assertEqual(0, frozen.returncode, frozen.stdout + frozen.stderr)
        shown = self.cli("claude-bp", "freeze")
        self.assertIn(f"frozen for card {card_id}", shown.stdout, shown.stdout + shown.stderr)
        self.assertIn("tests/test_new.py", shown.stdout)

        card_said = self.cli("claude-bp-plan", "show", card_id)
        self.assertEqual(0, card_said.returncode, card_said.stderr)
        self.assertIn("The new symbol", card_said.stdout)
        self.assertIn("new() is 2", card_said.stdout)
