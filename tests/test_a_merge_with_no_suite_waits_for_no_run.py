"""A repository with no suite has nothing to be green, so its merge waits for no run (decision 0144).

The merge asks for the suite passing on the head's tree. A repository with no `make check`, no
declared test command and no runner found has no run that could pass, and a merge held for one
would wait for good.
"""

from __future__ import annotations

import unittest

from helpers import RepoCase

from claude_bestpractice import mergecheck


class TestAMergeWithNoSuiteWaitsForNoRun(RepoCase):
    def test_a_repository_with_nothing_to_run_has_no_suite(self):
        self.write("README.md", "notes\n")
        self.commit()
        self.assertFalse(mergecheck._has_a_suite(self.ctx()))

    def test_a_make_check_target_is_a_suite(self):
        self.write("Makefile", "check:\n\ttrue\n")
        self.commit()
        self.assertTrue(mergecheck._has_a_suite(self.ctx()))

    def test_a_make_check_fast_target_is_a_suite(self):
        """The pre-push hook runs `make check-fast` where the Makefile has it and records its
        green, so a repository with only that target has a run that can pass."""
        self.write("Makefile", "check-fast:\n\ttrue\n")
        self.commit()
        self.assertTrue(mergecheck._has_a_suite(self.ctx()))

    def test_a_python_test_file_is_a_suite(self):
        self.write("tests/test_a.py", "def test_a():\n    assert True\n")
        self.commit()
        self.assertTrue(mergecheck._has_a_suite(self.ctx()))


if __name__ == "__main__":
    unittest.main()
