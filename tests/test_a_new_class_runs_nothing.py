"""Card 0073: a new class in a frozen test defines no dunder and takes no class keyword.

The delta review of card 0070 ran each of these: appended to a frozen test, the code below made a
failing frozen test pass with the product unchanged, because a metaclass's `__new__`, a base's
`__init_subclass__` or `__class_getitem__` runs at collection while every expression around it
is inert.
"""

from __future__ import annotations

import unittest

from test_nothing_added_runs_at_collection import weakens

META = ("class Meta(type):\n"
        "    def __new__(mcs, name, bases, ns):\n"
        "        return super().__new__(mcs, name, bases, ns)\n\n\n"
        "class Helper(metaclass=Meta):\n"
        "    \"\"\"d\"\"\"\n")
SUBCLASS = ("class Base:\n"
            "    def __init_subclass__(cls):\n"
            "        cls.hit = True\n\n\n"
            "class Sub(Base):\n"
            "    \"\"\"d\"\"\"\n")
GETITEM = ("class H:\n"
           "    def __class_getitem__(cls, item):\n"
           "        return item\n\n\n"
           "def helper(x=H[0]):\n"
           "    return x\n")

class TestANewClassDefinesNoDunder(unittest.TestCase):
    def test_a_metaclass_new_is_refused(self):
        self.assertTrue(weakens(META))

    def test_init_subclass_is_refused(self):
        self.assertIn("__init_subclass__", weakens(SUBCLASS))

    def test_class_getitem_is_refused(self):
        self.assertIn("__class_getitem__", weakens(GETITEM))

    def test_a_class_keyword_is_refused(self):
        self.assertIn("metaclass", weakens("class Helper(metaclass=type):\n    \"\"\"d\"\"\"\n"))



if __name__ == "__main__":
    unittest.main()
