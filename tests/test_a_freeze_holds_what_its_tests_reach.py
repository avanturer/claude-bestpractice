"""Issue #455. `claude-bp freeze A tests/test_a1.py tests/test_a2.py tests/a_stand.py` also froze
`tests/b_stand.py`, which a second planner was writing for card B, untracked, and
`tests/old_helper.py` of a closed card: every helper in a test directory changed since the
baseline was held, whether card A's tests used it or not, and writes to them were refused as
"frozen for card A". A freeze holds what its tests reach (`freeze.reached`): the tests, the
helpers and fixtures they import or name, transitively, and the runner files and sections. A
file no frozen test reaches is not frozen, in any test directory, tracked or not.
"""

from __future__ import annotations

import ast
import json
import subprocess
from pathlib import Path

from helpers import git

from claude_bestpractice import freeze, migrate, plan, testcount

from test_the_tests_are_frozen_before_the_code import NEW_SYMBOL, FrozenCase

A_STAND = "ROWS = 2\n"
TEST_A1 = ("from a_stand import ROWS\nfrom app.core import new\n\n\n"
           "def test_a1():\n    assert new() == ROWS\n")
TEST_A2 = ("from tests.a_stand import ROWS\nfrom app.core import new\n\n\n"
           "def test_a2():\n    assert new() + 0 == ROWS\n")


class TwoPlannersCase(FrozenCase):
    """The issue's tree: card A's tests and its own helper, card B's helper being written beside
    them, untracked, and a closed card's helper committed on this branch since its baseline."""

    def setUp(self) -> None:
        super().setUp()
        git(["checkout", "-qb", "work"], self.repo)
        self.write("tests/old_helper.py", "OLD = 1\n")
        self.commit("a closed card's helper")
        self.other = plan.add(self.ctx(), "card B", done_when="b").id
        self.write("tests/a_stand.py", A_STAND)
        self.write("tests/test_a1.py", TEST_A1)
        self.write("tests/test_a2.py", TEST_A2)
        self.write("tests/b_stand.py", "B = 1\n")

    def writable(self, rel: str) -> bool:
        proc = self.pre_tool("Write", {"file_path": str(self.repo / rel), "content": "X = 3\n"})
        return not self.refused_as_frozen(proc)


class TestAnExplicitListFreezesWhatItsTestsReach(TwoPlannersCase):
    def test_the_issues_scenario_freezes_no_helper_of_another_card(self):
        done = self.frozen("tests/test_a1.py", "tests/test_a2.py", "tests/a_stand.py")
        paths = set(self.record()["paths"])
        self.assertEqual({"tests/test_a1.py", "tests/test_a2.py", "tests/a_stand.py",
                          "tests/conftest.py"}, paths, done.stdout)
        self.implementation_begins()
        for rel in ("tests/b_stand.py", "tests/old_helper.py"):
            self.assertTrue(self.writable(rel), rel)
        self.assertFalse(self.writable("tests/a_stand.py"))

    def test_the_command_prints_every_file_it_froze(self):
        done = self.frozen("tests/test_a1.py", "tests/test_a2.py")
        record = self.record()
        for rel in [*record["paths"], *record["sections"]]:
            self.assertIn(rel, done.stdout)
        for rel in ("tests/b_stand.py", "tests/old_helper.py"):
            self.assertNotIn(rel, done.stdout)

    def test_a_helper_a_named_test_imports_is_frozen_though_not_named(self):
        self.frozen("tests/test_a1.py", "tests/test_a2.py")
        self.assertIn("tests/a_stand.py", self.record()["paths"])
        self.implementation_begins()
        self.assertFalse(self.writable("tests/a_stand.py"))

    def test_what_a_helper_imports_is_reached_too(self):
        self.write("tests/a_stand.py", "from tests.lib.a_deep import ROWS\n")
        self.write("tests/lib/a_deep.py", "from .a_deeper import TWO as ROWS\n")
        self.write("tests/lib/a_deeper.py", "TWO = 2\n")
        self.frozen("tests/test_a1.py")
        paths = self.record()["paths"]
        for rel in ("tests/a_stand.py", "tests/lib/a_deep.py", "tests/lib/a_deeper.py"):
            self.assertIn(rel, paths)
        self.assertNotIn("tests/b_stand.py", paths)

    def test_a_helper_unchanged_since_the_baseline_that_a_test_imports_is_frozen(self):
        """Its edit bends the test as well as a new one's: what is reached is held, changed or not."""
        self.commit("card A's tests and helper")
        git(["checkout", "-q", "main"], self.repo)
        git(["merge", "-q", "--ff-only", "work"], self.repo)
        self.assertNotIn("tests/a_stand.py", freeze.changed_files(self.ctx(), self.ctx().head))
        self.frozen("tests/test_a1.py")
        self.assertIn("tests/a_stand.py", self.record()["paths"])

    def test_a_fixture_a_test_names_is_frozen_and_one_it_does_not_is_not(self):
        self.write("tests/fixtures/a_rows.json", '{"rows": 2}\n')
        self.write("tests/fixtures/b_rows.json", '{"rows": 9}\n')
        self.write("tests/test_a1.py", TEST_A1 + "\nDATA = __import__('pathlib').Path(__file__)"
                   ".parent / 'fixtures' / 'a_rows.json'\n")
        self.frozen("tests/test_a1.py")
        paths = self.record()["paths"]
        self.assertIn("tests/fixtures/a_rows.json", paths)
        self.assertNotIn("tests/fixtures/b_rows.json", paths)
        self.assertNotIn("tests/fixtures/data.json", paths)

    def test_a_helper_the_tests_conftest_imports_is_frozen(self):
        self.write("tests/conftest.py", "import sys, pathlib\n"
                   "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))\n"
                   "from tests.plugin_rows import *  # noqa\n")
        self.write("tests/plugin_rows.py", "import pytest\n")
        self.frozen("tests/test_a1.py")
        self.assertIn("tests/plugin_rows.py", self.record()["paths"])

    def test_with_no_test_named_the_same_rule_holds(self):
        self.write("tests/b_stand.py", "B = 1\n")
        self.frozen()
        paths = set(self.record()["paths"])
        self.assertIn("tests/a_stand.py", paths)
        self.assertNotIn("tests/b_stand.py", paths)
        self.assertNotIn("tests/old_helper.py", paths)


class TestNoTestDirectoryIsSweptWhole(TwoPlannersCase):
    """The recurrence guard: in every directory either list calls a test directory, a helper no
    frozen test reaches, untracked or committed since the baseline, is not frozen."""

    def test_an_unreached_helper_in_any_test_directory_is_not_frozen(self):
        names = sorted(freeze.TEST_DIRS | testcount._SUPPORT_DIRS)
        for name in names:
            self.write(f"{name}/committed_helper.py", "X = 1\n")
        self.commit("helpers since the baseline")
        for name in names:
            self.write(f"{name}/untracked_helper.py", "X = 1\n")
            self.write(f"{name}/data/rows.json", "{}\n")
        ctx = self.ctx()
        held = freeze._frozen_set(ctx, ["tests/test_a1.py"], freeze._listed(ctx))
        stray = [rel for rel in held if "_helper" in rel or rel.endswith("rows.json")
                 or rel == "tests/b_stand.py"]
        self.assertEqual([], stray)
        self.assertIn("tests/a_stand.py", held)

    def test_a_js_test_holds_what_it_requires_and_names(self):
        self.write("tests/a.test.js", "const a = require('./a_stand');\n"
                   "const rows = require('../fixtures/a_rows.json');\n"
                   "import { b } from './lib/a_lib';\n")
        self.write("tests/a_stand.js", "module.exports = 1;\n")
        self.write("tests/lib/a_lib.ts", "export const b = 2;\n")
        self.write("fixtures/a_rows.json", "{}\n")
        self.write("tests/b_stand.js", "module.exports = 2;\n")
        ctx = self.ctx()
        held = set(freeze._frozen_set(ctx, ["tests/a.test.js"], freeze._listed(ctx)))
        for rel in ("tests/a_stand.js", "tests/lib/a_lib.ts", "fixtures/a_rows.json"):
            self.assertIn(rel, held)
        self.assertNotIn("tests/b_stand.js", held)

    def test_only_the_reach_decides_which_test_directory_files_are_held(self):
        """`_in_test_dir` names a test directory's file; only `_test_side` (what is not product
        code) and `_support` (what a reached reference may resolve to) ask it. A frozen set built
        from it directly is the sweep of #455 again."""
        tree = ast.parse(Path(freeze.__file__).read_text(encoding="utf-8"))
        callers = set()
        for function in ast.walk(tree):
            if isinstance(function, ast.FunctionDef):
                for node in ast.walk(function):
                    if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_in_test_dir":
                        callers.add(function.name)
        self.assertEqual({"_test_side", "_support"}, callers)


class TestRepair0069LetsGoOfHelpersNoTestReaches(TwoPlannersCase):
    """Freezes the code before 2.27.2 made hold every helper changed since the baseline; until
    their cards close they keep refusing writes to another card's helper. The repair lets go of
    what no frozen test reaches, in a freeze nothing has moved."""

    def repaired(self) -> str:
        return migrate._REPAIRS["0069-let-go-of-helpers-no-frozen-test-reaches"][1](self.ctx())

    def swept_the_old_way(self) -> dict:
        self.frozen("tests/test_a1.py", "tests/test_a2.py")
        record = self.record()
        stray = freeze.blob_hashes(self.ctx(), ["tests/b_stand.py", "tests/old_helper.py"])
        freeze.store.write_json(freeze.record_path(self.ctx(), self.card),
                                {**record, "paths": {**record["paths"], **stray}})
        return record

    def test_a_helper_no_frozen_test_reaches_is_let_go(self):
        record = self.swept_the_old_way()
        self.assertTrue(self.repaired())
        self.assertEqual(record["paths"], self.record()["paths"])
        self.assertEqual("", self.repaired())

    def test_a_freeze_with_a_file_moved_is_left_as_it_stands(self):
        self.swept_the_old_way()
        (self.repo / "tests/test_a1.py").write_text(NEW_SYMBOL)
        self.assertEqual("", self.repaired())
        self.assertIn("tests/b_stand.py", self.record()["paths"])
