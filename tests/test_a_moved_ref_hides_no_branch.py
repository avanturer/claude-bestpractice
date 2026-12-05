"""A branch with commits no pull request held is never hidden by a ref that moved (card 0200).

HOUSEKEEPING (2.30.2, card 0190) hid local branches whose tips sat inside a merged pull request's
head. A record settled before 2.30.2 keeps no `merged_head`, and the branch's CURRENT ref stood in
for it: on a real clone the pull request's branch carried 12 commits made after its squash merge,
never pushed, and a branch cut at one of them, 4 commits GitHub had never seen, dropped off the
NOBODY IS COMING BACK line it had been on (#523). A ref that moved after the merge proves nothing.
"""

from __future__ import annotations

import json
import os
import time
from unittest import mock

import test_a_branch_inside_a_merged_pull_request as inside
from helpers import git
from test_closing_the_work import TreeCase

from claude_bestpractice import pullrequest, store


class TestAMovedRefHidesNoBranch(TreeCase):
    a_branch_with_commits = inside.TestABranchInsideAMergedPullRequest.a_branch_with_commits
    named = inside.TestABranchInsideAMergedPullRequest.named

    def commit_on(self, branch: str, path: str, hours_ago: float = 48.0) -> None:
        """One more commit on `branch`, `hours_ago` old, never pushed anywhere."""
        when = time.strftime("%Y-%m-%dT%H:%M:%S+0000", time.gmtime(time.time() - hours_ago * 3600))
        git(["checkout", "-q", branch], self.repo)
        self.write(path, f"# later on {branch}: {path}\n")
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}):
            git(["add", "-A"], self.repo)
            git(["commit", "-qm", f"after the merge: {path}"], self.repo)
        git(["checkout", "-q", "main"], self.repo)

    def squash_merged_and_kept(self, branch: str, number: int) -> None:
        """`branch`'s pull request squash-merged and settled; the branch stays in this clone."""
        pullrequest.opened(self.ctx(), branch, "main", "s1", number=number)
        git(["merge", "--squash", branch], self.repo)
        git(["commit", "-qm", f"{branch} (#{number})"], self.repo)
        self.trunk()
        pullrequest.reconcile(self.ctx())
        self.assertEqual("merged", pullrequest._records(self.ctx())[branch]["state"],
                         "precondition: the pull request is settled as merged")

    def settled_before_the_head_was_kept(self) -> None:
        """Every record as a version before 2.30.2 wrote it: no `merged_head`."""
        path = store.tier_b(self.ctx(), pullrequest.PR_FILE)
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
        path.write_text("".join(json.dumps({key: value for key, value in row.items()
                                            if key != pullrequest.MERGED_HEAD}) + "\n"
                                for row in rows), encoding="utf-8")

    def a_branch_cut_after_the_merge(self) -> None:
        """#523's repro: `feat/a` merged by squash, then two commits more on it, never pushed,
        and `chore/b` cut at the first of them: no pull request ever held `chore/b`'s commit."""
        self.a_branch_with_commits("feat/a", "src/a.py")
        self.squash_merged_and_kept("feat/a", 700)
        self.commit_on("feat/a", "src/later-1.py")
        git(["branch", "chore/b", "feat/a"], self.repo)
        self.commit_on("feat/a", "src/later-2.py", hours_ago=30.0)

    def test_a_record_with_no_merged_head_hides_nothing_by_the_branch_ref(self):
        self.a_branch_cut_after_the_merge()
        self.settled_before_the_head_was_kept()

        self.assertEqual(["chore/b"], self.named())

    def test_a_kept_merged_head_answers_not_the_ref_that_moved(self):
        self.a_branch_cut_after_the_merge()
        self.assertTrue(pullrequest._records(self.ctx())["feat/a"].get(pullrequest.MERGED_HEAD),
                        "precondition: the settling kept the head the merge took in")

        # `feat/a` itself has commits past its merged head, so it is named too (#526).
        self.assertEqual(["chore/b", "feat/a"], self.named())

    def test_a_branch_inside_the_kept_merged_head_is_still_hidden(self):
        """What card 0190 fixed stays fixed: inside the head the merge really took in."""
        self.a_branch_with_commits("worktree-agent-a1", "src/a1.py")
        git(["checkout", "-q", "-b", "feat/a", "worktree-agent-a1"], self.repo)
        git(["checkout", "-q", "main"], self.repo)
        self.commit_on("feat/a", "src/a.py")
        self.squash_merged_and_kept("feat/a", 701)
        self.commit_on("feat/a", "src/later-1.py", hours_ago=30.0)

        # The agent branch inside the head stays hidden; `feat/a`, with a commit past it, is
        # named (#526).
        self.assertEqual(["feat/a"], self.named())


if __name__ == "__main__":
    import unittest

    unittest.main()
