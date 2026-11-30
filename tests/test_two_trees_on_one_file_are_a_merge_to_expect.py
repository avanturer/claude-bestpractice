"""Two trees on one file are a merge to expect, and every surface says so.

An end-to-end checkup ran two sessions in two trees of one clone on the same file. The board
had told each that "files they hold are refused to every other session", which is true only in
one tree (a lease is keyed by its tree, `sessions.lease_key`, #163): the second wrote the file
unrefused. Both pull requests were then shown as "ready to merge", and merging both conflicts.
Nothing was wrong to allow; what was wrong was what the board, `claude-bp status` and the
hand-off said.
"""

from __future__ import annotations

import subprocess
import sys
import time

from helpers import BIN, RepoCase, git

from claude_bestpractice import board, evidence, pullrequest

LINES = "".join(f"line {n}\n" for n in range(1, 11))


def changed(text: str, line: int, to: str) -> str:
    rows = text.splitlines(keepends=True)
    rows[line - 1] = f"{to}\n"
    return "".join(rows)


class TreesCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("src/slug.py", LINES)
        self.write("src/other.py", LINES)
        self.commit("the file both trees will change")

    def branch(self, name: str, rel: str, line: int, to: str) -> None:
        """`name`, off main, with one line of `rel` changed and committed, left unchecked-out."""
        tree = self.tmp / name.replace("/", "-")
        git(["worktree", "add", "-q", "-b", name, str(tree), "main"], self.repo)
        target = tree / rel
        target.write_text(changed(target.read_text(), line, to))
        git(["commit", "-qam", f"{name} changes {rel}"], tree)


class TestTheBoardSaysWhereAHeldFileIsRefused(TreesCase):
    def test_the_header_does_not_promise_a_refusal_across_trees(self):
        sibling = self.session_record("s2")
        said = "\n".join(board._sessions_block(self.ctx(), [sibling], {}, time.time()))
        self.assertNotIn("refused to every other session", said)
        self.assertIn("same tree", said)
        self.assertIn("merge", said)


class TestAnotherOpenPullRequestOnTheSameLinesIsNamed(TreesCase):
    def setUp(self) -> None:
        super().setUp()
        self.branch("feat/a", "src/slug.py", 2, "slug from a")
        self.branch("feat/b", "src/slug.py", 2, "slug from b")
        self.branch("feat/c", "src/other.py", 2, "other from c")
        self.branch("feat/d", "src/slug.py", 9, "far from a")
        ctx = self.ctx()
        for number, name in enumerate(("feat/a", "feat/b", "feat/c", "feat/d"), start=1):
            pullrequest.opened(ctx, name, "main", f"s{number}", number=number)

    def test_the_pull_request_whose_merge_conflicts_is_named_with_the_file(self):
        said = pullrequest.collisions(self.ctx(), "feat/a")
        self.assertEqual(1, len(said), said)
        self.assertIn("#2", said[0])
        self.assertIn("src/slug.py", said[0])

    def test_other_files_and_lines_git_merges_cleanly_are_not_named(self):
        said = " ".join(pullrequest.collisions(self.ctx(), "feat/a"))
        self.assertNotIn("#3", said)
        self.assertNotIn("#4", said)
        self.assertEqual([], pullrequest.collisions(self.ctx(), "feat/c"))

    def test_status_says_it_beside_both_pull_requests(self):
        status = subprocess.run([sys.executable, str(BIN / "claude-bp"), "status"],
                                cwd=str(self.repo), capture_output=True, text=True, timeout=120)
        out = status.stdout
        self.assertIn("PULL REQUESTS", out, status.stderr)
        self.assertIn("conflict", out)
        rows = [line for line in out.splitlines() if "conflict" in line]
        self.assertTrue(any("#2" in line for line in rows), rows)
        self.assertTrue(any("#1" in line for line in rows), rows)


class TestTheHandOffNamesIt(TreesCase):
    def test_the_stop_that_hands_a_pull_request_off_names_the_one_it_conflicts_with(self):
        self.branch("feat/y", "src/slug.py", 2, "slug from y")
        git(["checkout", "-q", "-b", "feat/x"], self.repo)
        self.write("src/slug.py", changed(LINES, 2, "slug from x"))
        self.commit("the work")
        evidence.record_green(self.ctx(), ["pytest"])
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        tool_input = {"owner": "o", "repo": "r", "title": "t", "head": "feat/x", "base": "main"}
        for hook, extra in (("pre-tool", {"hook_event_name": "PreToolUse"}),
                            ("pr-opened", {"hook_event_name": "PostToolUse", "tool_response":
                                           {"url": "https://github.com/o/r/pull/48"}})):
            self.run_hook(hook, {"session_id": "s1", "tool_name": "mcp__github__create_pull_request",
                                 "tool_input": tool_input, **extra})
        pullrequest.opened(self.ctx(), "feat/y", "main", "s2", number=49)

        proc = self.run_hook("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                               "stop_hook_active": False})
        self.assertIn("pull request #48", proc.stderr)
        self.assertIn("#49", proc.stderr)
        self.assertIn("src/slug.py", proc.stderr)
