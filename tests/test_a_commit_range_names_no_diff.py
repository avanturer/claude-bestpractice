"""A verdict naming a commit range or a commit names no diff, and counts for nothing (card 0168).

One of #495's reviewers, started in the session's tree and sent to read another, saw that the id
its brief handed it was not its tree's and wrote "VERDICT: 0 blocking on 3e7e12a..HEAD
(84b9eb3)". A range is what changed between two commits, not the diff a merge takes, and a commit
sha is no diff id (card 0137): neither counts, before card 0168 or after it, when the id of the
tree a reviewer reads is one `claude-bp diff-id` prints there.
"""

from __future__ import annotations

from helpers import git
from test_a_verdict_names_the_tree_it_read import TwoTreesCase

from claude_bestpractice import mergecheck


class TestARangeIsNoDiffId(TwoTreesCase):
    def test_a_verdict_on_a_commit_range_of_the_other_tree_counts_for_nothing(self):
        tree, _named = self.sent_to_the_other_tree()
        base = git(["merge-base", "main", "HEAD"], tree)
        head = git(["rev-parse", "HEAD"], tree)
        self.replied("a1", f"Nothing blocks.\nVERDICT: 0 blocking on {base[:8]}..HEAD ({head[:7]})")
        self.assertTrue(self.unreviewed(tree, "feat/b"))
        self.assertIn(mergecheck.UNREVIEWED, self.refused())

    def test_a_verdict_on_a_commit_of_the_other_tree_counts_for_nothing(self):
        tree, _named = self.sent_to_the_other_tree()
        head = git(["rev-parse", "HEAD"], tree)
        self.replied("a1", f"Nothing blocks.\nVERDICT: 0 blocking on {head[:12]}")
        self.assertTrue(self.unreviewed(tree, "feat/b"))
        self.assertIn(mergecheck.UNREVIEWED, self.refused())
