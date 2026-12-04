"""The plugin's merge of a pull request keeps the merged commits reachable from the trunk (card 0148).

Claude Code removes an isolated agent's worktree only when its commits are reachable from
elsewhere. A squash merge lands the same content as one new commit, so an agent's commits merged
into a release branch that was squash-merged never become reachable from main, and every agent
worktree and branch stayed: 54 trees and 83 branches in four days here. A merge commit keeps
them reachable, so the merge the plugin names is `--merge` wherever the repository allows it.
"""

from __future__ import annotations

import json
import unittest
from unittest import mock

import helpers  # noqa: F401  (puts the plugin's lib on the path)

from claude_bestpractice import pullrequest, stack


def flag_for(allowed: dict | None) -> str:
    answer = None if allowed is None else json.dumps(allowed)
    with mock.patch.object(stack, "_gh", return_value=answer):
        return stack.merge_flag(mock.sentinel.ctx)


class MergeFlag(unittest.TestCase):
    def test_a_merge_commit_wherever_the_repository_allows_one(self):
        self.assertEqual("--merge", flag_for({"squashMergeAllowed": True, "mergeCommitAllowed": True,
                                              "rebaseMergeAllowed": True}))
        self.assertEqual("--merge", flag_for({"squashMergeAllowed": True,
                                              "mergeCommitAllowed": True}))

    def test_squash_only_where_merge_commits_are_off(self):
        self.assertEqual("--squash", flag_for({"squashMergeAllowed": True,
                                               "mergeCommitAllowed": False,
                                               "rebaseMergeAllowed": True}))

    def test_rebase_only_where_it_is_all_the_repository_allows(self):
        self.assertEqual("--rebase", flag_for({"rebaseMergeAllowed": True}))

    def test_a_merge_commit_where_github_cannot_say(self):
        self.assertEqual("--merge", flag_for(None))
        self.assertEqual("--merge", flag_for({}))



class LinearHistory(unittest.TestCase):
    """A branch rule requiring linear history refuses a merge commit while the repository still
    says `mergeCommitAllowed`, so every merge the plugin names says what to type there."""

    def test_the_stack_step_says_squash_where_the_trunk_requires_linear_history(self):
        landing = stack._Landing(1, "feat/a", "main", "abc", [], {})
        with mock.patch.object(stack, "merge_flag", return_value="--merge"), \
                mock.patch.object(stack, "_keep"), mock.patch.object(stack, "_trees", return_value={}):
            step = stack._before_the_merge(mock.sentinel.ctx, landing,
                                           stack.Pull(1, "feat/a", "main", "abc"), {})
        self.assertEqual("gh pr merge 1 --merge --delete-branch", step.run)
        self.assertIn("linear history, `--squash`", step.said)


class TheGateNamesAMergeCommit(unittest.TestCase):
    """The merge gate's refusals hand the session a command to retype; one that says `--squash`
    is copied, and the agents' commits stay unreachable again."""

    def refusals(self) -> dict[str, str]:
        return {
            "unreadable": pullrequest._UNREADABLE_MERGE,
            "nameless": pullrequest._nameless_merge(["gh", "pr", "merge", "feat/x"], "feat/x"),
            "unplaceable": pullrequest.unplaceable("cd $TREE && gh pr merge"),
        }

    def test_each_refusal_names_a_merge_commit_and_squash_only_for_linear_history(self):
        for name, said in self.refusals().items():
            with self.subTest(name):
                self.assertIn("gh pr merge <number> --merge\n", said)
                self.assertNotIn("--squash\n", said)
                self.assertIn("linear history, `--squash`", said)


if __name__ == "__main__":
    unittest.main()
