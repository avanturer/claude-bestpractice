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
    # A program the state gate called a plain read, through a door of its own.
    "tree -o .claude/claude-bestpractice/config.json .",
    "rg --pre=rm zz .claude/claude-bestpractice/",
    "git grep --open-files-in-pager=rm x -- .claude/claude-bestpractice",
    "git grep -Orm x -- .claude/claude-bestpractice",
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


from test_one_session_two_trees import MovedSession, resolve  # noqa: E402

from claude_bestpractice import sessions  # noqa: E402


class TestWhatIsStagedIsGitsAnswer(MovedSession):
    """Staging everything was a list of spellings (`-A`, `.`, `-u`, `--all`); `./`, `:/`, `*`,
    `-Av` and `--al` were the whole tree to git and nothing to the list, and `sudo` or `exec` in
    front hid `-A` itself. What a line stages is now `git add --dry-run` with the same words."""

    def test_every_spelling_of_the_whole_tree_is_refused(self):
        other = self.a_sibling(self.tree, "B", paths=["src/app.py"])
        self.assertIsNone(sessions.acquire_lease(resolve(self.tree), other, "src/app.py"))
        self.edit_in_tree()
        for command in ("git add ./", "git add :/", "git add '*'", "git add -Av", "git add --al",
                        "sudo git add -A", "exec git add -A", "git add src"):
            with self.subTest(command=command):
                proc = self.bash(command)
                self.assertEqual("deny", self.hook_decision(proc), proc.stdout)
                self.assertIn("src/app.py", self.hook_reason(proc))

    def test_a_path_named_word_for_word_is_the_sessions_to_add(self):
        other = self.a_sibling(self.tree, "B", paths=["src/app.py"])
        self.assertIsNone(sessions.acquire_lease(resolve(self.tree), other, "src/app.py"))
        self.edit_in_tree()
        proc = self.bash("git add -- src/app.py")
        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)



class TestARemovalIsReadOffItsCommands(unittest.TestCase):
    """`--force` was a pattern over the text and "only removes the tree" a split on `&`: the
    removal's own `2>&1` read as a command sent to the background."""

    def setUp(self) -> None:
        from helpers import gate_module

        self.gate = gate_module("pre-tool")

    def test_alone(self):
        for line, alone in (("git worktree remove /x 2>&1", True),
                            ("cd /m && git worktree remove /x", True),
                            ("git worktree remove /x && rm -rf y", False),
                            ("git worktree remove /x | tail", False),
                            ("git worktree remove /x &", False)):
            with self.subTest(line=line):
                self.assertEqual(alone, self.gate._removal_alone(line))

    def test_forced(self):
        for line, forced in (("git worktree remove -f /x", True),
                             ("git worktree remove /x --force 2>&1", True),
                             ("git worktree remove --forc /x", True),
                             ("git worktree remove /x; echo --force", False),
                             ("echo 'git worktree remove x --force'", False)):
            with self.subTest(line=line):
                self.assertEqual(forced, self.gate._forced_removal(line))


class TestOneWrapperStripper(unittest.TestCase):
    def test_what_runs_behind_what_stands_in_front(self):
        for argv, program in ((["exec", "git", "push"], "git"), (["setsid", "-f", "git"], "git"),
                              (["ionice", "-c3", "git"], "git"), (["ionice", "-c", "3", "git"], "git"),
                              (["sudo", "-u", "me", "git"], "git"), (["timeout", "-s", "KILL", "30", "gh"], "gh"),
                              (["nice", "-n", "5", "gh"], "gh"), (["env", "-i", "X=1", "gh"], "gh"),
                              (["xargs", "-I", "{}", "rm", "{}"], "rm"), (["chrt", "5", "make"], "make")):
            with self.subTest(argv=argv):
                self.assertEqual(program, shellcmd.unwrapped(argv)[0])

    def test_a_merge_behind_what_changes_it_is_one_it_cannot_read(self):
        for line in ("sudo gh pr merge 48", "exec gh pr merge 48", "echo 48 | xargs gh pr merge"):
            with self.subTest(line=line):
                self.assertTrue(shellcmd.hidden(line, "gh", "pr", "merge"))
        self.assertFalse(shellcmd.hidden("timeout 60 gh pr merge 48", "gh", "pr", "merge"))



class TestARepositoryTheSessionDoesNotWorkInIsItsOwn(unittest.TestCase):
    """A commit in a throwaway repository under a scratchpad, and a probe file written there, were
    refused by the commit and credential rules of the project the session was started in
    (decision 0124). The project itself is still judged."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="claude-bestpractice-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = make_repo(self.tmp / "project")
        self.other = self.tmp / "scratch" / "throwaway"
        self.other.mkdir(parents=True)
        git(["init", "-q"], self.other)

    def decision(self, tool: str, tool_input: dict) -> str:
        event = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": tool,
                 "tool_input": tool_input, "cwd": str(self.repo)}
        done = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(event),
                              capture_output=True, text=True, cwd=str(self.repo), timeout=60,
                              env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.repo),
                                   "HOME": str(self.tmp)})
        return json.loads(done.stdout or "{}").get("hookSpecificOutput", {}).get(
            "permissionDecision", "")

    def test_elsewhere_is_not_judged(self):
        # Spelled at run time: the credential scan reads this file's own text too.
        written = "aws_" + "secret_access_key" + " = '" + "x" * 40 + "'\n"
        for tool, given in (("Bash", {"command": f"cd {self.other} && git commit -m wip"}),
                            ("Bash", {"command": f"git -C {self.other} commit -m wip"}),
                            ("Write", {"file_path": str(self.other / "probe.py"), "content": written})):
            with self.subTest(given=given):
                self.assertNotEqual("deny", self.decision(tool, given))

    def test_the_project_still_is(self):
        self.assertEqual("deny", self.decision("Bash", {"command": "git commit -m wip"}))



class TestAGhAliasIsWhatItExpandsTo(unittest.TestCase):
    """\`gh alias set mm "pr merge" && gh mm 12\` and \`gh mm 12\` merged on nobody's word: the merge
    reader read \`mm\` as no subcommand of gh. gh's own table says what an alias runs."""

    def setUp(self) -> None:
        from unittest import mock

        home = Path(tempfile.mkdtemp(prefix="claude-bestpractice-gh-"))
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        (home / "config.yml").write_text("version: 1\naliases:\n    mm: pr merge\n"
                                         "    co: pr checkout\ngit_protocol: https\n")
        patched = mock.patch.dict(os.environ, {"GH_CONFIG_DIR": str(home)})
        patched.start()
        self.addCleanup(patched.stop)

    def test_an_alias_that_merges_is_a_merge(self):
        from claude_bestpractice import pullrequest

        self.assertEqual(12, pullrequest.merge_target("Bash", "gh mm 12", {}))
        self.assertEqual(0, pullrequest.merge_target("Bash", 'gh alias set mm "pr merge"', {}))
        self.assertTrue(pullrequest.merge_line("Bash", 'gh alias set mm "pr merge" && gh mm 12'))
        self.assertIsNone(pullrequest.merge_target("Bash", "gh co 12", {}))


if __name__ == "__main__":
    unittest.main()
