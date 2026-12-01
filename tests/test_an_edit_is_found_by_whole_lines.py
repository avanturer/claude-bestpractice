"""An edit's lines are found as whole lines of the file its batch left (#468 review).

Matched anywhere in the text, an edit's `new_string` marked a line that only held it inside, and
the lint reported someone else's line; partly written over by a later edit of the batch, it
marked nothing, and the line of it that stood went unlinted. Now a string stands on whole lines;
one only inside a line lints the whole file; one a later edit changed marks what of it stands.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from claude_bestpractice import editcheck


class TestAnEditIsFoundByWholeLines(unittest.TestCase):
    def setUp(self) -> None:
        made = tempfile.TemporaryDirectory()
        self.addCleanup(made.cleanup)
        self.path = Path(made.name) / "app.py"

    def lines(self, text: str, *strings: str) -> set[int] | None:
        self.path.write_text(text)
        return editcheck.lines_written(self.path, list(strings))

    def test_a_line_that_only_holds_the_string_inside_is_not_marked(self) -> None:
        self.assertEqual({1}, self.lines("x = None\nif y is x = None:\n    pass\n", "x = None"))
        self.assertEqual({2, 3}, self.lines("a = 1\nb = 2\nc = 3\n", "\nb = 2\nc = 3\n"))

    def test_a_string_within_a_line_lints_the_whole_file(self) -> None:
        self.assertIsNone(self.lines("value = compute(a, b)\n", "compute(a, b)"))
        self.assertIsNone(self.lines("a = 1\nc = 30\n", "a = 1", "c = 3"))

    def test_the_line_a_later_edit_left_of_a_string_is_still_marked(self) -> None:
        # Edit one wrote both lines; edit two changed the second, and marks its own.
        self.assertEqual({1, 2}, self.lines("c = FLAGGED\nd = 3\n", "c = FLAGGED\nd = 2\n", "d = 3"))
        # Written over whole, a string marks nothing: the call after it marks what it wrote.
        self.assertEqual({1}, self.lines("c = 3\n", "c = FLAGGED\n", "c = 3"))


if __name__ == "__main__":
    unittest.main()
