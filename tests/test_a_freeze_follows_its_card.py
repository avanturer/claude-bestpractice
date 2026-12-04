"""A card's freeze is found by its card, in whichever tree it was made (card 0129).

The planner and the implementer run in worktrees of their own (`isolation: worktree`), so the
planner freezes the card's tests in its tree and the implementer works in another. A freeze is
kept per tree and card (decision 0148), and was read only for the tree asking: in the
implementer's tree `claude-bp freeze` said "nothing is frozen in this tree", and the Stop's card
tests (decision 0159) left the frozen ones out. Read by the cards the asking session holds, it is
found wherever it was made. And the planner's branch never has a pull request of its own: the
session merges it and pushes its own branch, so a freeze ended only by a merge of the branch it
was made on never ended.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from helpers import BIN, git, sid
from test_the_tests_are_frozen_before_the_code import NEW_SYMBOL, FrozenCase

from claude_bestpractice import evidence, freeze, plan, suites
from claude_bestpractice.gitctx import resolve

class AFreezeFollowsItsCard(FrozenCase):
    """A planner's tree froze and committed the card's test; the implementer's tree, cut from the
    session's, has the planner's branch merged into it."""

    def setUp(self) -> None:
        super().setUp()
        plan.amend(self.ctx(), self.card, paths=["app", "tests"])
        self.planner = self.add_worktree("planner")
        (self.planner / "tests" / "test_new.py").write_text(NEW_SYMBOL, encoding="utf-8")
        done = self.cli(self.planner, "freeze", self.card, "tests/test_new.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        git(["add", "-A"], self.planner)
        git(["commit", "-qm", "the card's acceptance test"], self.planner)
        self.implementer = self.add_worktree("implementer")
        git(["merge", "-q", "--ff-only", "planner"], self.implementer)
        self.holder = sid(self.implementer, "s1")
        taken, error = plan.claim(resolve(self.implementer), self.card, self.holder, "implementer")
        self.assertIsNotNone(taken, error)

    def cli(self, where, *args: str, session: str = "") -> subprocess.CompletedProcess:
        env = {key: value for key, value in os.environ.items() if key != "CLAUDE_CODE_SESSION_ID"}
        if session:
            env["CLAUDE_CODE_SESSION_ID"] = session
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), *args], cwd=str(where),
                              capture_output=True, text=True, timeout=300, env=env)

    def test_the_tree_of_the_session_holding_the_card_shows_its_freeze(self):
        shown = self.cli(self.implementer, "freeze", session="s1")
        self.assertEqual(0, shown.returncode, shown.stderr)
        self.assertIn(f"frozen for card {self.card}", shown.stdout)
        self.assertIn("tests/test_new.py", shown.stdout)

    def test_a_session_holding_no_card_is_shown_no_other_trees_freeze(self):
        shown = self.cli(self.implementer, "freeze", session="s2")
        self.assertEqual(0, shown.returncode, shown.stderr)
        self.assertNotIn(f"frozen for card {self.card}", shown.stdout)

    def test_the_stop_over_the_implementers_work_runs_the_frozen_test(self):
        (self.implementer / "app" / "core.py").write_text(
            "def old():\n    return 1\n\n\ndef new():\n    return 2\n", encoding="utf-8")
        ctx = resolve(self.implementer)
        planned = [suites.Suite("", ("python3", "-m", "pytest"), False)]
        self.assertEqual(["tests/test_new.py"],
                         evidence.the_cards_tests(ctx, ["app/core.py"], planned, self.holder))
        self.assertEqual([], evidence.the_cards_tests(ctx, ["app/core.py"], planned, ""),
                         "a Stop holding no card reads only its own tree's freezes")

    def test_a_merge_of_the_branch_that_took_the_planners_ends_its_freeze(self):
        ctx = self.ctx()
        git(["branch", "unrelated", "HEAD"], self.repo)
        self.assertEqual([], freeze.merged(ctx, "unrelated"),
                         "a branch that never took the planner's leaves its freeze")
        self.assertEqual(1, len(freeze.of_branch(ctx, "planner")))
        (self.implementer / "app" / "core.py").write_text(
            "def old():\n    return 1\n\n\ndef new():\n    return 2\n", encoding="utf-8")
        git(["commit", "-qam", "the code"], self.implementer)
        self.assertEqual(1, len(freeze.merged(ctx, "implementer")))
        self.assertEqual([], freeze.of_branch(ctx, "planner"))


if __name__ == "__main__":
    unittest.main()
