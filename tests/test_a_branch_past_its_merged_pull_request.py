"""A branch with commits past its merged pull request is listed (card 0203, #526).

NOBODY IS COMING BACK TO THESE left out every local branch whose name a pull request record here
answered to, merged ones included. On a real clone fix/ozon-link-card carried 12 commits made after
#1044 merged under the same name, commits no pull request ever held, and the line never named it.
A merged record hides its branch only while the branch's tip is inside the head the merge took in.
"""

from __future__ import annotations

import os
import time
from unittest import mock

from helpers import git
from test_closing_the_work import TreeCase

from claude_bestpractice import pullrequest


class TestABranchPastItsMergedPullRequest(TreeCase):
    def commit_on(self, name: str, path: str, start: str = "", hours_ago: float = 96.0) -> None:
        """One commit on `path` on branch `name` (made off `start` where given), `hours_ago` old."""
        when = time.strftime("%Y-%m-%dT%H:%M:%S+0000", time.gmtime(time.time() - hours_ago * 3600))
        git(["checkout", "-q", *(["-b", name, start] if start else [name])], self.repo)
        self.write(path, f"# {name} {path}\n")
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}):
            git(["add", "-A"], self.repo)
            git(["commit", "-qm", f"work on {name}"], self.repo)
        git(["checkout", "-q", "main"], self.repo)

    def squash_merged_keeping_the_branch(self, branch: str, number: int) -> None:
        """`branch`'s pull request squash-merged and settled merged; the local branch stays."""
        pullrequest.opened(self.ctx(), branch, "main", "s1", number=number)
        git(["merge", "--squash", branch], self.repo)
        git(["commit", "-qm", f"{branch} (#{number})"], self.repo)
        self.trunk()
        pullrequest.reconcile(self.ctx())
        record = pullrequest._records(self.ctx())[branch]
        self.assertEqual("merged", record["state"], "precondition: settled as merged")
        self.assertTrue(pullrequest._merged_head(record), "precondition: its head is kept")

    def named(self) -> list[str]:
        return [name for name, _age in pullrequest.branches_without_one(self.ctx(), hours=12)]

    def test_commits_past_the_merged_head_under_the_same_name_are_named(self):
        self.commit_on("fix/ozon-link-card", "src/link.py", start="main")
        self.squash_merged_keeping_the_branch("fix/ozon-link-card", 1044)
        self.commit_on("fix/ozon-link-card", "src/after.py")

        self.assertEqual(["fix/ozon-link-card"], self.named())

    def test_a_branch_whose_tip_is_inside_its_merged_head_is_not(self):
        self.commit_on("fix/ozon-link-card", "src/link.py", start="main")
        self.squash_merged_keeping_the_branch("fix/ozon-link-card", 1044)

        self.assertEqual([], self.named())


if __name__ == "__main__":
    import unittest

    unittest.main()
