"""Card 0204 (#527): the advice given for a linked tree on a DETACHED HEAD names a command that works.

fuddy, 05.12.2026, 2.30.3: the sweep kept a detached tree holding ignored files and said
`git -C <tree> branch <name>` gives it a branch, after which the sweep takes it. It does not:
`git branch` makes a ref and leaves HEAD detached, so the next sweep kept the tree and said the
same. `git switch -c <name>` puts the tree on the branch. And a typed `git worktree remove` of
that tree was refused with the salvage offered, which takes no detached tree.
"""

from __future__ import annotations

from helpers import git
from test_sweep_offers_salvage_only_where_it_takes import DetachedCase

from claude_bestpractice import worktree


class TestTheSweepAdviceWorks(DetachedCase):
    def test_the_sweep_names_switch_and_not_branch(self):
        tree = self.a_detached_tree()

        out = self.cli()

        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn(f"git -C {tree} switch -c <name>", out.stdout)
        self.assertNotIn("branch <name>", out.stdout)

    def test_the_status_line_names_switch_and_not_branch(self):
        self.a_detached_tree()

        said = worktree.removable_line(self.ctx())

        self.assertIn("switch -c <name>", said)
        self.assertNotIn("branch <name>", said)

    def test_following_the_advice_the_salvage_takes_the_tree(self):
        tree = self.a_detached_tree()
        git(["switch", "-q", "-c", "rescued"], tree)
        self.left_alone(tree)

        removed, _kept, left = worktree.sweep_named(self.ctx(), salvage=self.backup)

        self.assertEqual(([str(tree)], []), (removed, left))
        self.assertEqual(b'{"cards": [1, 2, 3]}',
                         (self.backup / tree.name / "data" / "board.json").read_bytes())


class TestTheTypedRemovalNamesTheSwitchFirst(DetachedCase):
    def refusal(self, tree) -> str:
        self.claim_a_task("s1")
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"git worktree remove {tree}"},
        })
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout)
        return self.hook_reason(proc)

    def test_a_detached_tree_is_told_to_switch_before_the_salvage(self):
        tree = self.a_detached_tree()

        said = self.refusal(tree)

        self.assertIn(f"git -C {tree} switch -c <name>", said)
        self.assertLess(said.index("switch -c"), said.index("--salvage"), said)

    def test_a_tree_on_a_branch_is_offered_the_salvage_alone(self):
        tree = self.a_merged_tree()

        said = self.refusal(tree)

        self.assertIn("claude-bp sweep --salvage <dir>", said)
        self.assertNotIn("switch -c", said)
