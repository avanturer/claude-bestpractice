"""Card 0187 (#511): `claude-bp sweep --salvage <dir>` moves a merged tree's unique ignored files
out to `<dir>/<tree>/` and removes the tree, in one step the founder confirms by running it.

dovodchik, 05.12.2026: 25 merged, clean agent trees, each kept by the sweep at every run for a
`data/board.json` a test run wrote. The only way out was by hand: copy each `data/` out, then
`git worktree remove --force` x25. Decision 0039 keeps such a tree, and still does without the
flag: the move happens only where the founder named the place.
"""

from __future__ import annotations

import subprocess
import sys

from helpers import BIN, git
from test_closing_the_work import TreeCase

from claude_bestpractice import worktree

BOARD = b'{"cards": [1, 2, 3]}'


class SalvageCase(TreeCase):
    def setUp(self) -> None:
        super().setUp()
        self.backup = self.tmp / "salvage"
        with (self.repo / ".git" / "info" / "exclude").open("a", encoding="utf-8") as handle:
            handle.write("data/\n__pycache__/\n")

    def a_merged_tree(self, name: str = "agent-board"):
        """A tree whose branch is in the trunk, clean, holding only a test run's data/board.json."""
        tree = self.add_worktree(name)
        (tree / "src" / f"{name}.py").write_text("z = 3\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", "the work"], tree)
        git(["merge", "--no-ff", "-q", "-m", f"merge {name}", name], self.repo)
        self.trunk()
        (tree / "data").mkdir()
        (tree / "data" / "board.json").write_bytes(BOARD)
        (tree / "src" / "__pycache__").mkdir()
        (tree / "src" / "__pycache__" / "x.cpython-312.pyc").write_bytes(b"\x00")
        self.left_alone(tree)
        return tree

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "sweep", *args],
                              cwd=self.repo, capture_output=True, text=True, timeout=300)


class TestTheSalvageMovesAndRemoves(SalvageCase):
    def test_the_unique_ignored_files_go_to_the_backup_and_the_tree_goes(self):
        tree = self.a_merged_tree()
        salvaged: list = []

        removed, _kept, left = worktree.sweep_named(self.ctx(), salvage=self.backup,
                                                    salvaged=salvaged)

        self.assertEqual(([str(tree)], []), (removed, left))
        self.assertFalse(tree.exists())
        self.assertEqual(BOARD, (self.backup / tree.name / "data" / "board.json").read_bytes())
        self.assertEqual([(str(tree), self.backup / tree.name, ["data/"])], salvaged)
        self.assertFalse((self.backup / tree.name / "src").exists(),
                         "only what the tree alone held is moved; a cache that regrows is not")
        self.assertNotIn("agent-board", git(["branch", "--format=%(refname:short)"], self.repo))

    def test_without_the_flag_the_tree_stays_and_the_sweep_offers_the_step(self):
        tree = self.a_merged_tree()

        out = self.cli()

        self.assertEqual(0, out.returncode, out.stderr)
        self.assertTrue((tree / "data" / "board.json").is_file())
        self.assertIn(f"kept {tree}: holds ignored files", out.stdout)
        self.assertIn("claude-bp sweep --salvage <dir>", out.stdout)
        self.assertFalse(self.backup.exists())

    def test_the_command_says_what_it_moved_and_removed(self):
        tree = self.a_merged_tree()

        out = self.cli("--salvage", str(self.backup))

        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn(f"moved data/ from {tree} to {self.backup / tree.name}", out.stdout)
        self.assertIn(f"removed {tree}", out.stdout)
        self.assertFalse(tree.exists())
        self.assertEqual(BOARD, (self.backup / tree.name / "data" / "board.json").read_bytes())

    def test_every_kept_tree_goes_in_one_step(self):
        trees = [self.a_merged_tree(f"agent-{n}") for n in range(3)]

        removed, _kept, left = worktree.sweep_named(self.ctx(), salvage=self.backup)

        self.assertEqual((sorted(map(str, trees)), []), (sorted(removed), left))
        for tree in trees:
            self.assertTrue((self.backup / tree.name / "data" / "board.json").is_file())


class TestWhatTheSalvageNeverDoes(SalvageCase):
    def test_a_file_already_at_the_backup_is_never_written_over(self):
        tree = self.a_merged_tree()
        there = self.backup / tree.name / "data"
        there.mkdir(parents=True)
        (there / "board.json").write_bytes(b"saved earlier")

        removed, _kept, left = worktree.sweep_named(self.ctx(), salvage=self.backup)

        self.assertEqual([], removed)
        self.assertTrue((tree / "data" / "board.json").is_file())
        self.assertEqual(b"saved earlier", (there / "board.json").read_bytes())
        self.assertIn(str(there), dict(left)[str(tree)])

    def test_a_tree_on_a_detached_head_is_not_salvaged(self):
        """Its commits are on no branch: removing the directory loses them, files moved or not."""
        tree = self.add_worktree("was-a-branch")
        git(["checkout", "-q", "--detach"], tree)
        (tree / "data").mkdir()
        (tree / "data" / "board.json").write_bytes(BOARD)
        self.left_alone(tree)

        removed, _kept, _left = worktree.sweep_named(self.ctx(), salvage=self.backup)

        self.assertEqual([], removed)
        self.assertTrue((tree / "data" / "board.json").is_file())
        self.assertFalse((self.backup / tree.name).exists())

    def test_an_edit_git_was_told_not_to_show_keeps_the_tree_and_nothing_moves(self):
        """A tracked file is not the salvage's to move: the tree stays, and so does its data."""
        tree = self.a_merged_tree()
        tracked = f"src/{tree.name}.py"
        git(["update-index", "--skip-worktree", "--", tracked], tree)
        (tree / tracked).write_text("a local setting nothing else has\n", encoding="utf-8")
        self.left_alone(tree)

        removed, _kept, left = worktree.sweep_named(self.ctx(), salvage=self.backup)

        self.assertEqual([], removed)
        self.assertTrue((tree / "data" / "board.json").is_file())
        self.assertFalse((self.backup / tree.name).exists())
        self.assertIn("marked for git not to show", dict(left)[str(tree)])

    def test_a_backup_inside_a_working_tree_is_refused(self):
        tree = self.a_merged_tree()

        out = self.cli("--salvage", str(self.repo / "salvage"))

        self.assertNotEqual(0, out.returncode)
        self.assertIn("outside every working tree", out.stderr)
        self.assertTrue((tree / "data" / "board.json").is_file())
        self.assertFalse((self.repo / "salvage").exists())


class TestTheGateLetsItRun(SalvageCase):
    def test_the_pre_tool_gate_does_not_refuse_the_salvage(self):
        """The gate refuses a typed `worktree remove` over unique ignored files; the plugin's
        own command that moves them out first is not that removal."""
        self.a_merged_tree()
        self.claim_a_task("s1")

        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"claude-bp sweep --salvage {self.backup}"},
        })

        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
