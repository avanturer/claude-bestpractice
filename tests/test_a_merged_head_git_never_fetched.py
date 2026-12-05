"""A merged head git does not have still hides its branch by name; the line says "recorded here"
(card 0203, review of #526's fix and #526's second half).

A merged record hid its branch by name until card 0203 let a kept head take over: the branch is
listed unless its tip is inside that head. But the head GitHub merged ("Update branch", then a
squash) is one this clone may never have fetched, and a head git does not have answers nothing:
the branch was listed though the trunk had taken its pull request in. Such a record hides by name
again.

The start never asks GitHub what it has open, so a pull request opened elsewhere, or one whose
open record aged out of the log, is unknown here: fuddy's feat/mm-session-host, open as draft
#1097, read "no pull request this clone has seen". The line says what it knows: none is recorded
here, and `gh pr list --head` asks GitHub.
"""

from __future__ import annotations

import test_a_branch_past_its_merged_pull_request as past
import test_closing_the_work as closing
from helpers import git
from test_closing_the_work import TreeCase

from claude_bestpractice import pullrequest


class TestAMergedHeadGitNeverFetched(TreeCase):
    commit_on = past.TestABranchPastItsMergedPullRequest.commit_on
    named = past.TestABranchPastItsMergedPullRequest.named

    def test_a_merged_head_git_does_not_have_hides_its_branch_by_name(self):
        self.commit_on("fix/updated-on-github", "src/fix.py", start="main")
        pullrequest.opened(self.ctx(), "fix/updated-on-github", "main", "s1", number=1080)
        git(["merge", "--squash", "fix/updated-on-github"], self.repo)
        git(["commit", "-qm", "fix/updated-on-github (#1080)"], self.repo)
        self.trunk()
        # GitHub's headRefOid: the merge commit "Update branch" made there, never fetched here.
        pullrequest.settle(self.ctx(), "fix/updated-on-github", pullrequest.MERGED, head="ab" * 20)
        record = pullrequest._records(self.ctx())["fix/updated-on-github"]
        self.assertEqual("ab" * 20, pullrequest._merged_head(record), "precondition: GitHub's head")

        self.assertEqual([], self.named())

    def test_the_line_says_no_pull_request_is_recorded_here(self):
        self.commit_on("feat/mm-session-host", "src/host.py", start="main", hours_ago=24 * 40)
        self.trunk()
        said = closing.TestTheBoardSaysIt.board(self)
        line = next((row for row in said.splitlines() if "NOBODY IS COMING BACK" in row), "")
        self.assertIn("feat/mm-session-host (40d, no pull request recorded here)", line, said)
        self.assertNotIn("has seen", line)


if __name__ == "__main__":
    import unittest

    unittest.main()
