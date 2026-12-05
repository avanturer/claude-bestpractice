"""Two imports that bind one name keep their order in what a frozen test asserts (card 0171).

`freeze._asserts` reads a run of consecutive imports as a set, so that a linter's sort and merge
re-freeze. Where two imports in the run bind the same name, the one written last is what the test
calls: swapping `from app.old import total` and `from app.new import total` changes the function
under test, and a freeze after the code refuses it. A reorder that binds no name twice still
freezes again.
"""

from __future__ import annotations

import unittest

from test_a_frozen_test_is_re_frozen_when_it_keeps_what_it_asserts import TEST, ReFreezeCase

FROZEN = ("from app.old import total\n"
          "from app.new import total\n"
          "import os\n"
          "\n"
          "\n"
          "def test_total():\n"
          "    assert total() == 2\n"
          "    assert os.sep\n")
SWAPPED = FROZEN.replace("from app.old import total\nfrom app.new import total\n",
                         "from app.new import total\nfrom app.old import total\n")
# Each `total` bound to its own name: no name bound twice, so the run is read as a set.
ALIASED = FROZEN.replace("from app.old import total\n", "from app.old import total as old_total\n")
REORDERED = ALIASED.replace("from app.old import total as old_total\nfrom app.new import total\n"
                            "import os\n",
                            "import os\nfrom app.new import total\n"
                            "from app.old import total as old_total\n")


class TestTwoImportsOfOneNameKeepTheirOrder(ReFreezeCase):
    def frozen_then_coded_twice(self, frozen: str = FROZEN) -> dict:
        """`frozen` frozen while app.new is missing, then both modules written so that it passes
        whichever `total` it calls."""
        self.write("app/old.py", "def total():\n    return 2\n")
        self.write(TEST, frozen)
        done = self.cli(self.repo, self.card, TEST)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.write("app/new.py", "def total():\n    return 2\n")
        return self.record()

    def test_the_two_imports_swapped_after_the_code_are_refused(self):
        first = self.frozen_then_coded_twice()["paths"]
        self.write(TEST, SWAPPED)
        done = self.cli(self.repo, self.card, TEST)
        said = done.stdout + done.stderr
        self.assertEqual(1, done.returncode, said)
        self.assertIn("independent-reviewer", said)
        self.assertEqual(first, self.record()["paths"])

    def test_a_reorder_that_binds_no_name_twice_is_frozen_again(self):
        self.frozen_then_coded_twice(ALIASED)
        self.write(TEST, REORDERED)
        done = self.cli(self.repo, self.card, TEST)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual({TEST: self.blob(TEST)}, self.record()["paths"])


if __name__ == "__main__":
    unittest.main()
