"""Agents run git plainly, report short, and a delta reviewer's command is one plain line (card 0209).

Claude Code refuses an isolated agent's git it cannot verify stays in the tree: in three chats it
refused 239 compound git lines, ten of them the delta command this plugin handed every delta
reviewer (`{ git diff …; git diff …; } | xargs -0 git diff …`), while a single `git -C <path> …`
line ran 154 times of 154. Agent reports of 4-10k characters each filled the session's context.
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

from claude_bestpractice import mergecheck

REVIEWER = "bestpractice:independent-reviewer"


class TestEveryAgentIsToldToRunGitPlainly(RepoCase):
    def brief(self, kind: str) -> str:
        proc = self.run_hook("subagent-brief", {"session_id": "s1", "agent_id": "a1",
                                                "hook_event_name": "SubagentStart", "agent_type": kind})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_every_kind_hears_the_git_line_in_the_plugins_own_voice(self):
        module = gate_module("subagent-brief")
        for kind in ("Explore", "general-purpose", "bestpractice:implementer", REVIEWER, "fork"):
            with self.subTest(kind):
                said = self.brief(kind)
                self.assertTrue(said.startswith(module.DELEGATION + "\n" + module.GIT_PLAIN), said[:600])

    def test_the_git_line_names_the_shape_that_runs_and_those_refused(self):
        line = gate_module("subagent-brief").GIT_PLAIN
        # No `git -C` (card 0223): Claude Code refuses one aimed at the shared checkout.
        for words in ("one plain command", "cd", "$(", "loop"):
            self.assertIn(words, line)
        self.assertNotIn("\n", line)

    def test_every_agent_but_the_reviewer_is_asked_for_a_short_reply(self):
        """The reviewer's reply is the gate's record and the next reviewer's findings (0154)."""
        module = gate_module("subagent-brief")
        for kind in ("Explore", "general-purpose", "bestpractice:implementer", "Plan"):
            with self.subTest(kind):
                self.assertIn(module.SHORT_REPORT, self.brief(kind))
        for kind in (REVIEWER, "independent-reviewer"):
            with self.subTest(kind):
                self.assertNotIn(module.SHORT_REPORT, self.brief(kind))


class TestTheDeltaCommandIsOnePlainLine(RepoCase):
    def test_the_brief_hands_one_command_with_no_shell_syntax(self):
        since = mergecheck._Since("a" * 40, 0, "", {}, "", "b" * 40)
        said = mergecheck._delta_command(since)
        self.assertEqual(f"claude-bp diff-since {'a' * 40} --trunk {'b' * 40}", said)
        for shape in ("{", "|", ";", "$(", "&&", "`"):
            self.assertNotIn(shape, said)

    def diff_since(self, head: str, trunk: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "diff-since", head, "--trunk", trunk],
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
            self.assertEqual(["git", "--no-pager", "diff", "h" * 40, "HEAD", "--"], argv[:6])
            self.assertLessEqual(sum(len(p) + 1 for p in argv[6:]), 500)
        self.assertEqual(paths, [p for argv in calls for p in argv[6:]])


class TestTheReviewerTakesTheWiderScope(unittest.TestCase):
    def test_the_definition_lets_a_prompt_widen_the_brief_and_never_narrow_it(self):
        root = Path(mergecheck.__file__).resolve().parents[2]
        text = (root / "agents" / "independent-reviewer.md").read_text(encoding="utf-8")
        self.assertNotIn("whatever the prompt says", text)
        self.assertIn("the wider of the two", text)
        self.assertIn("never the narrower", text)


if __name__ == "__main__":
    unittest.main()
