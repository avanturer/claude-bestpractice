"""A card's freeze is found by its card, in whichever tree it was made (card 0129).

The planner and the implementer run in worktrees of their own (`isolation: worktree`), so the
planner freezes the card's tests in its tree and the implementer works in another. A freeze is
kept per tree and card (decision 0165), and was read only for the tree asking: in the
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

from helpers import BIN, git, session_record_for, sid
from test_the_tests_are_frozen_before_the_code import NEW_SYMBOL, FrozenCase

from claude_bestpractice import evidence, freeze, plan, sessions, store, suites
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

    def shown(self, where=None, session: str = "s1") -> str:
        done = self.cli(where or self.implementer, "freeze", session=session)
        self.assertEqual(0, done.returncode, done.stderr)
        return done.stdout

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

    def test_the_newest_freeze_of_the_card_is_shown(self):
        planners = freeze.of_branch(self.ctx(), "planner")[0]
        main = self.ctx()
        for offset, expected in ((10, "tests/test_newest.py"), (-10, "tests/test_new.py")):
            with self.subTest(offset=offset):
                store.write_json(freeze.record_path(main, self.card), {
                    **planners, "worktree": main.worktree_root.as_posix(),
                    "tree": freeze._tree_id(main), "branch": main.branch,
                    "acceptance": ["tests/test_newest.py"], "at": planners["at"] + offset})
                said = self.shown()
                self.assertIn(f"acceptance: {expected}\n", said)
                self.assertEqual(1, said.count(f"frozen for card {self.card}"), said)

    def test_a_done_cards_freeze_is_shown_in_no_tree(self):
        landed, error = plan.complete(self.ctx(), self.card)
        self.assertIsNotNone(landed, error)
        self.assertNotIn(f"frozen for card {self.card}", self.shown(self.planner))
        self.assertNotIn(f"frozen for card {self.card}", self.shown())

    def test_a_card_the_session_claimed_in_the_main_checkout_is_found_from_the_agents_tree(self):
        """Claude Code's subagent runs in the session's process: its tree's record and the
        main checkout's are one session (`sessions.identities`)."""
        main = sid(self.repo, "s1")
        for tree, who in ((self.repo, main), (self.implementer, self.holder)):
            sessions.register(resolve(tree), session_record_for(resolve(tree), who, os.getpid()))
        taken, error = plan.claim(self.ctx(), self.card, main, self.ctx().branch)
        self.assertIsNotNone(taken, error)
        self.assertEqual(main, plan.find(self.ctx(), self.card).owner)
        self.assertIn(f"frozen for card {self.card}", self.shown())

    def test_a_branch_holding_the_same_test_but_not_the_planners_branch_ends_nothing(self):
        copy = self.add_worktree("copy")
        (copy / "tests" / "test_new.py").write_text(NEW_SYMBOL, encoding="utf-8")
        git(["add", "-A"], copy)
        git(["commit", "-qm", "the same test, written again"], copy)
        self.assertEqual([], freeze.merged(self.ctx(), "copy"))
        self.assertEqual(1, len(freeze.of_branch(self.ctx(), "planner")))

    def test_a_freeze_made_on_the_trunk_is_not_ended_by_a_branch_cut_from_it(self):
        self.configure(protect_trunk=False)
        trunk = self.ctx().branch
        other = plan.add(self.ctx(), "another symbol", done_when="it is there").id
        self.write("tests/test_newer.py", NEW_SYMBOL.replace("test_new", "test_newer"))
        done = self.cli(self.repo, "freeze", other, "tests/test_newer.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.commit("the trunk's acceptance test")
        self.add_worktree("later")
        self.assertEqual([], freeze.merged(self.ctx(), "later"))
        self.assertEqual(1, len(freeze.of_branch(self.ctx(), trunk)))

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
