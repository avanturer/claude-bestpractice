"""Card 0067, part D: a suite past 300 CPU-seconds a full run comes to the board as one card.

`safetynet.test_diet(ctx, cpu_seconds, files, parallel)` is asked after the Stop gate's own full
pytest run over a clean tree: the CPU-seconds the run spent, the seconds each test file took
(read off the run's report, `-o junit_family=xunit1` giving each case its `file=`), and whether
the project declares `-n`. Past 300 CPU-seconds it files one card for the step the suite has
reached (300, 600, 1200, ...), named in the card's title within the six words its file name
keeps, and returns the card's id; "" where nothing was filed. A card for that step anywhere on
the ledger, finished or withdrawn, is never filed again, and nothing else is kept.

The same report is what names the files a red run failed in, every one of them, where the 25
lines of the run's tail name only the last.
"""

from __future__ import annotations

import os
import re

from helpers import RepoCase

from claude_bestpractice import evidence, plan, safetynet, suites

FILES = {"tests/test_fast.py": 1.5, "tests/test_slow.py": 210.0, "tests/test_mid.py": 95.0}
# The flag itself, not a hyphenated word that ends in "-n".
N_FLAG = re.compile(r"(?<![\w-])-n\b")


class TestAHeavySuiteComesAsACard(RepoCase):

    def setUp(self) -> None:
        super().setUp()
        # The suite switches the safety net off for every other fixture (helpers.py).
        saved = os.environ.pop(safetynet.OFF_ENV, None)
        if saved is not None:
            self.addCleanup(os.environ.__setitem__, safetynet.OFF_ENV, saved)
        self.write("app.py", "VERSION = 1\n")
        self.commit("a project")

    def diet(self, cpu_seconds: float, parallel: bool = False) -> str:
        return safetynet.test_diet(self.ctx(), cpu_seconds, dict(FILES), parallel)

    def card(self, card_id: str) -> plan.Task:
        task = plan.find(self.ctx(), card_id)
        self.assertIsNotNone(task, f"card {card_id} is not on the ledger")
        return task

    def move(self, task: plan.Task, state: str) -> None:
        where = plan.plan_dir(self.ctx(), state)
        where.mkdir(parents=True, exist_ok=True)
        task.path.rename(where / task.path.name)

    def test_one_card_per_step_never_again_once_finished_or_withdrawn(self):
        self.assertEqual("", self.diet(299.0), "a suite under 300 CPU-seconds is no card")
        first = self.diet(350.0)
        self.assertTrue(first, "a suite at 350 CPU-seconds filed no card")
        first_title = self.card(first).title
        self.assertIn("300", plan.slug(first_title),
                      "the step is not in the six words the card's file is named by")
        self.assertEqual("", self.diet(420.0), "the same step was filed twice")
        self.move(self.card(first), plan.DONE)
        self.assertEqual("", self.diet(500.0), "a finished card's step was filed again")
        second = self.diet(650.0)
        self.assertTrue(second, "the suite doubled and no card said so")
        self.assertNotEqual(first, second)
        second_title = self.card(second).title
        self.assertIn("600", plan.slug(second_title))
        third = self.diet(1300.0)
        self.assertIn("1200", plan.slug(self.card(third).title))
        self.move(self.card(third), plan.WITHDRAWN)
        self.assertEqual("", self.diet(1250.0), "a withdrawn card's step was filed again")
        for card_id, title in ((first, first_title), (second, second_title)):
            filed = [path.name for state in (*plan.STATES, plan.WITHDRAWN)
                     for path in plan.plan_dir(self.ctx(), state).glob(f"*-{plan.slug(title)}.md")]
            self.assertEqual(1, len(filed), f"card {card_id}'s step is on the ledger as {filed}")

    def test_the_card_names_the_total_the_heaviest_files_and_n_where_none_is_declared(self):
        card = self.card(self.diet(350.0))
        self.assertTrue(card.done_when, "a card a session cannot claim as filed")
        self.assertIn("350", card.body)
        self.assertIn("tests/test_slow.py", card.body)
        self.assertIn("tests/test_mid.py", card.body)
        self.assertLess(card.body.index("tests/test_slow.py"), card.body.index("tests/test_mid.py"),
                        "the heaviest file comes first")
        self.assertRegex(card.body, N_FLAG, "a suite with no -n is not told it could run on more")
        self.move(card, plan.WITHDRAWN)
        declared = self.card(self.diet(700.0, parallel=True))
        self.assertNotRegex(declared.body, N_FLAG, "-n advised to a suite that declares it")


THIRTY = 30


class TestARedRunNamesEveryFileItFailedIn(RepoCase):

    def test_thirty_failing_files_with_no_pytest_config_are_each_named(self):
        names = [f"tests/test_{n:02d}.py" for n in range(1, THIRTY + 1)]
        for name in names:
            self.write(name, "def test_it():\n    assert 'written' == 'not yet'\n")
        self.commit("thirty failing files, and no pytest configuration")
        ctx = self.ctx()
        verdict = evidence.verify(ctx, [], names, None,
                                  [suites.Suite("", ("python3", "-m", "pytest"), False)])
        self.assertFalse(verdict.ok, verdict.reason)
        self.assertEqual(sorted(names), sorted(evidence.failing_files(ctx, verdict)))


if __name__ == "__main__":
    import unittest

    unittest.main()
