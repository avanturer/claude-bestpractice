"""What `pullrequest.collisions` says turns on `git merge-tree`'s exit code alone.

`_collision` names another open pull request only where `git merge-tree --write-tree` exits 1, a
conflict. Any other code is git unable to say (before 2.38 there is no `--write-tree`, and it
exits 129 on the option), and that names nobody: a hand-off must not call two pull requests in
conflict on an answer git never gave. No test reached that branch.
"""

from __future__ import annotations

from unittest import mock

from claude_bestpractice import gitctx, pullrequest

from test_two_trees_on_one_file_are_a_merge_to_expect import TreesCase

REAL_STATUS = gitctx._status


def merge_tree_exits(code: int):
    """`gitctx._status` as it is, except that `git merge-tree` exits `code`."""
    def status(args, *rest, **kwargs):
        if args and args[0] == "merge-tree":
            return code, ""
        return REAL_STATUS(args, *rest, **kwargs)
    return mock.patch.object(gitctx, "_status", side_effect=status)


class TestMergeTreesExitCodeDecides(TreesCase):
    def setUp(self) -> None:
        super().setUp()
        # Both change src/slug.py, on lines git merges cleanly: only the exit code can name #2.
        self.branch("feat/a", "src/slug.py", 2, "slug from a")
        self.branch("feat/b", "src/slug.py", 9, "far from a")
        for number, name in enumerate(("feat/a", "feat/b"), start=1):
            pullrequest.opened(self.ctx(), name, "main", f"s{number}", number=number)

    def test_git_unable_to_say_names_nobody(self):
        with merge_tree_exits(129):
            self.assertEqual([], pullrequest.collisions(self.ctx(), "feat/a"))

    def test_a_conflict_names_the_other_pull_request_and_the_file(self):
        with merge_tree_exits(1):
            said = pullrequest.collisions(self.ctx(), "feat/a")
        self.assertEqual(1, len(said), said)
        self.assertIn("#2", said[0])
        self.assertIn("src/slug.py", said[0])

    def test_a_clean_merge_names_nobody(self):
        with merge_tree_exits(0):
            self.assertEqual([], pullrequest.collisions(self.ctx(), "feat/a"))
