"""A word that cannot be a path names no file, and asking about it never raises (#452).

`pre-tool` crashed on 2.26.0 with `OSError: [Errno 36] File name too long` at `vouch.py:257`: a word
of a shell line, past the 255 bytes a file name may hold, was asked `Path.is_dir()`. Before
Python 3.14 `Path.is_file`, `is_dir`, `exists` and `is_symlink` raise for such a name, where
`os.path`'s answer False; `resolve` raises ValueError on a NUL byte everywhere. A gate fails
closed, so the call was refused and a defect filed for nothing the session did wrong.

So every such question goes through `hostos`, which answers "no such file" for a name no file
can have, and `tests/test_hostos.py` fails on the raw method anywhere else under `plugin/`. The
gates are driven here with the words that raised: five thousand characters, one component past
255 bytes, and a NUL byte in a tool's path.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from helpers import RepoCase

from claude_bestpractice import hookio, hostos, vouch

LONG = "a" * 5000
# One component past what a file name may hold, inside a path that is short as a whole.
LONG_PART = "src/" + "b" * 300 + "/x.py"
NUL = "src/a\x00b.py"
WORDS = (LONG, LONG_PART, NUL)


class TestAWordIsAskedWithoutRaising(unittest.TestCase):
    def test_no_question_about_a_word_raises(self):
        for word in WORDS:
            for absolute in (word, "/tmp/" + word):
                with self.subTest(word=absolute[:30]):
                    self.assertFalse(hostos.is_file(absolute))
                    self.assertFalse(hostos.is_dir(Path(absolute)))
                    self.assertFalse(hostos.exists(absolute))
                    self.assertFalse(hostos.is_symlink(absolute))
                    self.assertIsInstance(hostos.resolve(Path(absolute)), Path)

    def test_a_word_no_file_can_be_named_is_known(self):
        for word in ("a" + chr(0) + "b", "echo" + chr(0xD800)):
            with self.subTest(word=repr(word)):
                self.assertFalse(hostos.nameable(word))
        self.assertTrue(hostos.nameable(LONG))
        self.assertTrue(hostos.nameable("caf" + chr(0xDCE9)))  # a byte the filesystem gave back

    def test_a_real_file_is_still_answered(self):
        here = Path(__file__)
        self.assertTrue(hostos.is_file(here))
        self.assertTrue(hostos.is_dir(here.parent))
        self.assertTrue(hostos.exists(here))
        self.assertEqual(here.resolve(), hostos.resolve(here))

    def test_vouch_reads_a_long_word_as_a_path_it_cannot_place(self):
        """The line #452 was filed from: a reader's argument, read by `_reaches_what_git_ignores`."""
        here = Path(__file__).resolve().parent.parent
        from claude_bestpractice.gitctx import resolve

        ctx = resolve(here)
        for line in (f"ls {LONG}", f"grep -r x {LONG_PART}", f"cat {LONG}/*", f"tree {LONG}"):
            with self.subTest(line=line[:30]):
                vouch.for_bash(ctx, line, ["python3", "-m", "pytest"], here,
                               require_worktree=False, protect_trunk=False)

    def test_the_tree_a_word_would_be_in_is_none(self):
        for word in WORDS:
            with self.subTest(word=word[:30]):
                self.assertEqual("", hookio._tree_holding("/tmp/" + word))


class TestAGateTakesAWordThatIsNoPath(RepoCase):
    """Each gate a tool's path or a shell word reaches, handed the words that raised."""

    def assert_judged(self, gate: str, event: dict) -> None:
        proc = self.run_hook(gate, event)
        said = (proc.stdout or "") + (proc.stderr or "")
        self.assertNotIn("Traceback", said)
        self.assertNotIn("crashed", said)
        self.assertNotIn("File name too long", said)
        self.assertNotIn("null byte", said)

    def test_pre_tool(self):
        lines = ("cat {w}", "ls -la {w}", "grep -rn x {w}", "git add {w}", "git diff -- {w}",
                 "python3 -m pytest {w}", "python3 -m pytest --basetemp={w}", "cd {w} && ls",
                 "echo hi > {w}", "cp {w} b", "rm -f {w}", "tee {w} < /dev/null", "head {w}/*")
        for word in (LONG, LONG_PART):
            for line in lines:
                with self.subTest(line=line, word=word[:20]):
                    self.assert_judged("pre-tool", {
                        "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                        "tool_input": {"command": line.format(w=word)}})
        for word in WORDS:
            for tool, field in (("Write", "file_path"), ("Edit", "file_path"),
                                ("NotebookEdit", "notebook_path")):
                for path in (word, str(self.repo / word)):
                    with self.subTest(tool=tool, path=path[:30]):
                        self.assert_judged("pre-tool", {
                            "session_id": "s1", "hook_event_name": "PreToolUse",
                            "tool_name": tool, "tool_input": {
                                field: path, "content": "x", "old_string": "a",
                                "new_string": "b", "new_source": "x"}})

    def test_pr_opened(self):
        for word in WORDS:
            for tool, tool_input in (("Write", {"file_path": str(self.repo / word), "content": "x"}),
                                     ("Bash", {"command": f"cat {word}"})):
                with self.subTest(tool=tool, word=word[:20]):
                    self.assert_judged("pr-opened", {
                        "session_id": "s1", "hook_event_name": "PostToolUse", "tool_name": tool,
                        "tool_input": tool_input, "tool_response": {}})


if __name__ == "__main__":
    unittest.main()
