"""A reviewer's verdict names the diff of the tree it read, not the session's (card 0168, #495).

A session standing in its tree s2 (branch feat/32-cards, its own pull request open) sent three
`independent-reviewer`s to read three other trees of the same clone, each prompt naming its tree.
Claude Code started each in the session's tree, and SubagentStart is handed no prompt, so each
brief measured s2: "The current diff of this tree: `dafd6394`". All three ended "VERDICT: 2
blocking on dafd6394", every verdict was filed under feat/32-cards, and its merge was refused for
findings about packages its diff does not hold. A fourth saw the id was not its tree's and wrote
a commit range instead, which counts for nothing; and `claude-bp diff-id`, run in the tree a
reviewer reads, prints an id no brief handed out, so a verdict naming it counted for nothing too.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from helpers import BIN, REPO_ROOT, git
from test_a_merge_is_judged_by_its_diff import REVIEWER
from test_a_review_counts_by_the_diff_it_names import BIG, ReviewCase

from claude_bestpractice import mergecheck, pullrequest
from claude_bestpractice.gitctx import resolve

# The other package: past the short path, so its own merge needs a review of its own diff.
OTHER = "".join(f"other_{n} = {n}\n" for n in range(120))
FINDINGS = "1. src/other.py:3 divides by zero on an empty cart.\n2. src/other.py:9 leaks the handle."


class TwoTreesCase(ReviewCase):
    """The session's tree (`self.repo`, `feat/x`, its pull request open, past the short path)
    and a second tree of the same clone, `feat/b`, where another package was built."""

    def other_tree(self) -> Path:
        tree = self.tmp / "tree-b"
        git(["worktree", "add", "-q", "-b", "feat/b", str(tree), "main"], self.repo)
        (tree / "src").mkdir(parents=True, exist_ok=True)
        (tree / "src" / "other.py").write_text(OTHER)
        git(["add", "-A"], tree)
        git(["commit", "-qm", "package B"], tree)
        return tree

    def diff_id_in(self, tree: Path) -> str:
        """`claude-bp diff-id` as a reviewer runs it in the tree its task names."""
        said = subprocess.run([sys.executable, str(BIN / "claude-bp"), "diff-id"], cwd=tree,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(0, said.returncode, said.stderr)
        return said.stdout.strip()

    def replied(self, agent: str, text: str) -> None:
        """Reviewer `agent` came back in the foreground with `text` as written, heard by the
        session's PostToolUse in the session's tree."""
        self.gate("pr-opened", {
            "session_id": "s1", "hook_event_name": "PostToolUse", "tool_name": "Agent",
            "tool_use_id": f"toolu_{agent}", "tool_input": {"subagent_type": REVIEWER},
            "tool_response": {"status": "completed", "agentId": agent, "agentType": REVIEWER,
                              "content": [{"type": "text", "text": text}]}})

    def held_by_a_review(self, tree: Path, branch: str) -> list[str]:
        """What a reviewer's blocking verdict holds of the merge of `branch`, asked in `tree`."""
        ctx = resolve(tree)
        return mergecheck.blocking_review(ctx, mergecheck._record_here(ctx), branch)

    def unreviewed(self, tree: Path, branch: str) -> bool:
        """Does the merge of `branch`, judged in `tree`, still wait for a review of its diff?"""
        ctx = resolve(tree)
        judged = mergecheck.judge(ctx, mergecheck._record_here(ctx), "main", branch)
        return any(problem.startswith(mergecheck.UNREVIEWED) for problem in judged.problems)

    def sent_to_the_other_tree(self) -> tuple[Path, str]:
        """The incident's start: the session's pull request open and past the short path, a
        second tree with another package, a reviewer started in the session's tree (where Claude
        Code starts it) and sent to the second, where it runs `claude-bp diff-id`. The tree and
        the id it printed."""
        self.ready({"src/big.py": BIG})
        tree = self.other_tree()
        self.brief("a1")
        named = self.diff_id_in(tree)
        self.assertNotEqual(self.diff_id(), named, "precondition: the two trees' diffs differ")
        return tree, named


class TestTheBriefSaysWhoseIdItHands(TwoTreesCase):
    def test_the_brief_names_the_tree_its_diff_id_belongs_to(self):
        """Criterion 1: "this tree" read, to a reviewer sent elsewhere, as the tree it was sent to."""
        self.ready({"src/big.py": BIG})
        brief = self.brief("a1")
        # On the line that hands the id: the brief names the tree's repository elsewhere already,
        # in the path of the founder's words (under the clone's .git), which says nothing of whose
        # id this is.
        handing = next((line for line in brief.splitlines() if f"`{self.diff_id()}`" in line), "")
        self.assertTrue(handing, brief)
        self.assertIn(str(self.ctx().worktree_root), handing)

    def test_the_brief_says_where_another_trees_id_comes_from(self):
        """Criterion 1: a reviewer sent to another tree is told the command that prints its id."""
        self.ready({"src/big.py": BIG})
        self.assertIn("claude-bp diff-id", self.brief("a1"))

    def test_the_reviewers_definition_says_where_another_trees_id_comes_from(self):
        """Criterion 1: the definition's Output says the same as the brief, so neither contradicts
        the other."""
        text = (REPO_ROOT / "plugin" / "agents" / "independent-reviewer.md").read_text(encoding="utf-8")
        self.assertIn("claude-bp diff-id", text)


class TestAVerdictIsFiledUnderTheTreeItRead(TwoTreesCase):
    def test_a_blocking_verdict_on_the_other_tree_holds_that_tree_and_not_the_sessions(self):
        """Criteria 2 and 3: the issue's sequence, the reviewer naming the id of the tree it read."""
        tree, named = self.sent_to_the_other_tree()
        self.replied("a1", f"{FINDINGS}\nVERDICT: 2 blocking on {named}, 1 worth fixing")
        held = self.held_by_a_review(tree, "feat/b")
        self.assertTrue(held, "the verdict on the other tree's diff was not counted for its merge")
        self.assertIn(f"({named})", held[0])
        self.assertNotIn(pullrequest.REVIEW_BLOCKING, self.refused())

    def test_a_clean_verdict_on_the_other_tree_clears_that_tree_only(self):
        """Criteria 2 and 3: the other tree's merge counts it; the session's still waits for its own."""
        tree, named = self.sent_to_the_other_tree()
        self.replied("a1", f"Nothing blocks.\nVERDICT: 0 blocking on {named}")
        self.assertFalse(self.unreviewed(tree, "feat/b"),
                         "a clean verdict naming the other tree's diff did not count for its merge")
        self.assertIn(mergecheck.UNREVIEWED, self.refused())

    def test_a_reviewer_spawned_from_a_script_is_heard_under_the_tree_it_read(self):
        """Criterion 2: the incident's reviewers were spawned from a script, so their replies came
        as task notifications, which the Stop and the merge read off the transcript."""
        tree, named = self.sent_to_the_other_tree()
        self.notified("a1", "toolu_script", f"{FINDINGS}\nVERDICT: 2 blocking on {named}")
        self.assertEqual(1, mergecheck.hear_the_reviews(self.ctx(), str(self.transcript)))
        self.assertTrue(self.held_by_a_review(tree, "feat/b"))
        self.assertEqual([], self.held_by_a_review(self.repo, "feat/x"))
