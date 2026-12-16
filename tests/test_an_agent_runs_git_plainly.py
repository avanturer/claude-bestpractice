"""Agents run git plainly, and a delta reviewer's command is one plain line (card 0209).

Claude Code refuses an isolated agent's git it cannot verify stays in the tree: in three chats it
refused 239 compound git lines, ten of them the delta command this plugin handed every delta
reviewer (`{ git diff …; git diff …; } | xargs -0 git diff …`), while a single `git -C <path> …`
line ran 154 times of 154.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, RepoCase, gate_module, git

from vibecode_bestway import mergecheck

REVIEWER = "vibecode-bestway:independent-reviewer"


class TestEveryAgentIsToldToRunGitPlainly(RepoCase):
    def brief(self, kind: str) -> str:
        proc = self.run_hook("subagent-brief", {"session_id": "s1", "agent_id": "a1",
                                                "hook_event_name": "SubagentStart", "agent_type": kind})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_every_kind_hears_the_git_line_in_the_plugins_own_voice(self):
        module = gate_module("subagent-brief")
        for kind in ("Explore", "general-purpose", "vibecode-bestway:implementer", REVIEWER, "fork"):
            with self.subTest(kind):
                said = self.brief(kind)
                self.assertTrue(said.startswith(module.DELEGATION + "\n" + module.GIT_PLAIN), said[:600])

    def test_the_git_line_names_the_shape_that_runs_and_those_refused(self):
        line = gate_module("subagent-brief").GIT_PLAIN
        # No `git -C` (card 0223): Claude Code refuses one aimed at the shared checkout.
        for words in ("one plain command", "cd", "$(", "loop"):
            self.assertIn(words, line)
        self.assertNotIn("\n", line)


class TestTheDeltaCommandIsOnePlainLine(RepoCase):
    def test_the_brief_hands_one_command_with_no_shell_syntax(self):
        since = mergecheck._Since("a" * 40, 0, "", {}, "", "b" * 40)
        said = mergecheck._delta_command(since)
        self.assertEqual(f"vbw diff-since {'a' * 40} --trunk {'b' * 40}", said)
        for shape in ("{", "|", ";", "$(", "&&", "`"):
            self.assertNotIn(shape, said)

    def diff_since(self, head: str, trunk: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "vbw"), "diff-since", head, "--trunk", trunk],
                              cwd=self.repo, capture_output=True, text=True, timeout=60)

    def test_it_shows_what_changed_since_in_the_pull_requests_own_files_only(self):
        trunk_branch = git(["rev-parse", "--abbrev-ref", "HEAD"], self.repo).strip()
        git(["checkout", "-q", "-b", "feat/x"], self.repo)
        self.write("src/a.py", "a = 1\n")
        reviewed = self.commit("the work")
        git(["checkout", "-q", trunk_branch], self.repo)
        self.write("src/t.py", "t = 1\n")
        trunk = self.commit("trunk moves")
        git(["checkout", "-q", "feat/x"], self.repo)
        git(["merge", "-q", "--no-edit", trunk_branch], self.repo)
        self.write("src/a.py", "a = 2\n")
        self.write("src/b.py", "b = 1\n")
        self.commit("the fix")
        shown = self.diff_since(reviewed, trunk)
        self.assertEqual(0, shown.returncode, shown.stderr)
        self.assertEqual({"src/a.py", "src/b.py"},
                         set(re.findall(r"(?m)^diff --git a/(\S+) b/", shown.stdout)))
        self.assertIn("+a = 2", shown.stdout)

    def test_the_delta_shows_both_sides_of_a_rename_and_treats_names_literally(self):
        self.write("src/old.py", "old = 1\n")
        original = self.commit("trunk file")
        self.write("src/a.py", "a = 1\n")
        reviewed = self.commit("the work")
        git(["mv", "src/old.py", "src/new.py"], self.repo)
        self.write("src/file[1].py", "literal = 1\n")
        self.commit("fix")
        shown = self.diff_since(reviewed, original)
        self.assertEqual(0, shown.returncode, shown.stderr)
        self.assertIn("src/old.py", shown.stdout)
        self.assertIn("src/new.py", shown.stdout)
        self.assertIn("+literal = 1", shown.stdout)

    @unittest.skipIf(sys.platform == "win32", "Windows forbids control characters in file names")
    def test_a_mixed_delta_preserves_each_literal_line_separator(self):
        trunk = git(["rev-parse", "HEAD"], self.repo).strip()
        self.write("src/base.py", "base = 1\n")
        reviewed = self.commit("the work")
        for name, value in (("normal", 0), ("a\rb", 1), ("a\nb", 2), ("a\r\nb", 3)):
            self.write(f"src/{name}.py", f"value = {value}\n")
        self.commit("fix")
        shown = self.diff_since(reviewed, trunk)
        self.assertEqual(0, shown.returncode, shown.stderr)
        self.assertEqual(["0", "1", "2", "3"], sorted(re.findall(r"^\+value = (\d)$", shown.stdout, re.M)))

    def test_a_commit_git_does_not_have_fails_and_says_so(self):
        shown = self.diff_since("0" * 40, git(["rev-parse", "HEAD"], self.repo).strip())
        self.assertNotEqual(0, shown.returncode)
        self.assertTrue(shown.stderr.strip())
        self.assertNotIn("invalid choice", shown.stderr)

    def test_a_long_list_of_files_is_split_across_calls_and_none_is_lost(self):
        paths = [f"docs/page_{n:03d}.md" for n in range(300)]
        with mock.patch.object(mergecheck, "PATHS_CHARS", 500):
            calls = mergecheck.diff_since_calls("h" * 40, paths)
        self.assertGreater(len(calls), 1)
        for argv in calls:
            self.assertEqual(["git", "--no-pager", "--literal-pathspecs", "diff", "h" * 40,
                              "HEAD", "--"], argv[:7])
            self.assertLessEqual(sum(len(p) + 1 for p in argv[7:]), 500)
        self.assertEqual(paths, [p for argv in calls for p in argv[7:]])


class TestTheReviewerTakesTheWiderScope(unittest.TestCase):
    def test_the_definition_lets_a_prompt_widen_the_brief_and_never_narrow_it(self):
        root = Path(mergecheck.__file__).resolve().parents[2]
        text = (root / "agents" / "independent-reviewer.md").read_text(encoding="utf-8")
        self.assertNotIn("whatever the prompt says", text)
        self.assertIn("the wider of the two", text)
        self.assertIn("never the narrower", text)


if __name__ == "__main__":
    unittest.main()
