"""Acceptance tests are frozen before the code: they must fail first, and are kept by blob.

The founder's plan: «Тест обязан падать до кода. Падение на импорте нового символа
засчитывается. Для рефакторинга — тесты зелёные на базовом коммите.» (decision 0121) And since
card 0106: «Отказа при записи и слова `+refreeze` больше нет.» A change to a frozen test is
judged by the review of the diff at the merge (decision 0164,
`tests/test_a_frozen_test_is_judged_by_its_review.py`).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
import tempfile
from pathlib import Path

from helpers import BIN, RepoCase, git

from claude_bestpractice import freeze, mergecheck, plan

NEW_SYMBOL = "from app.core import new\n\n\ndef test_new():\n    assert new() == 2\n"
OLD_BEHAVIOUR = "from app.core import old\n\n\ndef test_old():\n    assert old() == 1\n"


def _pytest_runs() -> bool:
    found = subprocess.run(["python3", "-c", "import pytest"], capture_output=True, timeout=60)
    return found.returncode == 0


@unittest.skipUnless(_pytest_runs(), "the freeze runs the acceptance tests with python3's pytest")
class FrozenCase(RepoCase):
    """A small Python project with a card, its product code committed and no test yet."""

    def setUp(self) -> None:
        super().setUp()
        self.write("app/__init__.py", "")
        self.write("app/core.py", "def old():\n    return 1\n")
        self.write("tests/conftest.py", "import sys, pathlib\n"
                   "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))\n")
        self.commit("product code")
        git(["switch", "-q", "-c", "feat/x"], self.repo)
        self.card = plan.add(self.ctx(), "the new symbol", done_when="new() is 2").id

    def freeze_cli(self, *args: str) -> subprocess.CompletedProcess:
        """`claude-bp freeze`, run as a session runs it."""
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "freeze", *args],
                              cwd=str(self.repo), capture_output=True, text=True, timeout=300,
                              env=dict(os.environ))

    def frozen(self, *tests: str, card: str = "") -> subprocess.CompletedProcess:
        done = self.freeze_cli(card or self.card, *tests)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return done

    def record(self, card: str = "") -> dict | None:
        """The freeze of `card` (this case's own by default) in this tree, or None."""
        return freeze.live(self.ctx(), card or self.card)

    def said(self, proc: subprocess.CompletedProcess) -> str:
        """What a hook told the session beside its decision."""
        out = json.loads(proc.stdout or "{}").get("hookSpecificOutput") or {}
        return str(out.get("additionalContext") or "")

    def pre_tool(self, tool: str, tool_input: dict, cwd=None) -> subprocess.CompletedProcess:
        return self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                          "tool_name": tool, "tool_input": tool_input}, cwd=cwd)


class TestTheFreezeKeepsTheAcceptanceTestsByBlob(FrozenCase):
    def test_the_named_tests_are_kept_by_a_blob_git_holds(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        record = self.record()
        self.assertEqual(self.card, record["card"])
        self.assertEqual(git(["rev-parse", "--abbrev-ref", "HEAD"], self.repo), record["branch"])
        blob = git(["hash-object", "tests/test_new.py"], self.repo)
        self.assertEqual({"tests/test_new.py": blob}, record["paths"])
        self.assertEqual("blob", git(["cat-file", "-t", blob], self.repo))

    def test_with_no_test_named_the_tests_changed_since_the_baseline_are_the_acceptance_tests(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen()
        self.assertEqual(["tests/test_new.py"], self.record()["acceptance"])

    def test_the_freeze_is_kept_in_tier_b_where_no_session_writes(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        path = freeze.record_path(self.ctx(), self.card)
        self.assertTrue(path.is_file())
        self.assertEqual("deny", self.hook_decision(self.pre_tool(
            "Write", {"file_path": str(path), "content": "{}"})))


class TestATestMustFailBeforeTheCode(FrozenCase):
    def test_an_import_of_a_symbol_not_yet_written_counts_as_failing(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        done = self.frozen("tests/test_new.py")
        self.assertIn("fail", self.record()["outcome"]["verdict"])
        self.assertIn("new", done.stdout)

    def test_a_package_a_level_or_two_down_is_the_projects_own(self):
        """fuddy keeps its package at backend/src/fuddy: its new symbol was read as a third-party
        import, and a failing acceptance test there could not be frozen."""
        root = Path(tempfile.mkdtemp(prefix="claude-bestpractice-test-"))
        (root / "backend" / "src" / "fuddy" / "scoring").mkdir(parents=True)
        (root / "backend" / "src" / "fuddy" / "scoring" / "formula.py").write_text("", "utf-8")
        said = ("E   ImportError: cannot import name 'score_not_written_yet' from "
                "'fuddy.scoring.formula' (/x/backend/src/fuddy/scoring/formula.py)")
        self.assertTrue(freeze._a_symbol_not_yet_written(root, said))
        self.assertFalse(freeze._a_symbol_not_yet_written(
            root, "E   ModuleNotFoundError: No module named 'sqlalchemy'"))

    def test_an_assertion_that_fails_counts_as_failing(self):
        self.write("tests/test_new.py", "from app.core import old\n\n\ndef test_two():\n"
                                        "    assert old() == 2\n")
        self.frozen("tests/test_new.py")

    def test_a_test_that_already_passes_is_not_frozen(self):
        self.write("tests/test_new.py", OLD_BEHAVIOUR)
        done = self.freeze_cli(self.card, "tests/test_new.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("test_old", done.stdout + done.stderr)
        self.assertIsNone(self.record())

    def test_a_broken_import_of_something_else_does_not_count(self):
        self.write("tests/test_new.py", "import a_package_nobody_installed\n\n\n"
                                        "def test_x():\n    assert False\n")
        done = self.freeze_cli(self.card, "tests/test_new.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("a_package_nobody_installed", done.stdout + done.stderr)
        self.assertIsNone(self.record())

    def test_a_card_that_is_not_on_the_board_freezes_nothing(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        done = self.freeze_cli("9999", "tests/test_new.py")
        self.assertEqual(1, done.returncode)
        self.assertIsNone(self.record())


class TestARefactorsTestsPassOnTheBaseline(FrozenCase):
    def test_tests_green_on_the_untouched_baseline_code_are_frozen(self):
        self.write("tests/test_old.py", OLD_BEHAVIOUR)
        self.frozen("--refactor", "tests/test_old.py")
        self.assertTrue(self.record()["refactor"])

    def test_a_failing_test_is_not_a_refactors(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        done = self.freeze_cli("--refactor", self.card, "tests/test_new.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIsNone(self.record())

    def test_product_code_already_changed_is_no_longer_the_baseline(self):
        self.write("tests/test_old.py", OLD_BEHAVIOUR)
        self.write("app/core.py", "def old():\n    return 1\n\n\ndef extra():\n    return 3\n")
        done = self.freeze_cli("--refactor", self.card, "tests/test_old.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("app/core.py", done.stdout + done.stderr)
        self.assertIsNone(self.record())


class TestARiskyPathWrittenUnplannedIsSaidOnce(FrozenCase):
    """Issue #428. The defaults said the planner goes before code on every risky path, marked
    enforced, and nothing said a word to a session writing a payments module itself. Advisory,
    as the defaults now say: one note per tree, and the write goes through."""

    def write_payments(self, rel: str = "app/payments.py") -> subprocess.CompletedProcess:
        return self.pre_tool("Write", {"file_path": str(self.repo / rel),
                                       "content": "def charge():\n    return 1\n"})

    def test_the_first_write_to_a_risky_path_with_no_freeze_names_the_planner(self):
        proc = self.write_payments()
        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)
        said = self.said(proc)
        self.assertIn("bestpractice:planner", said)
        self.assertIn("claude-bp freeze", said)
        self.assertIn("payments", said)

    def test_it_is_said_once_per_tree(self):
        self.write_payments()
        self.assertEqual("", self.said(self.write_payments("app/billing.py")))

    def test_a_tree_with_its_tests_frozen_is_told_nothing(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        self.assertEqual("", self.said(self.write_payments()))

    def test_a_path_that_is_no_risk_is_told_nothing(self):
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "app/core.py"),
                                       "content": "def old():\n    return 1\n"})
        self.assertEqual("", self.said(proc))
        self.assertIn("bestpractice:planner", self.said(self.write_payments()))


class TestAFreezeIsMadeOnABranch(FrozenCase):
    """The merge of a branch reads its freeze (`freeze.of_branch`): one made on the trunk or on a
    detached HEAD would be read by no merge, so it is not made."""

    def test_on_the_trunk_or_a_detached_head_nothing_is_frozen(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        for where, said in ((["switch", "-q", "main"], "trunk"),
                            (["switch", "-q", "--detach"], "detached")):
            with self.subTest(said=said):
                git(where, self.repo)
                done = self.freeze_cli(self.card, "tests/test_new.py")
                self.assertEqual(1, done.returncode, done.stdout)
                self.assertIn(said, done.stdout + done.stderr)
                self.assertIsNone(self.record())


class TestNothingIsRefusedAtWrite(FrozenCase):
    """Card 0106: the write refusal and `+refreeze` are gone. A frozen test, a conftest or a
    runner's file is written like any other file once the code has begun."""

    def test_a_frozen_test_and_a_conftest_are_written_after_the_code(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        self.write("app/core.py", "def old():\n    return 1\n\n\ndef new():\n    return 0\n")
        for rel in ("tests/test_new.py", "tests/conftest.py", "pytest.ini"):
            proc = self.pre_tool("Write", {"file_path": str(self.repo / rel), "content": "x = 1\n"})
            self.assertNotEqual("deny", self.hook_decision(proc), rel + proc.stdout)

    def test_the_word_and_the_commands_that_took_it_are_gone(self):
        from claude_bestpractice import config

        self.assertNotIn("refreeze", config.APPROVAL_WORDS)
        for gone in ("refusal", "lift", "restore", "moved", "reached", "amendable"):
            self.assertFalse(hasattr(freeze, gone), gone)
        for flag in ("--lift", "--restore"):
            self.assertNotEqual(0, self.freeze_cli(flag).returncode, flag)


class TestEachCardHasItsOwnFreeze(FrozenCase):
    """Issues #438 and #445. A freeze is per tree and card; it names every test it holds."""

    def setUp(self) -> None:
        super().setUp()
        self.other = plan.add(self.ctx(), "another symbol", done_when="it is there").id
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.write("tests/test_newer.py", NEW_SYMBOL.replace("test_new", "test_newer"))
        self.frozen("tests/test_new.py")

    def test_a_second_card_freezes_beside_the_first(self):
        done = self.freeze_cli(self.other, "tests/test_newer.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn("tests/test_newer.py", done.stdout)
        self.assertEqual(["tests/test_new.py"], self.record()["acceptance"])
        self.assertEqual(["tests/test_newer.py"], self.record(self.other)["acceptance"])
        shown = self.freeze_cli().stdout
        for named in (self.card, self.other, "tests/test_new.py", "tests/test_newer.py"):
            self.assertIn(named, shown)

    def test_a_card_cannot_take_another_cards_acceptance_test(self):
        done = self.freeze_cli(self.other, "tests/test_new.py", "tests/test_newer.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn(self.card, done.stdout + done.stderr)
        self.assertIsNone(self.record(self.other))
        # Named none, the card takes the tests changed since the baseline but the other's.
        self.assertEqual(0, self.freeze_cli(self.other).returncode)
        self.assertEqual(["tests/test_newer.py"], self.record(self.other)["acceptance"])


class TestAFreezeLivesUntilItsBranchMerges(FrozenCase):
    """Its blobs are what the merge reads a frozen test against: a card done keeps them until its
    branch merges; a card withdrawn, whose work no pull request carries, lets them go."""

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        self.branch = self.record()["branch"]

    def test_a_card_done_keeps_its_freeze(self):
        landed, error = plan.complete(self.ctx(), self.card)
        self.assertIsNotNone(landed, error)
        self.assertIsNotNone(self.record())
        self.assertEqual([self.record()], freeze.of_branch(self.ctx(), self.branch))

    def test_a_card_withdrawn_ends_its_freeze(self):
        taken = plan.withdraw_filed(self.ctx(), "", lambda task: task.id == self.card)
        self.assertEqual([self.card], [task.id for task in taken])
        self.assertIsNone(self.record())

    def test_a_merge_that_ran_ends_the_freezes_of_its_branch_alone(self):
        held = {"mergecheck": {"branch": self.branch}}
        mergecheck.after_the_merge(self.ctx(), held, merged=False)
        self.assertIsNotNone(self.record())
        mergecheck.after_the_merge(self.ctx(), {"mergecheck": {"branch": "feat/other"}}, merged=True)
        self.assertIsNotNone(self.record())
        mergecheck.after_the_merge(self.ctx(), held, merged=True)
        self.assertIsNone(self.record())


class TestACardWithNoSpecIsToldSo(FrozenCase):
    """Issue #447: one planner put its spec in `docs/specs/`, two on the card. The freeze names a
    card whose body is still `plan.NO_DETAIL`, and where its spec goes. Advisory: it freezes."""

    def test_a_card_with_no_detail_is_named(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        done = self.frozen("tests/test_new.py")
        self.assertIn("claude-bp-plan update", done.stdout)

    def test_a_card_with_its_spec_is_told_nothing(self):
        self.card = plan.add(self.ctx(), "specced", body="1. new() is 2", done_when="it is").id
        self.write("tests/test_new.py", NEW_SYMBOL)
        done = self.frozen("tests/test_new.py")
        self.assertNotIn("claude-bp-plan update", done.stdout)


def _plugin_sources() -> list[Path]:
    """Every Python source of the plugin: its library and its extensionless gates and commands."""
    plugin = Path(__file__).resolve().parent.parent / "plugin"
    gates = [path for path in sorted((plugin / "bin").iterdir())
             if path.is_file() and not path.suffix
             and path.read_text(encoding="utf-8").startswith("#!/usr/bin/env python")]
    return [*sorted((plugin / "lib" / "claude_bestpractice").glob("*.py")), *gates]


def _called(node) -> str:
    """The name a call calls, bare or as an attribute; "" for anything else."""
    import ast

    func = node.func if isinstance(node, ast.Call) else None
    return getattr(func, "attr", "") or getattr(func, "id", "")


def _names_the_freezes_dir(arg) -> bool:
    import ast

    if isinstance(arg, ast.Constant):
        return arg.value == freeze.DIRNAME
    return isinstance(arg, ast.Attribute) and arg.attr == "DIRNAME" \
        and getattr(arg.value, "id", "") == "freeze"


class TestOnlyTheFreezeModuleNamesItsRecords(unittest.TestCase):
    """One source of truth for where a freeze is kept: a reader that built `freezes/<tag>.json`
    itself would read one card's record per tree again, as every reader did before #445."""

    def test_nothing_outside_freeze_builds_a_freezes_path(self):
        import ast

        found = []
        for path in _plugin_sources():
            if path.name == "freeze.py":
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                named = _called(node)
                if named == "record_path" or named == "tier_b" and any(
                        _names_the_freezes_dir(arg) for arg in node.args):
                    found.append(f"{path.name}:{node.lineno} {named}")
        self.assertGreater(len(_plugin_sources()), 10)
        self.assertEqual([], found)


class TestGoTestsAreJudgedByWhatGoSaid(unittest.TestCase):
    def test_a_build_failing_on_an_undefined_symbol_counts_as_failing(self):
        said = "# app [app.test]\n./add_test.go:6:9: undefined: Add\nFAIL\tapp [build failed]\n"
        self.assertEqual("", freeze.go_not_failing(said, 1, ["TestAdd"]))

    def test_a_passing_go_test_is_named(self):
        said = '{"Action":"pass","Test":"TestAdd"}\n{"Action":"pass"}\n'
        self.assertIn("TestAdd", freeze.go_not_failing(said, 0, ["TestAdd"]))

    def test_a_syntax_error_does_not_count(self):
        said = "./add_test.go:3:1: syntax error: non-declaration statement\nFAIL\tapp [setup failed]\n"
        self.assertNotEqual("", freeze.go_not_failing(said, 1, ["TestAdd"]))

    def test_a_failing_go_test_counts(self):
        said = '{"Action":"fail","Test":"TestAdd"}\n{"Action":"fail"}\n'
        self.assertEqual("", freeze.go_not_failing(said, 1, ["TestAdd"]))


if __name__ == "__main__":
    unittest.main()
