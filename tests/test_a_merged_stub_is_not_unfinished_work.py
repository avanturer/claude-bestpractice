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


class TestAMarkerInAStringIsData(unittest.TestCase):
    """The 04.12 refusal: "not-implemented" on a line where a test writes
    `'def f():\\n    raise NotImplementedError\\n'` into a fixture file. In a .py file a marker
    inside a string token is data; Python's tokenizer says which it is."""

    @staticmethod
    def found(source: str) -> set[tuple[str, int]]:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "a.py").write_text(source, encoding="utf-8")
            return {(f.kind, f.line) for f in discipline.scan(Path(folder), ["a.py"])}

    def test_the_incident_a_fixture_written_from_a_string(self):
        source = (
            "def test_it(tmp):\n"
            "    (tmp / 'x.py').write_text('def f():\\n    raise NotImplementedError\\n',\n"
            '                              encoding="utf-8")\n'
        )
        self.assertEqual(set(), self.found(source))

    def test_triple_quoted_and_f_strings_are_data_too(self):
        source = (
            'FIXTURE = """\n'
            "def f():\n"
            "    raise NotImplementedError\n"
            '"""\n'
            "NAME = 'f'\n"
            "OTHER = f\"def {NAME}():\\n    raise NotImplementedError\"\n"
            "SAID = '# TODO: in a string'  # a comment that names nobody's work\n"
        )
        self.assertEqual(set(), self.found(source))

    def test_a_raise_in_code_is_still_unfinished(self):
        source = (
            "def f():\n"
            "    raise NotImplementedError\n\n\n"
            "def g():\n"
            "    raise NotImplementedError('later')  # TODO\n"
        )
        self.assertEqual({("not-implemented", 2), ("not-implemented", 6), ("bare-todo", 6)},
                         self.found(source))

    def test_a_file_that_does_not_tokenize_is_read_as_text(self):
        source = "x = '''\nraise NotImplementedError\n"
        self.assertEqual({("not-implemented", 2)}, self.found(source))


if __name__ == "__main__":
    unittest.main()
