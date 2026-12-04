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

from claude_bestpractice import stack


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


if __name__ == "__main__":
    unittest.main()
