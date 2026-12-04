"""The release proves a merge in minutes: the suite in parts across runners, the serial run beside.

The release workflow ran `make check` in one process: 4365 tests in 1113s, about nineteen
minutes the founder waited on after every merge (card 0057). Now the cheap gates are one job,
the suite is N matrix jobs of `tools/run_tests.py --part i/N`, and the release waits for
both. The serial run, the one place state leaking between tests shows, still runs on the same
commit beside the release and opens an issue when it is red (decision 0157).
"""

from __future__ import annotations

import importlib.util
import re
import unittest

from helpers import REPO_ROOT

RUNNER = REPO_ROOT / "tools" / "run_tests.py"


def runner():
    """`tools/run_tests.py` loaded by path: `tools/` is not a package."""
    spec = importlib.util.spec_from_file_location("claude_bp_run_tests_parts", RUNNER)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def workflow_jobs(text: str) -> dict:
    """Each job of a workflow, by name, as the text under its two-space key in `jobs:`.

    Read off the text: the suite imports nothing outside the standard library, and these
    workflows keep their jobs as plain two-space keys."""
    body = text[text.index("\njobs:\n") + len("\njobs:\n"):]
    jobs: dict = {}
    current = None
    for line in body.splitlines():
        head = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if head:
            current = head.group(1)
            jobs[current] = ""
        elif current is not None:
            jobs[current] += line + "\n"
    return jobs


def job_needs(body: str) -> list:
    """The jobs one job waits for: `needs: x` or `needs: [x, y]`."""
    found = re.search(r"^    needs:\s*\[?([^\]\n]*)\]?\s*$", body, re.M)
    return [n.strip() for n in found.group(1).split(",")] if found else []


class TestAPartIsOneMachinesShareOfTheSuite(unittest.TestCase):
    """The release runs the suite as N matrix jobs, `run_tests.py --part i/N` each.

    Every job computes the split on its own, so the split must come out the same on every
    runner: from the test counts alone, never from a times record one runner has and another
    has not. Then the N parts together are the whole suite, each class in exactly one.
    """

    COUNTS = {"m.A": 40, "m.B": 3, "n.C": 17, "n.D": 1, "o.E": 9, "p.F": 22, "q.G": 5}

    def test_the_parts_are_the_whole_suite_each_class_once(self):
        mod = runner()
        parts = [mod.part_units(self.COUNTS, i, 3) for i in (1, 2, 3)]
        flat = [name for part in parts for name in part]
        self.assertCountEqual(list(self.COUNTS), flat)
        self.assertEqual(len(flat), len(set(flat)))

    def test_every_part_holds_something_when_there_is_enough(self):
        mod = runner()
        self.assertTrue(all(mod.part_units(self.COUNTS, i, 3) for i in (1, 2, 3)))

    def test_the_split_ignores_a_times_record(self):
        """A record written on one runner must not move a class to another part."""
        mod = runner()
        before = [mod.part_units(self.COUNTS, i, 3) for i in (1, 2, 3)]
        mod.read_times = lambda path: {"classes": {"m.B": 900.0, "n.D": 900.0}}
        after = [mod.part_units(self.COUNTS, i, 3) for i in (1, 2, 3)]
        self.assertEqual(before, after)

    def test_more_parts_than_classes_leaves_the_rest_empty(self):
        mod = runner()
        parts = [mod.part_units({"a.X": 1}, i, 3) for i in (1, 2, 3)]
        self.assertEqual([["a.X"], [], []], sorted(parts, key=len, reverse=True))

    def test_a_part_is_written_one_based_over_a_total(self):
        mod = runner()
        self.assertEqual((1, 8), mod.parse_part("1/8"))
        self.assertEqual((8, 8), mod.parse_part("8/8"))
        for wrong in ("0/8", "9/8", "3", "a/b", "1/0", "-1/8"):
            with self.assertRaises(ValueError, msg=wrong):
                mod.parse_part(wrong)


class TestTheReleaseWaitsForEveryPart(unittest.TestCase):

    def test_the_workflow_publishes_only_what_it_proved(self):
        """A release nobody executed is this project's own thesis, broken by its own
        release mechanism. A merge is made through the API, so the pre-push hook that
        guarded the branch never saw the commit being released.

        The proof is split for speed (card 0057): the cheap gates in one job, the suite in N
        matrix jobs of `make test-part`, and the job that creates the release needs both."""
        jobs = workflow_jobs(read(".github/workflows/release.yml"))
        publishing = [name for name, body in jobs.items() if "gh release create" in body]
        self.assertEqual(1, len(publishing), publishing)
        needs = job_needs(jobs[publishing[0]])
        gates = [n for n, b in jobs.items() if "make check-gates" in b]
        suite = [n for n, b in jobs.items() if "make test-part" in b]
        self.assertTrue(gates and suite, "the gates and the sharded suite must each be a job")
        for name in gates + suite:
            self.assertIn(name, needs, f"the release does not wait for {name}")

    def test_the_parts_cover_the_whole_suite(self):
        """`--part i/N` for every i in 1..N, and N in the command equals the matrix's length:
        a part left out is a slice of the suite the tag never waited for."""
        jobs = workflow_jobs(read(".github/workflows/release.yml"))
        body = next(b for b in jobs.values() if "make test-part" in b)
        total = int(re.search(r"PART=\$\{\{ matrix\.part \}\}/(\d+)", body).group(1))
        listed = re.search(r"part:\s*\[([^\]]*)\]", body).group(1)
        self.assertEqual(list(range(1, total + 1)), [int(x) for x in listed.split(",")])

    def test_check_is_the_gates_and_the_suite(self):
        """`make check` is what the release proves, split in two: nothing it held may fall
        out of `check-gates` when the suite moved to its own jobs."""
        makefile = read("Makefile")
        check = re.search(r"^check:(.*)$", makefile, re.M).group(1).split()
        self.assertEqual(["check-gates", "test"], check)
        gates = set(re.search(r"^check-gates:(.*)$", makefile, re.M).group(1).split())
        self.assertNotIn("test", gates)
        self.assertLessEqual(
            {"lint", "docs", "slop", "polyglot", "knowledge", "shipped",
             "manifests", "doctor", "budget"}, gates)

    def test_the_serial_run_stays_and_does_not_hold_the_tag(self):
        """One process is what catches state leaking between tests, which the parts hide.
        It runs beside the release rather than before it, and a red one opens an issue."""
        jobs = workflow_jobs(read(".github/workflows/release.yml"))
        serial = [n for n, b in jobs.items() if re.search(r"run: make test-serial\s*$", b, re.M)]
        self.assertEqual(1, len(serial), "exactly one job runs the suite in one process")
        publishing = next(n for n, b in jobs.items() if "gh release create" in b)
        self.assertNotIn(serial[0], job_needs(jobs[publishing]))
        # The issue is opened by a job after the serial run, so no concurrency group ever
        # sits on the suite itself (card 0122).
        reporting = [b for b in jobs.values()
                     if serial[0] in job_needs(b) and "gh issue create" in b]
        self.assertEqual(1, len(reporting), "one job after the serial run opens its issue")
        self.assertIn(f"needs.{serial[0]}.outputs.suite == 'failure'", reporting[0])
        self.assertIn("issues: write", read(".github/workflows/release.yml"))

    def test_every_job_that_runs_tests_installs_a_runner_first(self):
        """Each job is its own clean runner; one without pytest fails on gate assertions that
        never mention pytest."""
        seen = set()
        for name, body in workflow_jobs(read(".github/workflows/release.yml")).items():
            for target in ("make test-part", "make check-gates", "run: make test-serial"):
                if target in body:
                    seen.add(target)
                    self.assertIn("pip install", body, f"release job {name} has no pytest")
                    self.assertLess(body.index("pip install"), body.index(target), name)
        self.assertEqual({"make test-part", "make check-gates", "run: make test-serial"}, seen)
