"""Every word the founder gives is read one way, and that way sees a message sent mid-turn (#453).

A message the founder sends while the session works is folded into the running turn beside a tool
result, and no hook hears it (#251). `+merge` was read back from the transcript before a refusal;
the freeze's word (gone since decision 0165) never was, so sent mid-turn it lifted nothing while
a mid-turn `+merge` merged.
The cause was a gate waiting for the word on its own (`config.within_grace` around a read of the
store), beside the founder module's wait that reads the transcript first. Now
`founder.awaited_word` is the one wait, and the words themselves are one list
(`config.APPROVAL_WORDS`) that every reader of them is built from.
"""

from __future__ import annotations

import ast
import re
import tempfile
import time
import unittest
from pathlib import Path

from helpers import REPO_ROOT, a_transcript, queued, stamped, turn

from claude_bestpractice import config, founder, hostos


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
        self.addCleanup(hostos.remove_tree, self.tmp)

    def test_text_beside_a_tool_result_is_not_the_founders(self):
        path = a_transcript(self.tmp / "t.jsonl", {
            "type": "user", "timestamp": stamped(time.time()), "isSidechain": False,
            "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": "ok"},
                {"type": "text", "text": "+merge"}]}})
        self.assertEqual([], founder.said(str(path)))

    def test_a_word_sent_mid_turn_is_the_founders(self):
        path = a_transcript(self.tmp / "t.jsonl", turn("go", time.time() - 9),
                            queued("+migration", time.time()))
        self.assertEqual([{config.APPROVE_MIGRATION: "yes"}],
                         [word.approvals for word in founder.said(str(path))])


class TestNoCommandReadsTheTranscript(unittest.TestCase):
    """The recurrence guard for a command that read the founder's word itself. `claude-bp freeze
    --lift` (gone since decision 0165) found the chat's transcript by `CLAUDE_CONFIG_DIR` and `CLAUDE_CODE_SESSION_ID`, both
    the session's to set, so a transcript the session wrote recorded `+merge` and `+release` as
    the founder's (decision 0155, 0010). A transcript path comes from one place: the hook event the
    harness wrote (`event.transcript_path`), handed down as a parameter named `transcript_path`."""

    def test_nothing_finds_a_transcript_by_the_chats_id(self):
        self.assertFalse(hasattr(founder, "transcript_of"))
        found = [f"{path.relative_to(REPO_ROOT)}:{n}" for path in _python_sources()
                 for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                 if "transcript_of" in line]
        self.assertEqual([], found)

    def test_no_transcript_path_is_made_up(self):
        made = {}
        for path in _python_sources():
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                targets = (node.targets if isinstance(node, ast.Assign) else
                           [node.target] if isinstance(node, (ast.AugAssign, ast.AnnAssign,
                                                              ast.NamedExpr)) else [])
                if any(isinstance(target, ast.Name) and target.id == "transcript_path"
                       for target in targets):
                    made.setdefault(str(path.relative_to(REPO_ROOT)), []).append(node.lineno)
        self.assertEqual({}, made, "a transcript path is the hook event's, never one found")

    def test_every_reader_is_handed_the_events_transcript(self):
        readers = _transcript_readers()
        self.assertIn(("founder", "awaited_word"), readers)
        wrong = {}
        for path in _python_sources():
            module = path.stem if path.suffix == ".py" else ""
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                handed = _transcript_handed(node, module, readers)
                if handed is not None and not _the_events(handed):
                    wrong.setdefault(str(path.relative_to(REPO_ROOT)), []).append(node.lineno)
        self.assertEqual({}, wrong, "hand a reader event.transcript_path or transcript_path")

    def test_a_reader_let_off_returns_no_text(self):
        """Each entry of `NOT_A_FOUNDER_WORD_READER` names a function that exists and returns a
        place and a time, so an entry cannot outlive what made it safe."""
        from claude_bestpractice import hookio

        self.assertEqual(("", 0.0), hookio.last_place(""))
        for module, name in NOT_A_FOUNDER_WORD_READER:
            self.assertEqual("tuple[str, float]",
                             getattr(__import__(f"claude_bestpractice.{module}",
                                                fromlist=[name]), name).__annotations__["return"])

    def test_only_a_hook_gate_names_the_events_transcript(self):
        gates = _hook_gates()
        self.assertIn("pre-tool", gates)
        named = [path.name for path in _python_sources()
                 if path.parent.name == "bin" and path.name not in gates
                 and any(isinstance(node, ast.Attribute) and node.attr == "transcript_path"
                         for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))))]
        self.assertEqual([], named)


def _hook_gates() -> set[str]:
    """The executables Claude Code runs as hooks, and the one a hook runs in its place."""
    hooks = (REPO_ROOT / "plugin" / "hooks" / "hooks.json").read_text(encoding="utf-8")
    gates = set(re.findall(r"/bin/([\w-]+)", hooks))
    return gates | ({"evidence-gate"} if "evidence-gate-after-the-turn" in gates else set())


# Readers of a transcript that never read a founder's word, each with the decision that says why.
# A forged transcript cannot speak for the founder through these: what they return is no text.
NOT_A_FOUNDER_WORD_READER = {
    ("hookio", "last_place"): "decision 0199: returns only a cwd and a time, for where a chat's "
                              "shell is; found by the chat's id, it says nothing the founder said",
}


def _transcript_readers() -> dict[tuple[str, str], int]:
    """(module, function) -> the position of its `transcript_path` parameter, for every function
    of the library that takes one (a class: its constructor's, `self` not counted), but the ones
    `NOT_A_FOUNDER_WORD_READER` names."""
    readers = {}
    for path in sorted((REPO_ROOT / "plugin" / "lib").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = _parameters(node)
            if "transcript_path" in names and (path.stem, node.name) not in NOT_A_FOUNDER_WORD_READER:
                readers[(path.stem, node.name)] = names.index("transcript_path")
    return readers


def _parameters(node: ast.AST) -> list[str]:
    """What a call of `node` is handed, by position: a function's parameters, a class's
    constructor's; `self` not counted. Empty for anything else."""
    if isinstance(node, ast.ClassDef):
        init = [item for item in node.body
                if isinstance(item, ast.FunctionDef) and item.name == "__init__"]
        return _parameters(init[0]) if init else []
    if not isinstance(node, ast.FunctionDef):
        return []
    names = [arg.arg for arg in node.args.args]
    return names[1:] if names[:1] == ["self"] else names


def _transcript_handed(node: ast.AST, module: str,
                       readers: dict[tuple[str, str], int]) -> ast.expr | None:
    """What `node`, a call of a reader, hands it as the transcript; None for no such call or
    none handed."""
    if not isinstance(node, ast.Call):
        return None
    func = node.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        key = (func.value.id, func.attr)
    elif isinstance(func, ast.Name):
        key = (module, func.id)
    else:
        return None
    if key not in readers:
        return None
    for keyword in node.keywords:
        if keyword.arg == "transcript_path":
            return keyword.value
    at = readers[key]
    return node.args[at] if at < len(node.args) else None


def _the_events(handed: ast.expr) -> bool:
    if isinstance(handed, ast.Name):
        return handed.id == "transcript_path"
    if isinstance(handed, ast.Attribute):
        return handed.attr == "transcript_path" and isinstance(handed.value, ast.Name) \
            and handed.value.id == "event"
    return isinstance(handed, ast.Constant) and handed.value == ""


if __name__ == "__main__":
    unittest.main()
