"""A freeze in an agent's tree measures product changes from that tree's base (card 0184).

`claude-bp freeze --refactor` run by a planner agent in its own isolated tree refused: product files
"changed since cea6894", the baseline of the chat that started the agent, taken where the chat
began and 159 commits behind the commit the agent's tree was cut from. The agent's tree had
changed no product file. The chat's own product commits, made before the tree was cut, are the
tree's base code, not changes since it.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from helpers import BIN, git, session_record_for, sid
from test_the_tests_are_frozen_before_the_code import OLD_BEHAVIOUR, FrozenCase, _pytest_runs

from claude_bestpractice import freeze, sessions
from claude_bestpractice.gitctx import resolve

EXTRA = "def old():\n    return 1\n\n\ndef extra():\n    return 3\n"


@unittest.skipUnless(_pytest_runs(), "the freeze runs the acceptance tests with python3's pytest")
class AFreezeInAnAgentsTree(FrozenCase):
    """The chat began on the product commit, then committed product code of its own in its
    tree; the agent's tree was cut after that, and the chat's record there kept the baseline
    taken where the chat began, as `sessions.adopt` takes it from the chat's transcript."""

    def setUp(self) -> None:
        super().setUp()
        self.began = git(["rev-parse", "HEAD"], self.repo)
        self.write("app/core.py", EXTRA)
        self.commit("the chat's own product code, before it sent the agent off")
        self.agent = self.add_worktree("planner")
        ctx = resolve(self.agent)
        record = session_record_for(ctx, sid(self.agent, "s1"))
        record.baseline_commit, record.snapshot = self.began, True
        sessions.register(ctx, record)

    def freeze_in_the_agents_tree(self, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "CLAUDE_CODE_SESSION_ID": "s1"}
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "freeze", *args],
                              cwd=str(self.agent), capture_output=True, text=True, timeout=300,
                              env=env)

    def test_a_refactor_freeze_with_no_product_change_of_the_trees_own_is_accepted(self):
        (self.agent / "tests" / "test_old.py").write_text(OLD_BEHAVIOUR, encoding="utf-8")
        done = self.freeze_in_the_agents_tree("--refactor", self.card, "tests/test_old.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertNotIn("changed since", done.stdout + done.stderr)
        held = freeze.live(resolve(self.agent), self.card)
        self.assertTrue(held and held["refactor"])
        self.assertEqual(git(["rev-parse", "HEAD"], self.agent), held["baseline"],
                         "measured from the commit the agent's tree was cut from")

    def test_a_product_change_the_agents_tree_made_is_still_refused(self):
        (self.agent / "tests" / "test_old.py").write_text(OLD_BEHAVIOUR, encoding="utf-8")
        (self.agent / "app" / "core.py").write_text(EXTRA + "\n\ndef more():\n    return 4\n",
                                                    encoding="utf-8")
        done = self.freeze_in_the_agents_tree("--refactor", self.card, "tests/test_old.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("app/core.py", done.stdout + done.stderr)
        self.assertIsNone(freeze.live(resolve(self.agent), self.card))

    def test_a_product_commit_the_agents_tree_made_is_still_refused(self):
        (self.agent / "app" / "core.py").write_text(EXTRA + "\n\ndef more():\n    return 4\n",
                                                    encoding="utf-8")
        git(["commit", "-qam", "the agent's own product code"], self.agent)
        (self.agent / "tests" / "test_old.py").write_text(OLD_BEHAVIOUR, encoding="utf-8")
        done = self.freeze_in_the_agents_tree("--refactor", self.card, "tests/test_old.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("app/core.py", done.stdout + done.stderr)


@unittest.skipUnless(_pytest_runs(), "the freeze runs the acceptance tests with python3's pytest")
class AFreezeInATreeOlderThanItsChat(FrozenCase):
    """A tree made before the chat began keeps the chat's baseline: what was committed there
    before the chat began is not the chat's, and what the chat did there since is its own."""

    def setUp(self) -> None:
        super().setUp()
        self.tree = self.add_worktree("older")
        (self.tree / "app" / "core.py").write_text(EXTRA, encoding="utf-8")
        git(["commit", "-qam", "product code committed before the chat began"], self.tree)
        ctx = resolve(self.tree)
        record = session_record_for(ctx, sid(self.tree, "s1"))
        record.snapshot = True
        sessions.register(ctx, record)
        (self.tree / "tests" / "test_old.py").write_text(OLD_BEHAVIOUR, encoding="utf-8")

    def freeze_in_the_tree(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(BIN / "claude-bp"), "freeze", "--refactor", self.card,
             "tests/test_old.py"], cwd=str(self.tree), capture_output=True, text=True,
            timeout=300, env={**os.environ, "CLAUDE_CODE_SESSION_ID": "s1"})

    def test_product_code_committed_before_the_chat_began_is_its_base(self):
        done = self.freeze_in_the_tree()
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(git(["rev-parse", "HEAD"], self.tree),
                         freeze.live(resolve(self.tree), self.card)["baseline"])

    def test_the_chats_own_product_commit_there_is_refused(self):
        (self.tree / "app" / "core.py").write_text(EXTRA + "\n\ndef more():\n    return 4\n",
                                                   encoding="utf-8")
        git(["commit", "-qam", "the chat's own product code"], self.tree)
        done = self.freeze_in_the_tree()
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("app/core.py", done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
