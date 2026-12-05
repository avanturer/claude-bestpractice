"""Issue #459: a pre-push run that failed stood on a pull request until another push or a Stop.

The pre-push hook records a failed run as a run and nothing more (`claude-bp-ci record-run`), so
the red ledger is empty and `delivery.ready` says "the last run observed on this branch FAILED".
`claude-bp verify` answered "nothing is on record as red in this tree" and ran nothing, and the
FAILED sentence named no run that clears it, where the "never observed" one named two. The only
ways out were another push or the session's next finish (decision 0063, narrowed by this card).
"""

from __future__ import annotations

import os
import subprocess
import sys

from helpers import BIN, RepoCase, git

from claude_bestpractice import delivery, evidence, witness

SIX = "".join(f"def test_{n}():\n    assert True\n\n\n" for n in range(6))
PASSES = "test:\n\tcd backend && python3 -m pytest -q -p no:cacheprovider\n"
FAILS = "test:\n\t@echo '1 failed in 0.1s'; exit 1\n"


class FailedPushCase(RepoCase):
    """A branch with commits of its own, whose pre-push run of `make test` failed."""

    def a_branch_whose_push_failed(self, makefile: str = PASSES) -> None:
        self.write(".gitignore", "__pycache__/\n.pytest_cache/\n")
        self.write("backend/pyproject.toml", "[tool.pytest.ini_options]\ntestpaths = ['tests']\n")
        self.write("backend/tests/test_api.py", SIX)
        self.write("Makefile", makefile)
        self.commit("a backend")
        git(["checkout", "-q", "-b", "feat/x"], self.repo)
        self.write("backend/app.py", "x = 1\n")
        self.commit("feat/x's own work")
        self.hook_records_a_failed_run("make test")

    def hook_records_a_failed_run(self, ran: str) -> None:
        """The pre-push hook's run of the project's check (`run --push`, card 0166), failing: on
        a passing Makefile through what the push's environment gave it, as a flaky push does."""
        self.hook_run_fails(ran)
        self.assertIsNone(evidence.red(self.ctx()), "precondition: a run, not a red record")

    def hook_run_fails(self, ran: str) -> None:
        proc = subprocess.run([sys.executable, str(BIN / "claude-bp-ci"), "run", "--push"],
                              capture_output=True, text=True, cwd=str(self.repo), timeout=300,
                              env={**os.environ, "PYTEST_ADDOPTS": "--no-such-option"})
        self.assertNotEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("recorded a FAILED run", proc.stdout, proc.stdout + proc.stderr)
        self.assertEqual(ran.split(), (evidence.failed_run(self.ctx()) or {}).get("command"))

    def verify(self) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "verify"],
                              capture_output=True, text=True, cwd=str(self.repo), timeout=300)


class TestTheFailedSentenceNamesItsWayOut(FailedPushCase):
    def test_it_names_verify_with_the_recorded_command(self):
        self.a_branch_whose_push_failed()
        said = evidence.unproven(self.ctx())
        self.assertIn("FAILED", said)
        self.assertIn("`claude-bp verify` runs `make test` again, and its pass clears it", said)

    def test_it_names_the_runs_the_never_run_sentence_names(self):
        self.a_branch_whose_push_failed()
        said = evidence.unproven(self.ctx())
        self.assertIn("the session's next finish", said)
        self.assertIn("`git push` where the pre-push hook is installed", said)
        self.assertIn("A run in the session's own shell, or in a Code Mode script, is not one "
                      "this plugin watched", said)


class TestVerifyRerunsTheFailedRun(FailedPushCase):
    def test_a_pass_empties_the_pull_requests_list(self):
        self.a_branch_whose_push_failed()
        self.assertTrue(delivery.ready(self.ctx(), "main"), "precondition: the run stands")
        proc = self.verify()
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertNotIn("nothing is on record as red", proc.stdout)
        self.assertIn("ran `make test` again, where this plugin watched it — passed", proc.stdout)
        self.assertIn("the failed run is answered", proc.stdout)
        self.assertEqual([], delivery.ready(self.ctx(), "main"))
        self.assertEqual(["make", "test"], (evidence.last_green(self.ctx()) or {}).get("command"))
        again = self.verify()
        self.assertEqual(0, again.returncode, again.stdout + again.stderr)
        self.assertIn("nothing was run", again.stdout, "once answered, nothing more to run")

    def test_a_rerun_that_fails_again_is_recorded_red_and_exits_1(self):
        self.a_branch_whose_push_failed(FAILS)
        proc = self.verify()
        self.assertEqual(1, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("FAILED", proc.stdout)
        self.assertEqual(["make", "test"], (evidence.red(self.ctx()) or {}).get("command"))
        self.assertTrue(delivery.ready(self.ctx(), "main"))

    def test_a_rerun_that_cannot_start_exits_1_and_the_run_still_stands(self):
        """Not 0 over a merge the FAILED sentence still refuses: `verify && gh pr merge`."""
        self.a_branch_whose_push_failed()
        self.write("Makefile", "other:\n\ttrue\n")
        self.commit("no test target")
        proc = self.verify()
        self.assertEqual(1, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("still on record", proc.stdout)
        self.assertIn("FAILED", evidence.unproven(self.ctx()))


class TestAnotherBranchsRedRecordHidesNoFailedRun(FailedPushCase):
    """#466 review: a red record `main` left in this tree returned `verify_now` early, before it
    looked for the branch's failed run, and `claude-bp verify` exited 0 over that run."""

    def a_failed_push_beside_mains_red_record(self, makefile: str, mains: str = "make check") -> None:
        self.write(".gitignore", "__pycache__/\n.pytest_cache/\n")
        self.write("backend/pyproject.toml", "[tool.pytest.ini_options]\ntestpaths = ['tests']\n")
        self.write("backend/tests/test_api.py", SIX)
        self.write("Makefile", makefile)
        self.commit("a backend")
        evidence.record_red(self.ctx(), mains.split(), "1 failed")
        git(["checkout", "-q", "-b", "feat/x"], self.repo)
        self.write("backend/app.py", "x = 1\n")
        self.commit("feat/x's own work")
        self.hook_run_fails("make test")
        self.assertEqual("main", (evidence.red(self.ctx()) or {}).get("branch"), "precondition")
        self.assertIsNotNone(evidence.failed_run(self.ctx()), "precondition")

    def test_its_pass_answers_the_failed_run(self):
        self.a_failed_push_beside_mains_red_record(PASSES)
        proc = self.verify()
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("ran `make test` again, where this plugin watched it — passed", proc.stdout)
        self.assertIn("the failed run is answered", proc.stdout)
        self.assertIsNone(evidence.failed_run(self.ctx()))

    def test_its_pass_leaves_mains_record_of_the_same_command(self):
        """A pass on `feat/x` is not `main`'s code passing, whatever command both ran."""
        self.a_failed_push_beside_mains_red_record(PASSES, mains="make test")
        proc = self.verify()
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIsNone(evidence.failed_run(self.ctx()))
        entry = evidence.red(self.ctx()) or {}
        self.assertEqual(("main", ["make", "test"]), (entry.get("branch"), entry.get("command")))

    def test_a_rerun_that_fails_again_exits_1(self):
        self.a_failed_push_beside_mains_red_record(FAILS)
        proc = self.verify()
        self.assertEqual(1, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("still on record", proc.stdout)

    def test_a_rerun_that_fails_again_leaves_mains_record(self):
        """Decision 0064: another branch's record is never dropped, and `record_red` keeps one
        record per tree, so the rerun failing here would have written over `main`'s."""
        self.a_failed_push_beside_mains_red_record(FAILS)
        mains = evidence.red(self.ctx())
        self.assertEqual(1, self.verify().returncode)
        self.assertEqual(mains, evidence.red(self.ctx()))
        self.assertIsNotNone(evidence.failed_run(self.ctx()))

    def test_the_gates_own_pass_is_this_branchs_green(self):
        """The second place a green is written (`_judge_witnessed`, the gate's own runner):
        over `main`'s record of the same runner it records `feat/x`'s green and clears nothing."""
        self.write("tests/test_api.py", SIX)
        self.commit("six tests")
        evidence.record_red(self.ctx(), ["pytest"], "1 failed, 5 passed in 0.1s", executed=6)
        git(["checkout", "-q", "-b", "feat/x"], self.repo)
        seen = witness.Witnessed(0, 6, 0, "6 passed in 0.1s", "pytest")
        verdict = evidence._judge_witnessed(self.ctx(), seen, None, "")
        self.assertTrue(verdict.ok and not verdict.unverified, verdict.reason)
        self.assertEqual(["pytest"], (evidence.last_green(self.ctx()) or {}).get("command"))
        self.assertEqual("main", (evidence.red(self.ctx()) or {}).get("branch"))
        self.assertIsNone(evidence.last_green(self.ctx(), "main"))


if __name__ == "__main__":
    import unittest

    unittest.main()
