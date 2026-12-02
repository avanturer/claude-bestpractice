"""A frozen test is judged by the review of its diff, not refused at write (card 0106, 0165).

The plan, B2: «На мерже обязательное ревью при любом размере PR, если изменён или удалён тест-файл,
бывший на merge-base; если новый замороженный файл отличается от blob; если сдвинулась секция
раннера по `section_hash`.» The reviewer is handed the command that shows those changes, not their
text, and asked whether a test is weakened; a weakened test is a blocking finding.
"""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from helpers import git
from test_a_merge_is_judged_by_its_diff import DiffCase

from claude_bestpractice import freeze, mergecheck, plan, pullrequest, store

OLD_TEST = "def test_old():\n    assert 1 + 1 == 2\n"
NEW = "def test_new():\n    assert 2 == 2\n"
PYPROJECT = ('[project]\nname = "app"\n\n[tool.pytest.ini_options]\naddopts = "-q"\n\n'
             '[tool.ruff]\nline-length = 100\n')


class TestsCase(DiffCase):
    """The trunk holds a test and a pyproject; `feat/x` starts from it."""

    def setUp(self) -> None:
        super().setUp()
        git(["checkout", "-q", "main"], self.repo)
        self.write("tests/test_old.py", OLD_TEST)
        self.write("pyproject.toml", PYPROJECT)
        self.commit("a test and the runner's section on the trunk")
        git(["checkout", "-q", "-B", "feat/x", "main"], self.repo)

    def frozen(self, rel: str = "tests/test_new.py") -> None:
        """`rel`, committed, frozen for a card on `feat/x` as `claude-bp freeze` records it."""
        card = plan.add(self.ctx(), "the new test", done_when="it passes").id
        blob = git(["hash-object", rel], self.repo)
        store.write_json(freeze.record_path(self.ctx(), card), {
            "card": card, "tree": freeze._tree_id(self.ctx()), "branch": "feat/x",
            "acceptance": [rel], "paths": {rel: blob}})

    def needs_a_review(self) -> str:
        said = self.refused()
        self.assertIn(mergecheck.UNREVIEWED, said)
        self.assertIn("it changes tests", said)
        return said


class TestATestChangeNeedsAReviewAtAnySize(TestsCase):
    def test_a_test_the_merge_base_had_changed_or_deleted(self):
        for change in ({"tests/test_old.py": "def test_old():\n    pass\n"}, None):
            with self.subTest(deleted=change is None):
                if change is None:
                    git(["checkout", "-q", "-B", "feat/x", "main"], self.repo)
                    git(["rm", "-q", "tests/test_old.py"], self.repo)
                    self.ready({"src/app.py": "x = 1\n"})
                else:
                    self.ready(change)
                self.assertIn("tests/test_old.py", self.needs_a_review())

    def test_the_runners_section_moved(self):
        self.ready({"pyproject.toml": PYPROJECT.replace('"-q"', '"-q -k nothing"')})
        self.assertIn("pyproject.toml", self.needs_a_review())

    def test_a_new_test_merges_unreviewed(self):
        self.ready({"tests/test_new.py": "def test_new():\n    assert 2 == 2\n"})
        self.assert_merges()

    @unittest.skipUnless(freeze.tomllib, "below 3.11 any change to pyproject.toml moves it")
    def test_the_rest_of_a_runners_file_merges_unreviewed(self):
        self.ready({"pyproject.toml": PYPROJECT.replace("100", "120")})
        self.assert_merges()

    def test_a_new_frozen_test_changed_since_its_freeze(self):
        self.ready({"tests/test_new.py": NEW})
        self.frozen()
        self.assert_merges()
        self.change("tests/test_new.py", "def test_new():\n    pass\n")
        self.accept()
        self.assertIn("tests/test_new.py", self.needs_a_review())
        self.reviewed()
        self.assert_merges()


class TestTheReviewerIsHandedTheCommandAndTheQuestion(TestsCase):
    def test_the_brief_names_the_changes_by_a_command_that_shows_them(self):
        self.ready({"tests/test_old.py": "def test_old():\n    pass\n",
                    "src/app.py": "x = 1\n"})
        said = self.brief("a1")
        self.assertIn("weakened", said)
        self.assertIn("blocking finding", said)
        self.assertNotIn("assert 1 + 1", said)
        command = re.search(r"`(git diff [^`]*)`", said)
        self.assertIsNotNone(command, said)
        shown = subprocess.run(["bash", "-c", command.group(1)], cwd=self.repo,
                               capture_output=True, text=True, timeout=60)
        self.assertEqual(0, shown.returncode, shown.stderr)
        self.assertIn("-    assert 1 + 1 == 2", shown.stdout)
        self.assertNotIn("src/app.py", shown.stdout)


class TestWhatTheReviewProbesFound(TestsCase):
    """The review of #469, by its probes: each of these merged unreviewed."""

    def test_a_new_frozen_test_deleted(self):
        self.ready({"tests/test_new.py": NEW})
        self.frozen()
        git(["rm", "-q", "tests/test_new.py"], self.repo)
        self.change("src/app.py", "x = 2\n")
        self.accept()
        self.assertIn("tests/test_new.py", self.needs_a_review())
        said = self.brief("a2")
        self.assertRegex(said, r"git show [0-9a-f]{12}")

    def test_a_new_frozen_test_renamed_and_weakened(self):
        self.ready({"tests/test_new.py": NEW})
        self.frozen()
        git(["mv", "tests/test_new.py", "tests/test_feature.py"], self.repo)
        self.change("tests/test_feature.py", "def test_new():\n    pass\n")
        self.accept()
        self.assertIn("tests/test_new.py", self.needs_a_review())

    def test_a_runners_file_by_its_name(self):
        for rel, text in (
                ("vite.config.ts", "export default { test: { exclude: ['x.test.ts'] } }\n"),
                ("pytest.toml", "[pytest]\naddopts = ['--deselect', 'tests/test_old.py']\n"),
                ("tests/sub/conftest.py", "import pytest\n")):
            with self.subTest(rel=rel):
                git(["checkout", "-q", "-B", "feat/x", "main"], self.repo)
                self.ready({rel: text})
                self.assertIn(rel, self.needs_a_review())

    def test_a_new_setup_cfg_section(self):
        self.ready({"setup.cfg": "[tool:pytest]\naddopts = -k nothing\n"})
        self.assertIn("setup.cfg", self.needs_a_review())


class TestAMergeElsewhereEndsTheFreeze(TestsCase):
    def test_a_branch_the_trunk_took_in_without_this_gate_lets_its_freeze_go(self):
        self.ready({"tests/test_new.py": NEW})
        self.frozen()
        self.assertEqual(1, len(freeze.of_branch(self.ctx(), "feat/x")))
        git(["checkout", "-q", "main"], self.repo)
        git(["merge", "-q", "--no-ff", "-m", "merged on GitHub's page", "feat/x"], self.repo)
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.repo)
        git(["checkout", "-q", "feat/x"], self.repo)
        self.assertEqual(["feat/x"], pullrequest.reconcile(self.ctx(), "feat/x"))
        self.assertEqual([], freeze.of_branch(self.ctx(), "feat/x"))


class TestAPackageJsonsRunners(TestsCase):
    """jest's key, mocha's key and the `test*` scripts: `--exclude` in `npm test` is the same
    rigging as `--deselect` in pytest's `addopts` (the second review's P1, P2)."""

    def on_the_trunk(self, rel: str, text: str) -> None:
        git(["checkout", "-q", "main"], self.repo)
        self.write(rel, text)
        self.commit(f"{rel} on the trunk")
        git(["checkout", "-q", "-B", "feat/x", "main"], self.repo)

    def test_a_test_script_that_excludes_a_test(self):
        package = {"name": "a", "scripts": {"test": "vitest run", "build": "vite build"}}
        self.on_the_trunk("package.json", json.dumps(package))
        package["scripts"]["test"] = "vitest run --exclude src/pay.test.ts"
        self.ready({"package.json": json.dumps(package)})
        self.assertIn("package.json", self.needs_a_review())

    def test_a_mocha_key_that_ignores_a_test(self):
        self.ready({"package.json": json.dumps({"name": "a",
                                                "mocha": {"ignore": ["test/pay.spec.js"]}})})
        self.assertIn("package.json", self.needs_a_review())

    def test_the_rest_of_package_json_merges_unreviewed(self):
        package = {"name": "a", "scripts": {"test": "vitest run", "build": "vite build"}}
        self.on_the_trunk("package.json", json.dumps(package))
        package["scripts"]["build"] = "vite build --minify"
        package["version"] = "2.0.0"
        self.ready({"package.json": json.dumps(package)})
        self.assert_merges()


class TestAMergeSettledEndsTheFreeze(TestsCase):
    def test_merged_lets_its_branch_go_and_closed_does_not(self):
        self.ready({"tests/test_new.py": NEW})
        self.frozen()
        pullrequest.settle(self.ctx(), "feat/x", pullrequest.CLOSED)
        self.assertEqual(1, len(freeze.of_branch(self.ctx(), "feat/x")))

    def test_the_gates_own_merge_settles_it_merged(self):
        self.ready({"tests/test_new.py": NEW})
        self.frozen()
        pullrequest.settle(self.ctx(), "feat/x", pullrequest.MERGED)
        self.assertEqual([], freeze.of_branch(self.ctx(), "feat/x"))


class TestAFreezeHoldsWhicheverBranchTheTreeMovesTo(TestsCase):
    """YooKassa, card 0023: frozen on `feat/live-ready`, its tests edited and merged from another
    branch in the same tree. The merge read only the freezes of its own branch."""

    def frozen_on(self, branch: str, rel: str = "tests/test_new.py") -> None:
        card = plan.add(self.ctx(), "the new test", done_when="it passes").id
        store.write_json(freeze.record_path(self.ctx(), card), {
            "card": card, "tree": freeze._tree_id(self.ctx()), "branch": branch,
            "acceptance": [rel], "paths": {rel: git(["hash-object", rel], self.repo)}})

    def test_a_test_frozen_on_another_branch_edited_here_needs_a_review(self):
        self.ready({"tests/test_new.py": NEW})
        self.frozen_on("feat/live-ready")
        self.change("tests/test_new.py", "def test_new():\n    pass\n")
        self.accept()
        self.assertIn("tests/test_new.py", self.needs_a_review())

    def test_a_pull_request_that_leaves_another_branchs_frozen_test_merges_unreviewed(self):
        self.write("tests/test_new.py", NEW)
        self.frozen_on("feat/live-ready")
        (self.repo / "tests" / "test_new.py").unlink()
        self.ready({"src/app.py": "x = 1\n"})
        self.assert_merges()

    def test_a_merged_branch_that_does_not_hold_the_frozen_tests_keeps_the_freeze(self):
        self.write("tests/test_new.py", NEW)
        self.frozen_on("feat/x")
        self.assertEqual([], freeze.merged(self.ctx(), "feat/x"))
        self.assertEqual(1, len(freeze.of_branch(self.ctx(), "feat/x")))
        self.commit("the frozen test, on the branch")
        self.assertEqual(1, len(freeze.merged(self.ctx(), "feat/x")))

    def test_a_frozen_test_with_a_name_git_would_quote_renamed_here_needs_a_review(self):
        rel = "tests/test_заказ.py"
        self.ready({rel: NEW})
        self.frozen_on("feat/live-ready", rel)
        git(["mv", rel, "tests/test_order.py"], self.repo)
        self.change("tests/test_order.py", NEW)
        self.accept()
        self.assertIn(rel, self.needs_a_review())

    def test_a_branch_deleted_before_its_merge_is_settled_keeps_the_freeze(self):
        self.write("tests/test_new.py", NEW)
        self.commit("the frozen test")
        self.frozen_on("feat/live-ready")
        self.assertEqual([], freeze.merged(self.ctx(), "feat/live-ready"), "--delete-branch")
        self.assertEqual(1, len(freeze.of_branch(self.ctx(), "feat/live-ready")))

    def test_a_test_frozen_on_another_branch_of_this_tree_renamed_here_needs_a_review(self):
        self.ready({"tests/test_new.py": NEW})
        self.frozen_on("feat/live-ready")
        git(["mv", "tests/test_new.py", "tests/test_feature.py"], self.repo)
        self.change("tests/test_feature.py", NEW)
        self.accept()
        self.assertIn("tests/test_new.py", self.needs_a_review())


class TestAnExistingTestRenamed(TestsCase):
    def test_renamed_and_weakened_is_read_as_the_merge_bases_test(self):
        """The second review's P3."""
        git(["mv", "tests/test_old.py", "tests/test_renamed.py"], self.repo)
        self.ready({"tests/test_renamed.py": "def test_old():\n    pass\n"})
        self.assertIn("tests/test_old.py", self.needs_a_review())
