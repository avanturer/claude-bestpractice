"""Every word the founder gives is read one way, and that way sees a message sent mid-turn (#453).

A message the founder sends while the session works is folded into the running turn beside a tool
result, and no hook hears it (#251). `+merge` was read back from the transcript before a refusal;
`+refreeze` never was, so a mid-turn `+refreeze` lifted nothing while a mid-turn `+merge` merged.
The cause was a gate waiting for the word on its own (`config.within_grace` around a read of the
store), beside the founder module's wait that reads the transcript first. Now
`founder.awaited_word` is the one wait, and the words themselves are one list
(`config.APPROVAL_WORDS`) that every reader of them is built from.
"""

from __future__ import annotations

import ast
import re
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from helpers import REPO_ROOT, a_transcript, queued, stamped, turn

from claude_bestpractice import config, founder


def _python_sources() -> list[Path]:
    lib = sorted((REPO_ROOT / "plugin" / "lib").rglob("*.py"))
    bins = [path for path in sorted((REPO_ROOT / "plugin" / "bin").iterdir())
            if path.is_file() and not path.suffix and b"python" in path.read_bytes()[:40]]
    return lib + bins


def _calls_named(tree: ast.AST, name: str) -> list[int]:
    return [node.lineno for node in ast.walk(tree) if isinstance(node, ast.Call) and (
        (isinstance(node.func, ast.Attribute) and node.func.attr == name)
        or (isinstance(node.func, ast.Name) and node.func.id == name))]


class TestOneWaitForTheWord(unittest.TestCase):
    """The recurrence guard: a gate that waits for the founder's word on its own never reads the
    transcript, and a word sent mid-turn is then no word to it."""

    def test_only_the_founder_module_waits_for_the_word(self):
        found = {}
        for path in _python_sources():
            if path.name in ("founder.py", "config.py"):
                continue
            lines = _calls_named(ast.parse(path.read_text(encoding="utf-8")), "within_grace")
            if lines:
                found[str(path.relative_to(REPO_ROOT))] = lines
        self.assertEqual({}, found, "wait for the founder's word with founder.awaited_word")

    def test_no_wait_reads_the_store_alone(self):
        self.assertFalse(hasattr(config, "awaited"), "config.awaited never read the transcript")


class TestTheWordsAreOneList(unittest.TestCase):
    def test_every_word_is_read_back_from_the_transcript(self):
        for word in config.APPROVAL_WORDS:
            with self.subTest(word=word):
                self.assertTrue(founder._A_LITERAL.search(f"+{word}".encode()))
                self.assertTrue(config.approvals_in(f"+{word}"))
                self.assertTrue(config.only_approvals(f"+{word}"))

    def test_no_reader_spells_the_words_again(self):
        spelled = re.compile(r"merge\|release")
        found = [f"{path.relative_to(REPO_ROOT)}:{n}" for path in _python_sources()
                 for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                 if spelled.search(line)]
        self.assertEqual([], found)


class TestAWordBesideAToolsResult(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_text_beside_a_tool_result_is_not_the_founders(self):
        path = a_transcript(self.tmp / "t.jsonl", {
            "type": "user", "timestamp": stamped(time.time()), "isSidechain": False,
            "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": "ok"},
                {"type": "text", "text": "+merge"}]}})
        self.assertEqual([], founder.said(str(path)))

    def test_a_word_sent_mid_turn_is_the_founders(self):
        path = a_transcript(self.tmp / "t.jsonl", turn("go", time.time() - 9),
                            queued("+refreeze", time.time()))
        self.assertEqual([{config.APPROVE_REFREEZE: "yes"}],
                         [word.approvals for word in founder.said(str(path))])


class TestACommandFindsItsChatsTranscript(unittest.TestCase):
    """`claude-bp freeze --lift` runs with no hook event to name the transcript: the chat's id does."""

    def test_the_transcript_is_found_by_the_chats_id(self):
        chat = "c0ffee00-0000-4000-8000-0000000000ab"
        where = Path.home() / ".claude" / "projects" / "-somewhere"
        where.mkdir(parents=True, exist_ok=True)
        own = a_transcript(where / f"{chat}.jsonl", turn("go", time.time()))
        (where / chat / "subagents").mkdir(parents=True, exist_ok=True)
        a_transcript(where / chat / "subagents" / "agent-1.jsonl", turn("go", time.time()))
        self.addCleanup(shutil.rmtree, where, ignore_errors=True)
        self.assertEqual(str(own), founder.transcript_of(chat))
        self.assertEqual("", founder.transcript_of(""))
        self.assertEqual("", founder.transcript_of("no-such-chat"))


if __name__ == "__main__":
    unittest.main()
