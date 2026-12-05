"""Card 0201 (#524): the sweep, `claude-bp status` and the sweep's footer offer
`claude-bp sweep --salvage <dir>` only for a tree the salvage takes.

fuddy, 05.12.2026, 2.30.2: a linked tree on a DETACHED HEAD, left alone with ignored files no other
tree has, was kept with "holds ignored files no other tree has", and the footer said --salvage
removes those trees. Run with --salvage, nothing of it moved and the reason was the same, with no
word that the detached HEAD is what keeps it: the salvage takes only a tree on a branch, as a
detached HEAD's commits are on no branch and go with the directory, files moved or not.
"""

from __future__ import annotations

from helpers import git
from test_sweep_salvages_unique_ignored_files import BOARD, SalvageCase

from claude_bestpractice import worktree


class DetachedCase(SalvageCase):
    def a_detached_tree(self, name: str = "was-a-branch"):
        """A tree on a detached HEAD, nobody in it, holding a data/board.json no other tree has."""
        tree = self.add_worktree(name)
        git(["checkout", "-q", "--detach"], tree)
        (tree / "data").mkdir()
        (tree / "data" / "board.json").write_bytes(BOARD)
        self.left_alone(tree)
        return tree


class TestTheSweepOffersNoSalvageItWouldNotDo(DetachedCase):
    def test_the_sweep_names_the_detached_head_and_offers_no_salvage(self):
        tree = self.a_detached_tree()

        out = self.cli()

        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn(f"kept {tree}: is on a detached HEAD", out.stdout)
        self.assertIn(f"git -C {tree} switch -c <name>", out.stdout)
        self.assertIn("data/", out.stdout, "the files it holds are still named")
        self.assertNotIn("--salvage", out.stdout)

    def test_with_the_salvage_it_says_the_detached_head_keeps_it(self):
        tree = self.a_detached_tree()

        removed, _kept, left = worktree.sweep_named(self.ctx(), salvage=self.backup)

        self.assertEqual([], removed)
        self.assertTrue((tree / "data" / "board.json").is_file())
        self.assertFalse((self.backup / tree.name).exists())
        self.assertIn("detached HEAD", dict(left)[str(tree)])
        self.assertNotIn("--salvage", dict(left)[str(tree)])

    def test_a_merged_tree_beside_it_is_still_offered_the_salvage(self):
        merged = self.a_merged_tree()
        detached = self.a_detached_tree()

        out = self.cli()

        self.assertIn(f"kept {merged}: holds ignored files", out.stdout)
        self.assertIn(f"kept {detached}: is on a detached HEAD", out.stdout)
        self.assertIn("claude-bp sweep --salvage <dir>", out.stdout)


class TestTheStatusLineOffersNoSalvageItWouldNotDo(DetachedCase):
    def test_a_detached_tree_with_ignored_files_is_named_as_on_no_branch(self):
        tree = self.a_detached_tree()

        said = worktree.removable_line(self.ctx())

        self.assertIn("1 on a DETACHED HEAD", said)
        self.assertIn(tree.name, said)
        self.assertNotIn("--salvage", said)

    def test_the_offer_counts_only_the_merged_trees(self):
        merged = self.a_merged_tree()
        detached = self.a_detached_tree()

        said = worktree.removable_line(self.ctx())

        self.assertIn(f"1 holding gitignored files no other tree has ({merged.name})", said)
        self.assertIn(f"1 on a DETACHED HEAD ({detached.name})", said)
        self.assertIn("claude-bp sweep --salvage <dir>", said)
