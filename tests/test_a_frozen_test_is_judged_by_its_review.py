"""A frozen test is judged by the review of its diff, not refused at write (card 0106, 0164).

The plan, B2: «На мерже обязательное ревью при любом размере PR, если изменён или удалён тест-файл,
бывший на merge-base; если новый замороженный файл отличается от blob; если сдвинулась секция
раннера по `section_hash`.» The reviewer is handed the command that shows those changes, not their
text, and asked whether a test is weakened; a weakened test is a blocking finding.
"""

from __future__ import annotations

import re
import subprocess
import unittest

from helpers import git
from test_a_merge_is_judged_by_its_diff import DiffCase

from claude_bestpractice import freeze, mergecheck, migrate, plan, store

OLD_TEST = "def test_old():\n    assert 1 + 1 == 2\n"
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
        self.ready({"tests/test_new.py": "def test_new():\n    assert 2 == 2\n"})
        card = plan.add(self.ctx(), "the new test", done_when="it passes").id
        blob = git(["hash-object", "tests/test_new.py"], self.repo)
        store.write_json(freeze.record_path(self.ctx(), card), {
            "card": card, "tree": freeze._tree_id(self.ctx()), "branch": "feat/x",
            "acceptance": ["tests/test_new.py"], "paths": {"tests/test_new.py": blob}})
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


class TestRepair0073LetsGoOfLiftedAndTreeFreezes(TestsCase):
    def test_lifted_and_one_per_tree_records_go_and_a_standing_one_stays(self):
        ctx = self.ctx()
        card = plan.add(ctx, "a card", done_when="done").id
        standing = {"card": card, "tree": freeze._tree_id(ctx), "branch": "feat/x",
                    "paths": {"tests/test_old.py": "0" * 40}}
        store.write_json(freeze.record_path(ctx, card), standing)
        directory = freeze.record_path(ctx, card).parent
        store.write_json(directory / "0123456789ab.json", {"paths": {}})
        store.write_json(directory / freeze.file_name(freeze._tag(ctx), "0999"),
                         {**standing, "card": "0999", "lifted": {"at": 1}})
        self.assertIn("removed 2", migrate._let_go_of_lifted_and_tree_freezes(ctx))
        self.assertEqual([freeze.record_path(ctx, card)], freeze.kept_files(ctx))
        self.assertEqual("", migrate._let_go_of_lifted_and_tree_freezes(ctx))
