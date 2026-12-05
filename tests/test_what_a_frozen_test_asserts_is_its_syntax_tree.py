"""What a frozen Python test asserts, read by its syntax tree (card 0171, decision 0186).

`freeze._asserts` sets aside layout, comments, quote style and the order and grouping of each run
of consecutive imports; everything else a linter may rewrite changes what the test says, and a
freeze after the code refuses it.
"""

from __future__ import annotations

import unittest

from claude_bestpractice import freeze

BASE = ("import os\n"
        "from app.core import new, old\n"
        "\n"
        "\n"
        "def test_new():\n"
        "    assert new() == old() + 1\n"
        "    assert os.sep\n")


class TestWhatAFrozenTestAsserts(unittest.TestCase):
    def same(self, changed: str) -> None:
        self.assertIsNotNone(freeze._asserts(BASE))
        self.assertEqual(freeze._asserts(BASE), freeze._asserts(changed))

    def differs(self, changed: str) -> None:
        self.assertNotEqual(freeze._asserts(BASE), freeze._asserts(changed))

    def test_imports_reordered_and_split_keep_it(self):
        self.same(BASE.replace("import os\nfrom app.core import new, old\n",
                               "from app.core import old\nfrom app.core import new\nimport os\n"))

    def test_imports_reordered_in_a_function_body_keep_it(self):
        inner = "def helper():\n    import sys\n    import json\n    return sys, json\n"
        moved = "def helper():\n    import json\n    import sys\n    return sys, json\n"
        self.assertEqual(freeze._asserts(BASE + inner), freeze._asserts(BASE + moved))

    def test_an_import_removed_changes_it(self):
        self.differs(BASE.replace("import os\n", ""))

    def test_an_alias_changes_it(self):
        self.differs(BASE.replace("import os\n", "import os as o\n"))

    def test_a_relative_import_is_not_an_absolute_one(self):
        self.assertNotEqual(freeze._asserts("from . import core\n"),
                            freeze._asserts("import core\n"))

    def test_an_import_moved_across_a_statement_changes_it(self):
        self.assertNotEqual(freeze._asserts("import a\nx = 1\nimport b\n"),
                            freeze._asserts("import a\nimport b\nx = 1\n"))

    def test_two_imports_of_one_name_swapped_change_it(self):
        old_last = "from app.new import total\nfrom app.old import total\n\nassert total() == 3\n"
        new_last = "from app.old import total\nfrom app.new import total\n\nassert total() == 3\n"
        self.assertNotEqual(freeze._asserts(old_last), freeze._asserts(new_last))
        aliased = "import app.old as core\nimport app.new as core\n"
        self.assertNotEqual(freeze._asserts(aliased),
                            freeze._asserts("import app.new as core\nimport app.old as core\n"))
        starred = "from app.old import *\nfrom app.new import total\n"
        self.assertNotEqual(freeze._asserts(starred),
                            freeze._asserts("from app.new import total\nfrom app.old import *\n"))

    def test_a_reorder_that_binds_no_name_twice_keeps_it(self):
        self.assertEqual(freeze._asserts("import os.path\nimport os\nfrom app import total\n"),
                         freeze._asserts("from app import total\nimport os\nimport os.path\n"))

    def test_a_docstring_added_changes_it(self):
        self.differs('"""The card\'s test."""\n' + BASE)

    def test_an_expression_rewritten_changes_it(self):
        self.assertNotEqual(freeze._asserts("assert x == None\n"),
                            freeze._asserts("assert x is None\n"))

    def test_a_file_that_does_not_parse_keeps_nothing(self):
        self.assertIsNone(freeze._asserts(BASE + "def broken(:\n"))
        self.assertIsNone(freeze._asserts(None))


if __name__ == "__main__":
    unittest.main()
