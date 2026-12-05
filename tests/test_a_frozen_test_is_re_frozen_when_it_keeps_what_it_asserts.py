"""A frozen test changed only as a linter changes it is frozen again after the code (card 0171).

Issue #499: the planner ran ruff over a frozen test once the implementer's code made it pass, and
one import line moved. `claude-bp freeze 0037 …` refused, "these pass or skip before any code is
written … `--refactor`", and `--refactor` refused, "changed since 8472f06a5b7e. Freeze before
changing product code". The fixed file stayed off the freeze, and the merge then asked an
`independent-reviewer` about a change that asserts nothing new.

A change keeps what a test asserts where both versions parse to the same Python syntax tree with
layout, comments and quote style set aside, and each run of consecutive import statements read as
the set of names it imports. Any other change after the code is still refused, and is read at the
merge against the frozen blob (decision 0165).
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from helpers import BIN, git
from test_the_tests_are_frozen_before_the_code import FrozenCase

from claude_bestpractice import freeze
from claude_bestpractice.gitctx import resolve

TEST = "tests/test_new.py"
OTHER = "tests/test_newer.py"

# The card's acceptance test as the planner froze it: it fails on `new`, which app.core lacks.
FROZEN = ("from app.core import old\n"
          "import os\n"
          "\n"
          "from app.core import new\n"
          "\n"
          "\n"
          "def test_new():\n"
          "    assert new() == old() + 1, 'new is one past old'\n"
          "    assert os.sep\n")
# The same test reformatted: a comment, double quotes, a wrapped assertion, blank lines.
LAYOUT = ("# The card's acceptance test.\n"
          "from app.core import old\n"
          "import os\n"
          "\n"
          "from app.core import new\n"
          "\n"
          "\n"
          "\n"
          "def test_new():\n"
          "    assert (\n"
          "        new() == old() + 1\n"
          "    ), \"new is one past old\"  # what the card adds\n"
          "    assert os.sep\n")
# The same test after ruff's import fix (I001): grouped, sorted, the two `from` lines merged.
SORTED = ("import os\n"
          "\n"
          "from app.core import new, old\n"
          "\n"
          "\n"
          "def test_new():\n"
          "    assert new() == old() + 1, 'new is one past old'\n"
          "    assert os.sep\n")
# Changes that alter what the test checks, each passing once the code is in.
WEAKENED = FROZEN.replace("assert new() == old() + 1", "assert new() > old()")
MOCKING = "from unittest import mock\n" + FROZEN
# A second acceptance test of the same card.
NEWER = ("from app.core import new\n"
         "\n"
         "\n"
         "def test_newer():\n"
         "    assert new() != 0\n")
# The implementer's code, which makes both pass.
CODE = "def old():\n    return 1\n\n\ndef new():\n    return 2\n"
# A refactor's test: green on the baseline code, and the same test reformatted.
KEPT = "from app.core import old\n\n\ndef test_old():\n    assert old() == 1, 'old stays'\n"
KEPT_LAYOUT = ("from app.core import old  # the behaviour that stays\n\n\n"
               "def test_old():\n    assert old() == 1, \"old stays\"\n")


class ReFreezeCase(FrozenCase):
    """The card's acceptance tests frozen while they fail, then the code that makes them pass."""

    def cli(self, where, *args: str) -> subprocess.CompletedProcess:
        """`claude-bp freeze` run in the tree `where`, by no session."""
        env = {key: value for key, value in os.environ.items() if key != "CLAUDE_CODE_SESSION_ID"}
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "freeze", *args],
                              cwd=str(where), capture_output=True, text=True, timeout=300, env=env)

    def blob(self, rel: str, where=None) -> str:
        return git(["hash-object", rel], where or self.repo)

    def frozen_then_coded(self, *tests: str) -> dict:
        """Freeze `tests` (written before) for the card, then write the code; the record."""
        done = self.cli(self.repo, self.card, *tests)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.write("app/core.py", CODE)
        return self.record()


class TestAChangeThatKeepsWhatATestAssertsIsFrozenAgain(ReFreezeCase):
    def test_a_layout_change_after_the_code_is_frozen_again(self):
        """Criterion 1."""
        self.write(TEST, FROZEN)
        self.frozen_then_coded(TEST)
        self.write(TEST, LAYOUT)
        done = self.cli(self.repo, self.card, TEST)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn(TEST, done.stdout)
        record = self.record()
        self.assertEqual({TEST: self.blob(TEST)}, record["paths"])
        self.assertEqual("blob", git(["cat-file", "-t", self.blob(TEST)], self.repo))
        self.assertFalse(record["refactor"])
        self.assertIn("fail", record["outcome"]["verdict"])

    def test_imports_a_linter_sorts_and_merges_are_frozen_again(self):
        """Criterion 2, as in #499: three files named, one changed by the import fix."""
        self.write(TEST, FROZEN)
        self.write(OTHER, NEWER)
        held = self.frozen_then_coded(TEST, OTHER)
        self.write(TEST, SORTED)
        done = self.cli(self.repo, self.card, TEST, OTHER)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual({TEST: self.blob(TEST), OTHER: held["paths"][OTHER]},
                         self.record()["paths"])

    def test_the_files_not_named_stay_frozen_at_their_blobs(self):
        """Criterion 4."""
        self.write(TEST, FROZEN)
        self.write(OTHER, NEWER)
        held = self.frozen_then_coded(TEST, OTHER)
        self.write(TEST, LAYOUT)
        done = self.cli(self.repo, self.card, TEST)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        record = self.record()
        self.assertEqual(sorted([TEST, OTHER]), sorted(record["acceptance"]))
        self.assertEqual({TEST: self.blob(TEST), OTHER: held["paths"][OTHER]}, record["paths"])

    def test_a_refactors_test_is_frozen_again_after_the_product_code_changed(self):
        """Criterion 5."""
        self.write("tests/test_old.py", KEPT)
        done = self.cli(self.repo, "--refactor", self.card, "tests/test_old.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.write("app/core.py", CODE)
        self.write("tests/test_old.py", KEPT_LAYOUT)
        done = self.cli(self.repo, "--refactor", self.card, "tests/test_old.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        record = self.record()
        self.assertTrue(record["refactor"])
        self.assertEqual({"tests/test_old.py": self.blob("tests/test_old.py")}, record["paths"])

    def test_a_tree_other_than_the_one_that_froze_freezes_it_again(self):
        """Criterion 6: a planner started afresh gets a tree of its own, cut after the code."""
        planner = self.add_worktree("planner")
        (planner / TEST).write_text(FROZEN, encoding="utf-8")
        done = self.cli(planner, self.card, TEST)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        git(["add", "-A"], planner)
        git(["commit", "-qm", "the card's acceptance test"], planner)
        again = self.add_worktree("again")
        git(["merge", "-q", "--ff-only", "planner"], again)
        (again / "app" / "core.py").write_text(CODE, encoding="utf-8")
        git(["commit", "-qam", "the code"], again)
        (again / TEST).write_text(SORTED, encoding="utf-8")
        done = self.cli(again, self.card, TEST)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        record = freeze.live(resolve(again), self.card)
        self.assertIsNotNone(record, "the tree that froze again holds the card's freeze")
        self.assertEqual({TEST: self.blob(TEST, again)}, record["paths"])

    def test_an_amend_before_the_code_then_a_layout_fix_after_it(self):
        """Criterion 8: the amend before the code is frozen as it was, and the layout fix after
        the code is read against the amended version, not the first."""
        self.write(TEST, FROZEN)
        done = self.cli(self.repo, self.card, TEST)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        amended = FROZEN + "    assert new() != old()\n"
        self.write(TEST, amended)
        done = self.cli(self.repo, self.card, TEST)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual({TEST: self.blob(TEST)}, self.record()["paths"])
        self.write("app/core.py", CODE)
        self.write(TEST, amended.replace("'new is one past old'", '"new is one past old"'))
        done = self.cli(self.repo, self.card, TEST)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual({TEST: self.blob(TEST)}, self.record()["paths"])


class TestAChangeToWhatATestAssertsIsStillRefused(ReFreezeCase):
    """Criterion 3: refused, plain or `--refactor`, nothing written, and the refusal says where
    the change goes rather than advising what the next freeze refuses."""

    def refused(self, changed: str) -> None:
        self.write(TEST, FROZEN)
        first = self.frozen_then_coded(TEST)["paths"]
        self.write(TEST, changed)
        for flag, dead_end in (((), "--refactor"),
                               (("--refactor",), "Freeze before changing product code")):
            done = self.cli(self.repo, *flag, self.card, TEST)
            said = done.stdout + done.stderr
            self.assertEqual(1, done.returncode, f"{flag}: {said}")
            self.assertEqual(first, self.record()["paths"], f"{flag}: nothing is written")
            self.assertIn(TEST, said, flag)
            self.assertIn("independent-reviewer", said, flag)
            self.assertNotIn(dead_end, said, flag)

    def test_an_assertion_weakened_after_the_code_is_refused(self):
        self.refused(WEAKENED)

    def test_an_import_added_after_the_code_is_refused(self):
        self.refused(MOCKING)


class TestTheMergeReadsTheTestFrozenAgain(ReFreezeCase):
    def test_a_test_frozen_again_and_committed_asks_no_review_of_its_own(self):
        """Criterion 7: the merge reads a frozen test against the blob the freeze now holds."""
        git(["switch", "-q", "-c", "feat/x"], self.repo)
        self.write(TEST, FROZEN)
        done = self.cli(self.repo, self.card, TEST)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.commit("the card's acceptance test")
        self.write("app/core.py", CODE)
        self.commit("the code")
        self.write(TEST, SORTED)
        self.cli(self.repo, self.card, TEST)
        head = self.commit("ruff's import order in the frozen test")
        left = git(["merge-base", "main", head], self.repo)
        changed = git(["diff", "--name-only", left, head], self.repo).splitlines()
        self.assertIn(TEST, changed)
        changes = freeze.changed_tests(self.ctx(), "feat/x", left, head, changed)
        self.assertNotIn(TEST, changes)


if __name__ == "__main__":
    unittest.main()
