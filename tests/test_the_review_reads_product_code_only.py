"""The commit reviewer reports on product code only, and never on credentials.

Measured over thirty days, what it reported in tests and prose was the code a test is meant to
hold (a skipped test, a `breakpoint()` in a fixture) or prose quoting an example, and its
"possible credential" was a test fixture's JSON. A test is what `testcount.a_test_path` says one
is, prose is what its extension says it is (`sqlscan.PROSE_SUFFIXES`), and a credential is the
write-time scan's alone.

Samples are assembled at run time, so this file does not itself read as the thing it tests.
"""

from __future__ import annotations

# First: through `helpers` it puts the plugin's library on the path the next import needs.
from test_a_faked_green_is_named import ReviewCase

from claude_bestpractice import reviewrules

LEFTOVER = "def total():\n    " + "breakpoint" + "()\n    return 1\n"
SWALLOWED = "try:\n    run()\nexcept ValueError:\n    pa" + "ss\n"
SKIPPED = "import pytest\n\n\n@pytest.mark." + "skip\ndef test_a():\n    assert run()\n"
KEY = "AKIA" + "Q3EGHJKLMNPQRSTU"


class TestATestIsNotReviewed(ReviewCase):
    def test_a_test_file_is_not_reported(self):
        self.start()
        self.write("tests/test_cart.py", SKIPPED + LEFTOVER + SWALLOWED)
        self.assertEqual("", self.said())

    def test_a_tests_support_is_not_reported(self):
        self.start()
        self.write("tests/conftest.py", LEFTOVER)
        self.assertEqual("", self.said())


class TestProseIsNotReviewed(ReviewCase):
    def test_markdown_and_text_are_not_reported(self):
        self.start()
        self.write("docs/guide.md", "Call `console." + "log(x)` to see it.\n")
        self.write("NOTES.txt", LEFTOVER)
        self.write(".claude/rules/how.md", SWALLOWED)
        self.assertEqual("", self.said())


class TestProductCodeIsStillReviewed(ReviewCase):
    def test_a_debug_leftover_in_product_code(self):
        self.start()
        self.write("src/cart.py", LEFTOVER)
        self.assertIn("debug-leftover at src/cart.py:", self.said())

    def test_a_swallowed_exception_in_product_code(self):
        self.start()
        self.write("src/cart.py", SWALLOWED)
        self.assertIn("swallowed-exception at src/cart.py:", self.said())


class TestACredentialIsNotTheReviewers(ReviewCase):
    def test_a_key_in_product_code_is_not_a_review_finding(self):
        self.start()
        self.write("src/settings.py", f'AWS_KEY = "{KEY}"\n')
        self.assertNotIn("secret", self.said())

    def test_the_rules_have_no_secret_class(self):
        self.assertNotIn("secret", {name for name, _, _ in reviewrules.CHECKS})


if __name__ == "__main__":
    import unittest

    unittest.main()
