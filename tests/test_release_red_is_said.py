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
    """The one job, outside those three, that opens an issue."""
    proving = proving_jobs(all_jobs)
    found = [n for n, b in all_jobs.items()
             if n not in proving and "gh issue create" in b and "run: make test" not in b]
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

    def serial(self) -> str:
        found = [b for b in jobs().values() if re.search(r"run: make test\s*$", b, re.M)]
        self.assertEqual(1, len(found))
        return found[0]

    def test_only_on_main(self):
        body = self.serial()
        step = body[body.rindex("- name:", 0, body.index("gh issue create")):]
        self.assertIn(MAIN_ONLY, step)


class TestOneIssuePerVersion(unittest.TestCase):
    """A rerun or a second red job of the same version comments; it does not open another."""

    def bodies(self) -> list:
        return [b for b in jobs().values() if "gh issue create" in b]

    def test_every_issue_step_looks_for_an_open_one_first(self):
        bodies = self.bodies()
        self.assertEqual(2, len(bodies), "the serial job and the one after the release")
        for body in bodies:
            self.assertIn("gh issue list", body)
            self.assertIn("gh issue comment", body)
            self.assertLess(body.index("gh issue list"), body.index("gh issue create"))

    def test_two_runs_of_one_version_take_turns(self):
        """The look-then-create is not atomic: two red runs of one version close together can
        each find nothing and each open an issue. A concurrency group per version makes the
        second wait for the first; never cancel-in-progress, which would drop a red report."""
        for body in self.bodies():
            group = re.search(r"^    concurrency:\n      group: (.+)$", body, re.M)
            self.assertIsNotNone(group, "a job that opens an issue has no concurrency group")
            self.assertIn("needs.version.outputs.version", group.group(1))
            self.assertIsNotNone(re.search(r"^      cancel-in-progress: false$", body, re.M))
        groups = [re.search(r"^      group: (.+)$", b, re.M).group(1) for b in self.bodies()]
        self.assertEqual(len(groups), len(set(groups)), "each title has its own group")


if __name__ == "__main__":
    unittest.main()
