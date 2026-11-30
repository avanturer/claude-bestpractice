"""A branch's type is read off whole words of the instruction, never off letters inside one.

`branch_type` matched substrings, so an end-to-end checkup's sessions were sent to branches
that misnamed their work: "Show the latest orders" became `test/` (lates-T-E-S-T), "Add a
prefix option" and "Add a debug flag" became `fix/` (pre-FIX, de-BUG). The type is what the
founder will read on the pull request, so a wrong one is a wrong report.
"""

from __future__ import annotations

import unittest

from helpers import RepoCase  # noqa: F401  (puts the plugin's lib on the path)

from claude_bestpractice import worktree


class TestAWordInsideAnotherIsNotThatWord(unittest.TestCase):
    def test_letters_inside_a_word_name_no_type(self):
        for task in (
            "Show the latest orders",
            "Add a prefix option",
            "Add a debug flag",
            "Add a docker compose file",
            "Support a suffix on the slug",
            "Add a fixture loader for the seed data",
            "Protest form for the landing page",
        ):
            self.assertEqual(worktree.branch_type(task), "feat", task)

    def test_the_word_itself_and_its_forms_still_name_it(self):
        for task, expected in (
            ("fix the barcode parser", "fix"),
            ("Fixes the crash on empty input", "fix"),
            ("the importer is broken", "fix"),
            ("two bugs in the slug helper", "fix"),
            ("Hotfix the checkout crash", "fix"),
            ("bugfix: login loop", "fix"),
            ("fixup the importer", "fix"),
            ("add tests for the parser", "test"),
            ("testing the exporter end to end", "test"),
            ("document the public API", "docs"),
            ("write documentation for the module", "docs"),
            ("update the README", "docs"),
            ("refactoring the billing module", "refactor"),
            ("rewrite the importer", "refactor"),
            ("clean up the handlers", "refactor"),
            ("optimize the query", "perf"),
            ("speed up the database query", "perf"),
            ("bump the dependencies", "chore"),
        ):
            self.assertEqual(worktree.branch_type(task), expected, task)

    def test_russian_stems_still_name_their_type(self):
        for task, expected in (
            ("почини парсер штрихкодов", "fix"),
            ("исправь падение на пустом вводе", "fix"),
            ("задокументируй модуль", "docs"),
            ("отрефактори модуль оплаты", "refactor"),
            ("напиши тесты", "test"),
            ("ускорь запрос", "perf"),
            ("обнови зависимости", "chore"),
            ("покажи последние заказы", "feat"),
        ):
            self.assertEqual(worktree.branch_type(task), expected, task)


if __name__ == "__main__":
    unittest.main()
