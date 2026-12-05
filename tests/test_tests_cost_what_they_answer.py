"""Card 0067, parts E and F and this repository: the planner writes tests that cost what they
answer, the decision is on record, and `make check-fast` runs the suite once, on the floor.

The planner's step 4 asks for a card's tests at the cheapest level where the criterion shows, at
most one through the outer boundary on the main path, in a new file of their own (the freeze
holds files), never by mocking the project's own modules. The decision record narrows 0004 and
0013 to "the whole suite runs where its answer is used" and names 0012, 0034 and 0063. The
repository's own suite ran twice in `check-fast` (`test-fast` on 3.13, `test-release-python`
on the release's Python); it runs once, on `MIN_PYTHON`, the floor the README declares, which the
release workflow runs too.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import unittest
from pathlib import Path

from claude_bestpractice import MIN_PYTHON

REPO = Path(__file__).resolve().parent.parent
DECISIONS = REPO / ".claude" / "decisions"
# The last decision before this card's.
BEFORE = 157


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


class TestThePlannerWritesTestsThatCostWhatTheyAnswer(unittest.TestCase):

    def step_four(self) -> str:
        text = read("plugin/agents/planner.md")
        found = re.search(r"^4\. (.*?)^5\. ", text, re.S | re.M)
        self.assertIsNotNone(found, "planner.md has no step 4")
        return " ".join(found.group(1).split())

    def test_cheapest_level_at_most_one_through_the_boundary_in_a_new_file(self):
        step = self.step_four()
        self.assertNotIn("at least one per criterion, through the outer boundary", step,
                         "every criterion is still sent through the outer boundary")
        self.assertRegex(step, r"(?i)cheapest")
        self.assertRegex(step, r"(?i)at most one[^.]*outer boundary|outer boundary[^.]*at most one")
        self.assertRegex(step, r"(?i)new file")
        self.assertRegex(step, r"(?i)never by mocking the project's own modules")


class TestTheDecisionIsOnRecord(unittest.TestCase):

    def test_a_record_after_0157_narrows_0004_and_0013_to_the_cards_tests(self):
        records = [path for path in DECISIONS.glob("[0-9][0-9][0-9][0-9]-*.md")
                   if int(path.name[:4]) > BEFORE]
        named = [path for path in records if "card's tests" in path.read_text(encoding="utf-8")]
        self.assertEqual(1, len(named), [path.name for path in records])
        text = named[0].read_text(encoding="utf-8")
        for number in ("0004", "0013", "0012", "0034", "0063"):
            self.assertIn(number, text, f"the record does not name decision {number}")
        for heading in ("## Decision", "## Why", "## Rejected", "## Cost accepted"):
            self.assertIn(heading, text)


class TestCheckFastRunsTheSuiteOnce(unittest.TestCase):

    def test_the_release_workflow_runs_the_floor(self):
        versions = re.findall(r'python-version:\s*"([0-9.]+)"', read(".github/workflows/release.yml"))
        self.assertTrue(versions)
        self.assertEqual({".".join(map(str, MIN_PYTHON))}, set(versions))

    @unittest.skipIf(shutil.which("make") is None, "no make here")
    def test_one_prerequisite_of_check_fast_runs_the_suite_and_on_the_floor(self):
        prerequisites = re.search(r"^check-fast-steps:(.*)$", read("Makefile"), re.M).group(1).split()
        running = {}
        for target in prerequisites:
            said = subprocess.run(["make", "-n", "-s", target], cwd=str(REPO), capture_output=True,
                                  text=True, timeout=60).stdout
            if "tools/run_tests.py" in said:
                running[target] = said
        self.assertEqual(1, len(running), f"the suite runs in {sorted(running)}")
        self.assertRegex(next(iter(running.values())), r"--python[ =]" + re.escape(".".join(map(str, MIN_PYTHON))) + r"\b")


if __name__ == "__main__":
    unittest.main()
