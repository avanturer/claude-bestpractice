"""A suite whose runner is missing from the committed tree's checkout says nothing about the code.

The clean re-run checks the committed tree out where no `node_modules` and no virtualenv exist:
those are ignored by git, so a JavaScript project's `npm test` there ends `sh: 1: vitest: not
found`. Reported as "FAILS on the committed tree", it blocked a session three times over a suite
that never started. A missing program is read as the shell reports it, by exit status 127, held to
real `npm` and `sh` here rather than to a sample of their words.
"""

from __future__ import annotations

import json
import shutil
import unittest

from helpers import RepoCase

from claude_bestpractice import evidence


class TestAMissingRunnerOnTheCommittedTreeIsUnverified(RepoCase):
    def test_a_shell_that_cannot_find_the_runner_is_no_verdict(self):
        self.write("README", "x\n")
        self.commit()
        verdict = evidence.clean_rerun(self.ctx(), ["sh", "-c", "no-such-runner-a1b2c3 run"])
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertTrue(verdict.unverified, verdict.reason)

    @unittest.skipUnless(shutil.which("npm"), "npm is what is being held to")
    def test_npm_test_with_its_runner_not_installed_is_no_verdict(self):
        self.write("package.json", json.dumps(
            {"name": "p", "version": "1.0.0", "scripts": {"test": "vitest run"}}))
        self.write(".gitignore", "node_modules/\n")
        self.commit()
        verdict = evidence.clean_rerun(self.ctx(), ["npm", "test", "--silent"])
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertTrue(verdict.unverified, verdict.reason)

    def test_a_runner_that_is_not_a_program_at_all_is_no_verdict(self):
        self.write("README", "x\n")
        self.commit()
        verdict = evidence.clean_rerun(self.ctx(), ["no-such-runner-a1b2c3"])
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertTrue(verdict.unverified, verdict.reason)

    def test_a_suite_that_ran_and_failed_is_still_red(self):
        self.write("README", "x\n")
        self.commit()
        verdict = evidence.clean_rerun(self.ctx(), ["sh", "-c", "echo '1 failed'; exit 1"])
        self.assertFalse(verdict.ok)
        self.assertIn("FAILS on the committed tree", verdict.reason)


if __name__ == "__main__":
    unittest.main()
