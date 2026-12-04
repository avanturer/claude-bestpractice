"""Card 0134: the Stop's unfinished-work check judges what the session wrote, nothing else.

On 04.12 the Stop refused six turns with "empty-function — before_the_rules() has no body" on a
test file another card's planner wrote, which came into the session's tree by `git merge`; the
method is a hook with only a docstring that a subclass in the same file overrides. Two causes:

- what a merge or a cherry-pick brought (`gitctx.brought_in`, card 0133) was taken out of the
  files the Stop puts on a card, but not out of the files it scans for unfinished work;
- a method a class in the same module overrides is a hook by design, and an empty body is its
  default, as a `Protocol`'s methods are its interface (#258). The same kind of method blocked
  a finish four times before (`exists()`).
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from claude_bestpractice import discipline

from test_what_a_merge_brings_is_not_what_the_session_wrote import MergeCase

from helpers import git

MERGED_STUB = "src/merged.py"


class TestAMergedStubIsNotTheSessions(MergeCase):
    """A branch `fix/d`, cut from the trunk, carries a function that is only `pass`."""

    def setUp(self) -> None:
        super().setUp()
        git(["switch", "-q", "-c", "fix/d", "main"], self.repo)
        self.write(MERGED_STUB, "def theirs():\n    pass\n")
        self.commit("fix/d: somebody else's stub")
        git(["switch", "-q", "release/v1"], self.repo)

    def merged(self) -> None:
        self.in_the_session("git", "merge", "--no-ff", "-q", "-m", "merge fix/d", "fix/d")

    def test_a_stub_a_merge_brought_is_not_unfinished_work(self):
        self.merged()
        stderr = self.finished().stderr
        self.assertNotIn("Unfinished work", stderr)
        self.assertNotIn("theirs()", stderr)

    def test_a_stub_the_session_writes_after_the_merge_still_is(self):
        self.merged()
        self.write("src/mine.py", "def mine():\n    pass\n")
        proc = self.finished()
        self.assertIn("Unfinished work", proc.stderr)
        self.assertIn("mine()", proc.stderr)
        self.assertNotIn("theirs()", proc.stderr)


class TestAnOverriddenHookIsNotAStub(unittest.TestCase):
    @staticmethod
    def kinds(source: str) -> set[tuple[str, str]]:
        return {(f.kind, f.text) for f in discipline.python_stubs(source, "a.py")}

    def test_the_incident_a_docstring_hook_a_subclass_overrides(self):
        source = (
            "class ExcludeCase:\n"
            "    def before_the_rules(self) -> None:\n"
            '        """What the repository holds before its rules were written."""\n\n\n'
            "class WithAnIgnoredFile(ExcludeCase):\n"
            "    def before_the_rules(self) -> None:\n"
            "        self.ignored = True\n"
        )
        self.assertEqual(set(), self.kinds(source))

    def test_a_pass_hook_overridden_further_down_the_line_is_not_a_stub(self):
        source = (
            "import unittest\n\n\n"
            "class Base(unittest.TestCase):\n"
            "    def extra(self):\n"
            "        pass\n\n\n"
            "class Middle(Base):\n"
            "    pass\n\n\n"
            "class Leaf(Middle):\n"
            "    def extra(self):\n"
            "        return 1\n"
        )
        self.assertEqual(set(), self.kinds(source))

    def test_a_method_no_class_overrides_is_still_unfinished(self):
        source = (
            "class Base:\n"
            "    def hook(self):\n"
            '        """Nothing yet."""\n\n'
            "    def other(self):\n"
            "        pass\n\n\n"
            "class Child(Base):\n"
            "    def hook(self):\n"
            "        return 1\n\n\n"
            "class Unrelated:\n"
            "    def other(self):\n"
            "        return 2\n"
        )
        self.assertEqual({("stub", "other() is `pass`")}, self.kinds(source))

    def test_the_overriding_method_itself_is_still_checked(self):
        source = (
            "class Base:\n"
            "    def hook(self):\n"
            "        return 0\n\n\n"
            "class Child(Base):\n"
            "    def hook(self):\n"
            "        pass\n"
        )
        self.assertEqual({("stub", "hook() is `pass`")}, self.kinds(source))


class TestAPlaceholderReturnIsUnfinished(unittest.TestCase):
    """An empty literal returned under a comment that calls it a placeholder is unfinished work.
    Pinned after a tokenizer-based reading of Python lines stopped matching all four empty
    literals while `return None` still matched (card 0134, reverted)."""

    def test_each_empty_literal_returned_as_a_placeholder_is_flagged(self):
        for returned in ("{}", "[]", '""', "''"):
            for said in ("placeholder", "stub", "for now"):
                with self.subTest(returned=returned, said=said), \
                        tempfile.TemporaryDirectory() as folder:
                    (Path(folder) / "a.py").write_text(
                        f"def f():\n    return {returned}  # {said}\n", encoding="utf-8")
                    found = {(f.kind, f.line) for f in discipline.scan(Path(folder), ["a.py"])}
                    self.assertIn(("placeholder-return", 2), found)


if __name__ == "__main__":
    unittest.main()
