"""Card 0193: `claude-bp sweep` names every branch it deletes, and a tree a chat only visited
is not held by that visit.

fuddy, 2.30.1, 05.12.2026. #515: the sweep removed one tree and, with it, the local branch
`tmp/mm-queue` that no tree stood on; its output named only trees. #516: a chat cut a tree
from the trunk, `cd`-ed into it for one call and back out; the record its hook wrote there named
the chat's CLI and read live for as long as that CLI ran, so the sweep neither removed the tree
nor said why, while an identical tree nobody visited went.
"""

from __future__ import annotations

import subprocess
import sys
import time

import test_a_landed_agents_tree_is_swept as landed
from helpers import BIN, gate_module, git
from test_closing_the_work import TreeCase

from claude_bestpractice import plan, sessions, worktree


class SweepCase(TreeCase):
    def a_merged_tree(self, name: str):
        tree = self.add_worktree(name)
        self.work_in(tree, f"src/{name}.py")
        self.merge(name)
        self.left_alone(tree)
        return tree

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "sweep", *args],
                              cwd=self.repo, capture_output=True, text=True, timeout=300)

    def sha(self, branch: str) -> str:
        return git(["rev-parse", f"refs/heads/{branch}"], self.repo)


class TestEveryBranchTheSweepDeletesIsSaid(SweepCase):
    def setUp(self) -> None:
        super().setUp()
        git(["branch", "tmp/mm-queue"], self.repo)
        self.write("src/later.py", "z = 3\n")
        self.commit("the trunk moves on")
        self.trunk()
        self.tree = self.a_merged_tree("agent-x")

    def test_the_api_returns_each_deleted_branch_with_its_sha(self):
        shas = {name: self.sha(name) for name in ("tmp/mm-queue", "agent-x")}
        deleted: list = []

        removed, _kept, _left = worktree.sweep_named(self.ctx(), deleted=deleted)

        self.assertEqual([str(self.tree)], removed)
        self.assertEqual(sorted(shas.items()), sorted(deleted))

    def test_the_command_prints_each_deleted_branch_with_its_sha(self):
        shas = {name: self.sha(name) for name in ("tmp/mm-queue", "agent-x")}

        out = self.cli()

        self.assertEqual(0, out.returncode, out.stderr)
        self.assertEqual("", git(["branch", "--list", "tmp/mm-queue"], self.repo))
        for name, sha in shas.items():
            line = next((line for line in out.stdout.splitlines() if name in line
                         and "branch" in line), "")
            self.assertIn(sha[:12], line, out.stdout)


class TestATreeAChatOnlyVisited(SweepCase):
    """Chat C, live in the main checkout, once stood in a tree cut from the trunk by hand."""

    def setUp(self) -> None:
        super().setUp()
        self.tree = self.add_worktree("visited")
        self.left_alone(self.tree)
        now = time.time()
        self.chat = self.live(self.repo, "C", now)
        self.visit = self.live(self.tree, "C", now - 3 * 3600)

    # A record of chat `harness` in `tree`, naming this running process as its CLI.
    live = landed.LandedAgentTree.live

    def settle(self, at: float) -> None:
        sessions.amend(self.ctx(), self.chat.session_id,
                       tool_signatures={sessions.SETTLED_AT: at})

    def test_a_visit_the_chat_has_ended_a_turn_since_holds_nothing(self):
        self.settle(time.time() - 3600)

        removed, _kept, left = worktree.sweep_named(self.ctx())

        self.assertEqual([str(self.tree)], removed, left)
        self.assertFalse(self.tree.exists())

    def test_a_chat_with_no_turn_ended_since_keeps_it_and_is_named(self):
        """It may still stand there: the tree stays, and the sweep says whose it is."""
        self.settle(time.time() - 4 * 3600)

        removed, _kept, left = worktree.sweep_named(self.ctx())

        self.assertEqual([], removed)
        self.assertTrue(self.tree.is_dir())
        self.assertIn(sessions.label(self.visit), dict(left).get(str(self.tree), ""), left)

    def test_a_chat_that_wrote_there_keeps_it_and_is_named(self):
        """Its work was there: not a visit, and the tree is still the chat's to put away."""
        sessions.amend(self.ctx(), self.visit.session_id, last_touched=["src/app.py"])
        self.settle(time.time() - 3600)

        removed, _kept, left = worktree.sweep_named(self.ctx())

        self.assertEqual([], removed)
        self.assertTrue(self.tree.is_dir())
        self.assertIn(sessions.label(self.visit), dict(left).get(str(self.tree), ""), left)

    def test_a_tree_on_the_branch_of_a_card_the_chat_holds_stays_its_own(self):
        task = plan.add(self.ctx(), "the work", paths=["src/app.py"], done_when="stated")
        plan.claim(self.ctx(), task.id, self.chat.session_id, "visited")
        self.settle(time.time() - 3600)

        removed, _kept, left = worktree.sweep_named(self.ctx())

        self.assertEqual([], removed)
        self.assertTrue(self.tree.is_dir())
        self.assertIn(str(self.tree), dict(left), left)

    def test_the_command_names_the_chat_that_holds_it(self):
        self.settle(time.time() - 4 * 3600)

        out = self.cli()

        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn(f"kept {self.tree}:", out.stdout)
        self.assertIn(self.visit.session_id[:8], out.stdout)


class TestTheRefusedRemovalNamesTheSalvage(SweepCase):
    def test_the_refusal_over_unique_ignored_files_offers_the_salvage(self):
        said = gate_module("pre-tool")._lost_with_it(self.repo / "t", ["data/"])
        self.assertIn("claude-bp sweep --salvage <dir>", said)
