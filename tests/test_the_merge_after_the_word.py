"""Issue #268: a green run of the founder's own `test_command` did not take off the red record of
the gate's `pytest`. (Its other half, "UNVERIFIED finish" on a merge, is gone with decision 0144.)

`gh pr merge 954 --admin --squash` was refused over two items: "the test suite is red —
recorded for `pytest`, 1h ago; that same command passing clears it", and "this branch carries
an UNVERIFIED finish". The founder was shown it and answered `+merge`. The same merge on the
same head was refused with the same two items, and so was the GitHub tool's.

The red record came from the gate's own run on Stop, made while the pre-push hook's `make ci`
ran beside it. `test_command` is `make test`, and it passed 7488 after that. Nothing it can
print is `pytest`, so the record stood.
"""

from __future__ import annotations

import subprocess
import sys
import unittest

from helpers import BIN, RepoCase

from claude_bestpractice import evidence, suites

SIX_TESTS = "".join(f"def test_{n}():\n    assert True\n\n\n" for n in range(6))


class TestTheFoundersCommandAnswersForTheGatesRun(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_app.py", SIX_TESTS)
        self.write("Makefile", "test:\n\tpython3 -m pytest -q\n")
        self.commit("six tests")
        evidence.record_red(self.ctx(), ["pytest"], "1 failed, 5 passed", executed=6)

    def test_their_test_command_passing_clears_the_gates_record(self):
        self.configure(test_command=["make", "test"])
        self.assertTrue(evidence.record_green(self.ctx(), ["make", "test"]))
        self.assertIsNone(evidence.red(self.ctx()))
        self.assertEqual("", evidence.red_problem(self.ctx()))

    def test_the_pre_push_hooks_green_does_it(self):
        """The hook's run of their `make test` (`run --push`, card 0166), passing."""
        self.configure(test_command=["make", "test"])
        proc = subprocess.run([sys.executable, str(BIN / "claude-bp-ci"), "run", "--push"],
                              capture_output=True, text=True, cwd=str(self.repo), timeout=300)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("cleared the recorded failure", proc.stdout, proc.stdout + proc.stderr)
        self.assertIsNone(evidence.red(self.ctx()))

    def test_the_refusal_names_their_command(self):
        """And the run that makes it, where this plugin watches it (#287)."""
        self.configure(test_command=["make", "test"])
        said = evidence.red_problem(self.ctx())
        self.assertIn("recorded for `pytest`", said)
        self.assertIn("`claude-bp verify` runs `make test`, the test_command in config.json", said)

    def test_a_command_only_detected_does_not(self):
        """`make test` found by looking at the Makefile is this plugin's guess, not their word."""
        self.assertFalse(evidence.record_green(self.ctx(), ["make", "test"]))
        self.assertIsNotNone(evidence.red(self.ctx()))
        self.assertNotIn("runs `make test`", evidence.red_problem(self.ctx()))

    def test_another_recipe_does_not(self):
        self.configure(test_command=["make", "test"])
        self.assertFalse(evidence.record_green(self.ctx(), ["make", "check"]))
        self.assertIsNotNone(evidence.red(self.ctx()))

    def test_a_smaller_suite_does_not(self):
        """The failing test deleted, their command passes over what is left."""
        self.configure(test_command=["make", "test"])
        self.write("tests/test_app.py", "def test_0():\n    assert True\n")
        self.commit("drop five tests")
        self.assertFalse(evidence.record_green(self.ctx(), ["make", "test"]))
        self.assertIsNotNone(evidence.red(self.ctx()))

    def test_a_suites_own_command_answers_for_its_path(self):
        self.write("backend/tests/test_api.py", SIX_TESTS)
        self.commit("a backend")
        backend = suites.Suite("backend/", ("make", "test"), True)
        evidence.record_red(self.ctx(), ["pytest"], "1 failed, 5 passed", backend, executed=6)
        self.configure(test_commands={"backend/": "make test"})
        self.assertTrue(evidence.clear_red(self.ctx(), ["make", "test"], None, backend))


if __name__ == "__main__":
    unittest.main()
