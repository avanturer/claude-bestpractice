"""Card 0067, after review: where the card's tests cannot answer for a dirty tree, the whole suite
runs, and a stop of that whole run is recorded as cut short.

A change to a file that may hold pytest's section (`pyproject.toml`, `setup.cfg`, `tox.ini`)
bends every test; a changed file of a suite none of the card's tests is in would go unrun; and the
founder stopping the whole run the card's tests fell back to is decision 0044's cut short, which
only a stopped run of the card's tests themselves is not.
"""

from __future__ import annotations

from helpers import RepoCase

from claude_bestpractice import evidence, suites, witness

PYTEST = ("python3", "-m", "pytest")
A_TEST = "def test_one():\n    assert True\n"
ANOTHER = "def test_one():\n    assert 1\n"


class TestAChangedSharedConfigOwesTheWholeSuite(RepoCase):
    """An edit to a file whose pytest section bends every test runs the whole suite, whatever
    part of the file it touched."""

    def setUp(self) -> None:
        super().setUp()
        self.write("app.py", "VERSION = 1\n")
        self.write("tests/test_a.py", A_TEST)
        for name in evidence.SHARED_CONFIGS:
            self.write(name, "")
        self.commit("a suite with every shared config")
        self.plan = [suites.Suite("", PYTEST, False)]

    def test_each_shared_config_owes_the_whole_suite(self):
        self.write("tests/test_a.py", ANOTHER)
        self.assertEqual(["tests/test_a.py"],
                         evidence.the_cards_tests(self.ctx(), ["tests/test_a.py"], self.plan))
        for name, text in (("pyproject.toml", "[tool.pytest.ini_options]\naddopts = '-k nothing'\n"),
                           ("setup.cfg", "[tool:pytest]\naddopts = -k nothing\n"),
                           ("tox.ini", "[pytest]\naddopts = -k nothing\n")):
            with self.subTest(name):
                self.write(name, text)
                self.assertEqual([], evidence.the_cards_tests(
                    self.ctx(), [name, "tests/test_a.py"], self.plan))
                self.write(name, "")


class TestASuiteNoneOfTheCardsTestsIsInRunsWhole(RepoCase):
    """`backend/` and `worker/`: a test of the backend's beside an edit to the worker's code leaves
    nothing of the worker's run, so the whole plan runs."""

    def setUp(self) -> None:
        super().setUp()
        for part in ("backend", "worker"):
            self.write(f"{part}/app.py", "VERSION = 1\n")
            self.write(f"{part}/tests/test_{part}.py", A_TEST)
        self.commit("two suites")
        self.plan = [suites.Suite("backend/", PYTEST, False), suites.Suite("worker/", PYTEST, False)]

    def test_an_edit_in_the_other_suite_owes_the_whole_plan(self):
        self.write("worker/app.py", "VERSION = 2\n")
        self.write("backend/tests/test_backend.py", ANOTHER)
        changed = ["backend/tests/test_backend.py", "worker/app.py"]
        self.assertEqual([], evidence.the_cards_tests(self.ctx(), changed, self.plan))

    def test_an_edit_beside_the_test_in_its_own_suite_runs_the_card_s_tests(self):
        self.write("backend/app.py", "VERSION = 2\n")
        self.write("backend/tests/test_backend.py", ANOTHER)
        changed = ["backend/app.py", "backend/tests/test_backend.py"]
        self.assertEqual(["backend/tests/test_backend.py"],
                         evidence.the_cards_tests(self.ctx(), changed, self.plan))


class TestAStoppedRunSaysWhetherItWasTheCardsTests(RepoCase):
    """What the Stop gate reads to decide whether a stopped run is recorded as cut short."""

    def setUp(self) -> None:
        super().setUp()
        self.write("backend/app.py", "VERSION = 1\n")
        self.write("backend/tests/test_backend.py", A_TEST)
        self.commit("one suite")
        self.write("backend/app.py", "VERSION = 2\n")
        self.write("backend/tests/test_backend.py", ANOTHER)
        self.plan = [suites.Suite("backend/", PYTEST, False)]
        self.changed = ["backend/app.py", "backend/tests/test_backend.py"]

    def stopped(self, only: list[str]) -> witness.FounderSpoke:
        with witness.until_spoken(lambda: True):
            with self.assertRaises(witness.FounderSpoke) as raised:
                evidence.verify(self.ctx(), [], self.changed, None, self.plan, only=only)
        return raised.exception

    def test_a_stopped_run_of_the_card_s_tests_says_so(self):
        self.assertIsInstance(self.stopped(["backend/tests/test_backend.py"]),
                              evidence.CardsTestsStopped)

    def test_a_stopped_whole_run_the_card_s_tests_fell_back_to_does_not(self):
        # Named outside every suite of the plan, the card's tests answer nothing, and the whole
        # plan runs: stopped, that run is the suite's, and the gate records it as cut short.
        spoke = self.stopped(["elsewhere/test_elsewhere.py"])
        self.assertNotIsInstance(spoke, evidence.CardsTestsStopped)
