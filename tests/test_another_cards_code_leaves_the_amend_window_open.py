"""Card 0062 (2): the window to amend a card's frozen tests closes on this card's code, not another's.

The founder: «так же отвтеь на вопрос зачем нужен +refreeze если по кд клод это просит и я просто
пишу разве нет смысла это ему на автоматизацию оставить?» and «я не оч хочу руками все время это
писать.» In the Fable chat one ask for the word blocked a branch five and a half hours.

Decision 0126 lets the planner amend a card's frozen tests without the word until a product file
changes after the freeze, and 0148 accepted that any card's code closes every card's window in the
tree. The window now closes only on a product file changed since the freeze that this card names
(its files, or the files the ledger records as written under it) or that no open card names. A
product file only other open cards name leaves it open.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase, freeze_cli, git, sid

from claude_bestpractice import freeze, plan

CONFTEST = ("import sys, pathlib\n"
            "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))\n")
TEST_NEW = "from app.core import new\n\n\ndef test_new():\n    assert new() == 2\n"
# The planner's amendment after a review: it changes a frozen test, so only an open window, not
# the rule for additions, lets it in without the word. It still fails before the code.
AMENDED = "from app.core import new\n\n\ndef test_new():\n    assert new() >= 2\n"


def _pytest_runs() -> bool:
    found = subprocess.run(["python3", "-c", "import pytest"], capture_output=True, timeout=60)
    return found.returncode == 0


@unittest.skipUnless(_pytest_runs(), "the freeze runs the acceptance tests with python3's pytest")
class TwoCardsCase(RepoCase):
    """Card A (`self.card`, files `app/core.py`) froze `tests/test_new.py`; card B (`self.other`,
    files `app/other.py` and `app/extra.py`) is open beside it in the same tree."""

    def setUp(self) -> None:
        super().setUp()
        self.write("app/__init__.py", "")
        self.write("app/core.py", "def old():\n    return 1\n")
        self.write("tests/conftest.py", CONFTEST)
        self.commit("product code")
        self.card = plan.add(self.ctx(), "new() is two", paths=["app/core.py"],
                             done_when="new() is 2").id
        self.other = plan.add(self.ctx(), "another card's code",
                              paths=["app/other.py", "app/extra.py"], done_when="it is there").id
        self.write("tests/test_new.py", TEST_NEW)
        done = self.freeze_cli(self.card, "tests/test_new.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def freeze_cli(self, *args: str) -> subprocess.CompletedProcess:
        return freeze_cli(self.repo, *args)

    def record(self) -> dict | None:
        return freeze.live(self.ctx(), self.card)

    def amend(self) -> subprocess.CompletedProcess:
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "tests/test_new.py"), "content": AMENDED}})

    def refused(self, proc: subprocess.CompletedProcess) -> bool:
        return self.hook_decision(proc) == "deny" and "frozen" in self.hook_reason(proc)

    def window_is_open(self) -> None:
        proc = self.amend()
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        self.assertTrue(freeze.amendable(self.ctx(), self.record()))

    def window_is_closed(self) -> None:
        proc = self.amend()
        self.assertTrue(self.refused(proc), proc.stdout + proc.stderr)
        self.assertIn(self.card, self.hook_reason(proc))
        self.assertFalse(freeze.amendable(self.ctx(), self.record()))

    def other_card_writes_its_code(self) -> None:
        """Card B's code, written the way the harness writes it: a Write by the session holding
        B, which records it as B's (card 0068). A shell line would be nobody's and close it."""
        ctx = self.ctx()
        claimed, error = plan.claim(ctx, self.other, sid(self.repo, "s-other"), ctx.branch)
        self.assertIsNotNone(claimed, error)
        text = "def other():\n    return 3\n"
        proc = self.run_hook("pre-tool", {
            "session_id": "s-other", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "app/other.py"), "content": text}})
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        self.write("app/other.py", text)


class TestTheWindowClosesOnThisCardsCode(TwoCardsCase):
    def test_another_cards_product_file_leaves_the_window_open(self):
        self.other_card_writes_its_code()
        self.window_is_open()
        self.write("tests/test_new.py", AMENDED)
        done = self.freeze_cli(self.card, "tests/test_new.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(git(["hash-object", "tests/test_new.py"], self.repo),
                         self.record()["paths"]["tests/test_new.py"])
        self.assertEqual([], freeze.moved(self.ctx()))

    def test_this_cards_product_file_closes_it(self):
        self.other_card_writes_its_code()
        self.window_is_open()
        self.write("app/core.py", "def old():\n    return 1\n\n\ndef new():\n    return 0\n")
        self.window_is_closed()
        self.write("tests/test_new.py", AMENDED)
        again = self.freeze_cli(self.card, "tests/test_new.py")
        self.assertEqual(1, again.returncode, again.stdout)
        self.assertIn("+refreeze", again.stdout + again.stderr)

    def test_a_file_the_ledger_records_as_written_for_this_card_closes_it(self):
        """`app/extra.py` is among card B's files too: this card's claim on it comes first."""
        ctx = self.ctx()
        implementer = sid(self.repo, "s-implementer")
        claimed, error = plan.claim(ctx, self.card, implementer, ctx.branch)
        self.assertIsNotNone(claimed, error)
        self.assertIsNotNone(plan.note_written(ctx, implementer, ["app/extra.py"]))
        self.assertIn("app/extra.py", plan.find(ctx, self.card).also_wrote)
        self.other_card_writes_its_code()
        self.window_is_open()
        self.write("app/extra.py", "EXTRA = 1\n")
        self.window_is_closed()

    def test_a_product_file_no_open_card_names_closes_it(self):
        self.other_card_writes_its_code()
        self.window_is_open()
        self.write("app/unnamed.py", "UNNAMED = 1\n")
        self.window_is_closed()


if __name__ == "__main__":
    unittest.main()
