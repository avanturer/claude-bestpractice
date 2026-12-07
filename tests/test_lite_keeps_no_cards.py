"""Card 0236: lite keeps no cards. The founder, 07.12: «lite режим без карточек»; earlier «Зачем карточки
вообще в lite?». Fuddy runs full, and full stays as it is: «в fuddy мы буквально оставляем все что есть
сейчас».

Under lite `claude-bp-plan add` makes no card and says the task goes in the agent's brief;
`claude-bp freeze <card> …` freezes nothing and says why (the merge gate that reads a freeze is off under
lite); the risky-path line still names the planner and says nothing of cards or the freeze. The other
plan commands still work on cards that exist, since a switch back to full keeps them (decision 0197).
Under full every output is as it was.
"""

from __future__ import annotations

import os
import subprocess
import sys

from helpers import BIN
from test_lite_keeps_the_pipeline_and_drops_the_time_costs import LiteCase

from claude_bestpractice import freeze, mergecheck, plan

SESSION = "S"
RISKY = "app/payments.py"


class LiteKeepsNoCards(LiteCase):

    def setUp(self) -> None:
        super().setUp()
        self.write("app/__init__.py", "")
        self.write("app/core.py", "def old():\n    return 1\n")
        self.commit("product code")

    def cli(self, program: str, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "CLAUDE_CODE_SESSION_ID": SESSION}
        return subprocess.run([sys.executable, str(BIN / program), *args], cwd=str(self.repo),
                              capture_output=True, text=True, timeout=300, env=env)

    def one_line(self, proc: subprocess.CompletedProcess) -> str:
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        said = (proc.stdout + proc.stderr).strip()
        self.assertEqual(1, len(said.splitlines()), said)
        return said


class TestPlanAdd(LiteKeepsNoCards):

    def test_under_lite_it_makes_no_card_and_says_the_task_goes_in_the_brief(self):
        self.lite()
        said = self.one_line(self.cli("claude-bp-plan", "add", "Login screen", "--paths", "app/core.py",
                                      "--done-when", "it logs in"))
        self.assertEqual([], plan.load_all(self.ctx()))
        self.assertIn("lite", said)
        self.assertIn("brief", said)

    def test_under_full_it_makes_the_card_as_before(self):
        added = self.cli("claude-bp-plan", "add", "Login screen", "--paths", "app/core.py",
                         "--done-when", "it logs in")
        self.assertEqual(0, added.returncode, added.stderr)
        cards = plan.load_all(self.ctx())
        self.assertEqual(["Login screen"], [card.title for card in cards])
        self.assertTrue(added.stdout.startswith(f"{cards[0].id}  Login screen\n"), added.stdout)

    def test_under_lite_the_other_commands_work_on_a_card_made_under_full(self):
        card = plan.add(self.ctx(), "Made under full", paths=["app/core.py"], done_when="DONE-MARK")
        self.lite()
        for args in (("show", card.id), ("claim", card.id), ("list",),
                     ("update", card.id, "--done-when", "NEW-MARK"), ("done", card.id)):
            proc = self.cli("claude-bp-plan", *args)
            self.assertEqual(0, proc.returncode, f"{args}: {proc.stdout}{proc.stderr}")
        kept = plan.find(self.ctx(), card.id)
        self.assertEqual("NEW-MARK", kept.done_when)
        self.assertEqual("done", kept.state)


class TestFreeze(LiteKeepsNoCards):

    def test_under_lite_it_freezes_nothing_and_says_why(self):
        card = plan.add(self.ctx(), "Made under full")
        self.lite()
        self.write("tests/test_new.py", "def test_new():\n    assert False\n")
        said = self.one_line(self.cli("claude-bp", "freeze", card.id, "tests/test_new.py"))
        self.assertIn("lite", said)
        self.assertIn("merge gate", said)
        self.assertEqual([], list(freeze.kept_files(self.ctx())))

    def test_under_lite_a_card_that_does_not_exist_is_no_refusal(self):
        self.lite()
        self.one_line(self.cli("claude-bp", "freeze", "0099", "tests/test_new.py"))

    def test_under_full_a_freeze_of_no_open_card_is_refused_as_before(self):
        proc = self.cli("claude-bp", "freeze", "0099", "tests/test_new.py")
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertEqual("no open card 0099 is on the board. A freeze belongs to the card whose "
                         "tests it holds: `claude-bp-plan list` names them.\n", proc.stderr)


class TestTheRiskyPathLine(LiteKeepsNoCards):

    def kind(self) -> str:
        return next(iter(mergecheck.risky_places({RISKY: 0}, self.ctx())))

    def test_under_lite_it_names_the_planner_and_nothing_of_cards_or_the_freeze(self):
        self.lite()
        said = freeze.unplanned_risk(self.ctx(), [RISKY])
        self.assertIn("bestpractice:planner", said)
        self.assertIn(RISKY, said)
        self.assertNotIn("card", said)
        self.assertNotIn("freeze", said)
        self.assertNotIn("frozen", said)

    def test_under_full_it_is_as_before(self):
        self.assertEqual(
            f"{RISKY} is a risky path ({self.kind()}), and no acceptance tests are frozen in this "
            "tree. On a risky path the founder's defaults put `bestpractice:planner` before the "
            "code: the spec from their words, the criteria and failing acceptance tests, frozen "
            "with `claude-bp freeze <card>`. Said once for this tree; nothing is refused, and the "
            "merge still asks an `independent-reviewer` of this diff.",
            freeze.unplanned_risk(self.ctx(), [RISKY]))
