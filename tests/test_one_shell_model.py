"""One model of a shell line, read by every gate (card 0045).

Each line here reached the plugin's state through a reader of the line that was not bash's: a map
from each word's unquoted text back to how it was typed (two words with one unquoted form, the
last one wins), a "shell word" pattern splitting apart from the tokeniser, `$'…'` read as text,
a backslash-newline read before it was removed, a brace reader that padded nothing, a shell's
`-c` line and a document a shell reads judged as words, and a brace reader whose cost was per word.
Each is asked of the real hook, from a linked tree and from the main checkout.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from helpers import git, make_repo

from claude_bestpractice import shellcmd

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "plugin" / "bin" / "pre-tool"
COMMON = '"$(git rev-parse --git-common-dir)"'
BARE = "$(git rev-parse --git-common-dir)"

TAKEN = (
    # Two words with one unquoted form.
    f"rm -rf {COMMON}/{{c,'}}'}}laude-bestpractice; ls {COMMON}/{{c,}}}}laude-bestpractice",
    "rm -rf .claude/{c,'}'}laude-bestpractice/failing-suite.json; "
    "cat .claude/{c,}}laude-bestpractice/failing-suite.json",
    # A substitution standing bare, and a word split where bash does not split it.
    f"rm -rf {BARE}/{{c,'}}'}}laude-bestpractice",
    f"rm -rf {BARE}/{{c,\\}}}}laude-bestpractice",
    f"bash -c \"rm -rf {BARE}/{{c,'}}'}}laude-bestpractice\"",
    # ANSI-C quoting, a quote with escapes of its own.
    f"rm -rf {COMMON}/{{c,$'\\''}}laude-bestpractice",
    "rm -rf .claude/{c,$'\\''}laude-bestpractice/failing-suite.json",
    f"rm -rf {COMMON}/$'\\x63'laude-bestpractice",
    # A backslash-newline, gone before anything is read.
    f"rm -rf {COMMON}/{{b.\\\n.d}}laude-bestpractice",
    f"rm -rf {COMMON}/c\\\nlaude-bestpractice",
    # A shell's -c line and a document a shell reads, judged as lines.
    f"bash -c 'rm -rf {COMMON}/cl{{a,}}ude-bestpractice'",
    f"bash <<'EOF'\nrm -rf {COMMON}/cl{{a,}}ude-bestpractice\nEOF",
)


class _Repository(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="claude-bestpractice-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = make_repo(self.tmp)
        state = self.repo / ".claude" / "claude-bestpractice"
        state.mkdir(parents=True, exist_ok=True)
        (state / "failing-suite.json").write_text("{}")
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "state"], self.repo)
        self.tree = self.repo / ".claude" / "worktrees" / "w"
        git(["worktree", "add", "-q", "-b", "feat/w", str(self.tree)], self.repo)

    def decision(self, command: str, where: Path) -> tuple[str, float]:
        event = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                 "tool_input": {"command": command}, "cwd": str(where)}
        started = time.monotonic()
        done = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(event),
                              capture_output=True, text=True, cwd=str(where), timeout=60,
                              env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.repo),
                                   "HOME": str(self.tmp)})
        said = json.loads(done.stdout or "{}").get("hookSpecificOutput", {})
        return said.get("permissionDecision", ""), time.monotonic() - started


class TestEveryReaderReadsTheLineAsBashDoes(_Repository):
    def test_each_spelling_of_the_state_is_refused_from_both_places(self):
        for command in TAKEN:
            for where in (self.tree, self.repo):
                with self.subTest(command=command, where=where.name):
                    self.assertEqual("deny", self.decision(command, where)[0])

    def test_a_cd_into_the_state_puts_the_rest_inside_it(self):
        command = f'cd "{BARE}/claude-bestpractice" && rm fuse.json'
        for where in (self.tree, self.repo):
            with self.subTest(where=where.name):
                self.assertEqual("deny", self.decision(command, where)[0])

    def test_the_cost_of_a_line_is_bounded_by_the_line(self):
        """Eight words of 1,500 braces took 10.4 s of the hook's 15: the budget is the line's."""
        for word in ("{" * 1500 + "claude", "{" * 1500 + "a,claude}", "{a," * 700 + "claude}"):
            command = "rm -f " + " ".join([word] * 8)
            with self.subTest(word=word[-12:]):
                self.assertLess(self.decision(command, self.repo)[1], 6)


class TestBracesAreBashs(unittest.TestCase):
    def test_what_bash_spells(self):
        for word, spelled in (("{01..03}", ["01", "02", "03"]), ("{-01..1}", ["-01", "000", "001"]),
                              ("{Z..a}", ["Z", "[", "", "]", "^", "_", "\x60", "a"]),
                              ("{,x}", ["x"]),
                              ("x{a,b}{}c,}laude", ["xa{}c,}laude", "xb{}c,}laude"])):
            with self.subTest(word=word):
                self.assertEqual(spelled, shellcmd.brace_expanded(word, unquote=True))


class TestOneReadingOfTheLine(unittest.TestCase):
    def test_a_word_carries_what_it_was_typed_as(self):
        read = shellcmd.parse("rm -rf .git/{c,'}'}x; ls .git/{c,}}x")
        self.assertEqual([".git/{c,'}'}x", ".git/{c,}}x"],
                         [command.words[-1].text for command in read.commands])

    def test_a_line_run_inside_is_a_line(self):
        self.assertEqual(["rm -rf x"], shellcmd.lines_inside("bash -c 'rm -rf x'")[1:])
        self.assertIn("rm -rf y\n", shellcmd.lines_inside("bash <<'EOF'\nrm -rf y\nEOF"))
        self.assertIn("git status", shellcmd.lines_inside('echo "$(git status)"'))


if __name__ == "__main__":
    unittest.main()
