"""Card 0084: an added test cannot shadow one the frozen file inherits or star-imports.

The full review of #462 ran both in pytest: the frozen `TestPg(StorageContract)` failed on a test it
inherits from another file, and an added `def test_roundtrip(self): pass` in it replaced that test;
a frozen module that star-imports `test_x` passed once an added `def test_x(): pass` replaced it.
The names come from another file, so the frozen text never spells them.
"""

from __future__ import annotations

import unittest

from claude_bestpractice import freeze

CONTRACT = ("from tests.contract import StorageContract\n\n\n"
            "class TestPg(StorageContract):\n"
            "    def test_local(self):\n"
            "        assert 1\n")
STAR = "from tests.shared import *\n\n\ndef test_local():\n    assert 1\n"


def grown(frozen: str, old: str, new: str) -> str:
    assert old in frozen
    return frozen.replace(old, new, 1)


class TestAnInheritedTestIsNotShadowed(unittest.TestCase):
    def test_a_method_added_to_a_class_with_an_outside_base_is_refused(self):
        text = grown(CONTRACT, "        assert 1\n",
                     "        assert 1\n\n    def test_roundtrip(self):\n        pass\n")
        self.assertIn("StorageContract", freeze.weakening(CONTRACT, text, False))

    def test_a_def_added_beside_a_star_import_is_refused(self):
        why = freeze.weakening(STAR, STAR + "\n\ndef test_x():\n    pass\n", False)
        self.assertIn("star import", why)


if __name__ == "__main__":
    unittest.main()
