"""Card 0085: what may be added to a frozen test is allow-listed, not deny-listed.

Each review round on #462 ran a new shape of one hole in pytest: an added test replacing one the
frozen file has from elsewhere. A nested class whose base is in another file, a star import inside
`try`, a `TestCase` imported from a test module. Now nothing goes into a frozen class at any depth,
a new class's base is exactly `unittest.TestCase` or none, and a frozen file that star-imports,
calls `globals()` or `exec` anywhere takes no addition without the word.
"""

from __future__ import annotations

import unittest

from claude_bestpractice import freeze

PLAIN = ("import unittest\n\n\n"
         "class TestA(unittest.TestCase):\n"
         "    def test_a(self):\n"
         "        self.assertTrue(False)\n")
NESTED = ("from tests.contract import StorageContract\n\n\n"
          "class TestOuter:\n"
          "    class TestPg(StorageContract):\n"
          "        def test_local(self):\n"
          "            assert 1\n")
WRAPPED_STAR = ("try:\n    from tests.shared import *\nexcept ImportError:\n    pass\n\n\n"
                "def test_local():\n    assert 1\n")
IMPORTED_BASE = ("from tests.base import TestCase\n\n\n"
                 "class TestPg(TestCase):\n"
                 "    def test_local(self):\n"
                 "        assert 1\n")


def weakens(frozen: str, grown: str) -> str:
    return freeze.weakening(frozen, grown, False)


class TestNothingGoesIntoAFrozenClass(unittest.TestCase):
    def test_a_method_added_to_a_plain_frozen_class_is_refused(self):
        grown = PLAIN + "\n    def test_b(self):\n        self.assertTrue(True)\n"
        self.assertIn("frozen class", weakens(PLAIN, grown))

    def test_a_method_added_to_a_nested_frozen_class_is_refused(self):
        grown = NESTED + "\n        def test_roundtrip(self):\n            pass\n"
        self.assertIn("frozen class", weakens(NESTED, grown))


class TestAFrozenFileThatBindsNamesUnseenTakesNothing(unittest.TestCase):
    def test_a_star_import_inside_try_refuses_an_addition(self):
        self.assertIn("star import", weakens(WRAPPED_STAR, WRAPPED_STAR + "\n\ndef test_x():\n    pass\n"))

    def test_globals_anywhere_refuses_an_addition(self):
        frozen = "def setup():\n    globals().update({})\n\n\ndef test_local():\n    assert 1\n"
        self.assertIn("globals", weakens(frozen, frozen + "\n\ndef test_x():\n    pass\n"))


class TestANewClassHasAPlainBase(unittest.TestCase):
    def test_a_test_case_imported_from_a_test_module_is_refused_as_a_base(self):
        grown = IMPORTED_BASE + "\n\nclass TestNew(TestCase):\n    def test_contract(self):\n        pass\n"
        self.assertIn("TestCase", weakens(IMPORTED_BASE, grown))


if __name__ == "__main__":
    unittest.main()
