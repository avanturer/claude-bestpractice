"""A red release on main is said where the next session looks: one issue per version.

v2.28.0, v2.29.0 and v2.29.1 failed one after another and nobody saw it for about 26 hours:
only the serial job opened an issue, and the gates, the suite parts and the release itself said
nothing outside the Actions tab (card 0122). Now a job after them opens the issue when any of
them fails, and comments on the one already open for that version rather than opening another.
Only on main: a proof dispatched from another branch is someone's experiment, not a release.
"""

from __future__ import annotations

import re
import unittest

from helpers import REPO_ROOT
from test_release_runs_in_parts import job_needs, workflow_jobs

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release.yml"
MAIN_ONLY = "github.ref == 'refs/heads/main'"


def jobs() -> dict:
    return workflow_jobs(WORKFLOW.read_text(encoding="utf-8"))


def job_if(body: str) -> str:
    found = re.search(r"^    if:\s*(.+)$", body, re.M)
    return found.group(1) if found else ""


def proving_jobs(all_jobs: dict) -> list:
    """The jobs whose failure means the release did not happen: gates, parts, the release."""
    names = [n for n, b in all_jobs.items()
             if "make check-gates" in b or "make test-part" in b or "gh release create" in b]
    assert len(names) == 3, names
    return names


def saying_job(all_jobs: dict) -> str:
    """The one job, outside those three, that opens an issue when one of them fails."""
    proving = proving_jobs(all_jobs)
    found = [n for n, b in all_jobs.items()
             if n not in proving and "gh issue create" in b
             and set(proving) <= set(job_needs(b))]
    assert len(found) == 1, found
    return found[0]


def serial_job(all_jobs: dict) -> str:
    found = [n for n, b in all_jobs.items() if re.search(r"run: make test-serial\s*$", b, re.M)]
    assert len(found) == 1, found
    return found[0]


class TestARedReleaseOpensAnIssue(unittest.TestCase):

    def test_it_waits_for_the_gates_the_parts_and_the_release(self):
        all_jobs = jobs()
        name = saying_job(all_jobs)
        needs = job_needs(all_jobs[name])
        for proving in proving_jobs(all_jobs):
            self.assertIn(proving, needs, f"{name} does not hear when {proving} fails")

    def test_it_runs_only_when_one_of_them_failed(self):
        all_jobs = jobs()
        self.assertIn("failure()", job_if(all_jobs[saying_job(all_jobs)]))

    def test_it_runs_only_on_main(self):
        all_jobs = jobs()
        self.assertIn(MAIN_ONLY, job_if(all_jobs[saying_job(all_jobs)]))

    def test_it_names_the_version_and_the_run(self):
        all_jobs = jobs()
        body = all_jobs[saying_job(all_jobs)]
        self.assertIn("needs.version.outputs.version", body)
        self.assertIn("actions/runs/${{ github.run_id }}", body)

    def test_it_adds_no_action(self):
        """gh is on every runner, and the serial step already uses it."""
        all_jobs = jobs()
        self.assertNotRegex(all_jobs[saying_job(all_jobs)], r"^\s*-?\s*uses:", )


class TestTheSerialRunIsSaidTheSameWay(unittest.TestCase):
    """The serial run's issue is a job of its own after it: a concurrency group on the serial
    job itself would cancel a pending serial run when a newer one queues (decision 0157)."""

    def reporting(self) -> str:
        all_jobs = jobs()
        serial = serial_job(all_jobs)
        found = [b for n, b in all_jobs.items()
                 if serial in job_needs(b) and "gh issue create" in b]
        self.assertEqual(1, len(found), "one job after the serial run opens its issue")
        return found[0]

    def test_only_on_main(self):
        self.assertIn(MAIN_ONLY, job_if(self.reporting()))

    def test_only_when_the_suite_itself_failed(self):
        """A checkout or pip failure is no claim about tests."""
        all_jobs = jobs()
        serial = serial_job(all_jobs)
        cond = job_if(self.reporting())
        self.assertIn("always()", cond)
        self.assertIn(f"needs.{serial}.outputs.suite == 'failure'", cond)
        self.assertRegex(all_jobs[serial], r"suite: \$\{\{ steps\.serial\.outcome \}\}")
        # The output reads the step by its id: renamed, the output is empty and nothing reports.
        steps = re.split(r"(?m)^      - ", all_jobs[serial])
        suite = [s for s in steps if re.search(r"(?m)^        run: make test-serial\s*$", s)]
        self.assertEqual(1, len(suite))
        self.assertRegex(suite[0], r"(?m)^        id: serial\s*$")

    def test_the_serial_run_has_no_concurrency_group(self):
        all_jobs = jobs()
        self.assertNotRegex(all_jobs[serial_job(all_jobs)], r"(?m)^    concurrency:")


class TestOneIssuePerVersion(unittest.TestCase):
    """A rerun or a second red job of the same version comments; it does not open another."""

    def bodies(self) -> list:
        return [b for b in jobs().values() if "gh issue create" in b]

    def test_every_issue_step_looks_for_an_open_one_first(self):
        bodies = self.bodies()
        self.assertEqual(2, len(bodies), "one after the serial run, one after the release")
        for body in bodies:
            self.assertIn("gh issue list", body)
            self.assertIn("gh issue comment", body)
            self.assertLess(body.index("gh issue list"), body.index("gh issue create"))

    def test_two_runs_of_one_version_take_turns(self):
        """The look-then-create is not atomic: two red runs of one version close together can
        each find nothing and each open an issue. A concurrency group per version makes the
        second wait for the first; never cancel-in-progress, which would drop a red report. The group orders the reports
        only, never a suite run."""
        for body in self.bodies():
            group = re.search(r"^    concurrency:\n      group: (.+)$", body, re.M)
            self.assertIsNotNone(group, "a job that opens an issue has no concurrency group")
            self.assertIn("needs.version.outputs.version", group.group(1))
            self.assertIsNotNone(re.search(r"^      cancel-in-progress: false$", body, re.M))
            # queue: max: a third run of one version waits rather than cancelling the second.
            self.assertIsNotNone(re.search(r"^      queue: max$", body, re.M))
        groups = [re.search(r"^      group: (.+)$", b, re.M).group(1) for b in self.bodies()]
        self.assertEqual(len(groups), len(set(groups)), "each title has its own group")


if __name__ == "__main__":
    unittest.main()
