"""An edit's lines are read off git's diff of the file, not guessed from its text (#468 review).

Found by its `new_string`, an edit marked every line identical to one it wrote (`});`,
`return None`) as its own, and an edit within a line had the whole file linted. The lines are the
hunks of `git diff -U0 HEAD` of the file; every line only where git has nothing to differ from.
"""

from __future__ import annotations

from helpers import RepoCase, git

from claude_bestpractice import editcheck


class TestTheLinesAreTheDiffs(RepoCase):
    def lines(self, before: str, after: str, rel: str = "app.py") -> set[int] | None:
        self.write(rel, before)
        self.commit("before")
        path = self.write(rel, after)
        return editcheck.lines_written(self.ctx(), path)

    def test_a_rename_marks_its_lines_and_not_the_same_text_elsewhere(self):
        self.assertEqual({4, 5}, self.lines("def a():\n    return g()\n\ndef g():\n    return 1\n",
                                            "def a():\n    return g()\n\ndef k():\n    return 2\n"))

    def test_a_closing_line_of_another_function_is_not_marked(self):
        before = "one(() => {\n  a();\n});\ntwo(() => {\n  b();\n});\n"
        after = "one(() => {\n  a();\n});\ntwo(() => {\n  b();\n  c();\n});\n"
        self.assertEqual({6}, self.lines(before, after, "app.js"))

    def test_a_change_within_a_line_marks_that_line(self):
        self.assertEqual({2}, self.lines("x = 1\ncall(timeout=30)\ny = 2\n",
                                         "x = 1\ncall(timeout=60)\ny = 2\n"))
        self.assertEqual({1}, self.lines("value = compute(a)\n", "value = compute(a, b)\n"))

    def test_two_changes_apart_stay_two_whatever_the_config_joins(self):
        """`diff.interHunkContext` joins hunks across the lines between them, which this edit did
        not write (#468 review)."""
        git(["config", "diff.interHunkContext", "5"], self.repo)
        self.assertEqual({1, 5}, self.lines("a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n",
                                            "a = 0\nb = 2\nc = 3\nd = 4\ne = 0\n"))

    def test_a_deletion_alone_marks_nothing(self):
        self.assertEqual(set(), self.lines("a = 1\nb = 2\nc = 3\n", "a = 1\nc = 3\n"))

    def test_a_new_file_is_every_line(self):
        self.assertIsNone(editcheck.lines_written(self.ctx(), self.write("new.py", "a = 1\n")))

    def test_a_branch_with_no_commit_is_every_line(self):
        git(["checkout", "-q", "--orphan", "fresh"], self.repo)
        path = self.write("app.py", "a = 1\n")
        git(["add", "app.py"], self.repo)
        self.assertIsNone(editcheck.lines_written(self.ctx(), path))
