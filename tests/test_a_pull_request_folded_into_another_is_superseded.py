"""A pull request whose work another open one already carries is shown superseded (card 0173).

Issue #501: a session folded #58, #63 and #73 into #77 and said so, and `claude-bp status`,
the founder's status line and every board went on listing all four as ready to merge, with the
founder's `+merge` on record for them. Nothing compared one open pull request's head with
another's: `pullrequest.outstanding` is every open record, and each surface calls one with no
blockers ready. A pull request whose head commit another open, non-draft pull request into the
same base contains is superseded by it, and is shown so, with the command that closes it.

What the reading must leave alone stands beside a fold in the same board, so each of those tests
fails until the fold is read and then holds the line: a stack's lower pull request (decision
0109), one carried into another base, one a draft carries (decision 0024), two that diverged.
"""

from __future__ import annotations

import re
import subprocess
import sys
import time

from helpers import BIN, RepoCase, add_origin, git

from claude_bestpractice import board, pullrequest

class FoldedCase(RepoCase):
    """A clone with an `origin`, where each pull request's branch is pushed, as `_tip` reads it."""

    def setUp(self) -> None:
        super().setUp()
        add_origin(self.repo, self.tmp)

    def branch(self, name: str, base: str = "main") -> str:
        """`name` cut from `base` with one commit of its own, pushed. Its tip."""
        git(["checkout", "-q", "-b", name, base], self.repo)
        self.write(f"src/{name.replace('/', '_')}.py", f"name = {name!r}\n")
        tip = self.commit(f"{name}: its own change")
        git(["push", "-q", "-u", "origin", name], self.repo)
        git(["checkout", "-q", "main"], self.repo)
        return tip

    def folding(self, name: str, *folded: str) -> str:
        """`name` cut from main and merging each of `folded` in, pushed: the shape of a pull
        request another session opened over work that already had its own. Its tip."""
        git(["checkout", "-q", "-b", name, "main"], self.repo)
        for other in folded:
            git(["merge", "-q", "--no-ff", "--no-edit", other], self.repo)
        tip = git(["rev-parse", "HEAD"], self.repo)
        git(["push", "-q", "-u", "origin", name], self.repo)
        git(["checkout", "-q", "main"], self.repo)
        return tip

    def opened(self, branch: str, number: int, **extra) -> None:
        """The record `pr-opened` writes for `gh pr create` run on `branch` into the trunk."""
        pullrequest.opened(self.ctx(), branch, "main", "s1", number=number, **extra)
        # Two openings in the same clock tick would leave "the newer one" to the sort.
        time.sleep(0.01)

    def a_fold(self) -> None:
        """#70 on feat/x, and #77 on feat/y carrying it, both into main: opened after the rest, so
        the board's newest is #77."""
        self.branch("feat/x")
        self.folding("feat/y", "feat/x")
        self.opened("feat/x", 70)
        self.opened("feat/y", 77)

    def glance_rows(self) -> dict[str, str]:
        """The founder's pane, one row per pull request, by its `#<number>`."""
        rows = board.glance(self.ctx(), "s1")["rows"]
        return {row.split(" ", 1)[0]: row for row in rows if row.startswith("#")}

    def waiting_for_the_word(self) -> list[str]:
        """The numbers the founder's status line says wait for their `+merge`."""
        line = board.glance(self.ctx(), "s1")["line"]
        said = [part for part in line.split(" · ") if part.endswith("wait for your `+merge`")]
        if not said:
            return []
        named = said[0][: -len("wait for your `+merge`")].strip()
        return [word.strip(",") for word in named.split() if word.startswith("#")]

    def board_line(self) -> dict[str, str]:
        """The sessions' board line, one segment per pull request, by its `#<number>`."""
        text = pullrequest.line(self.ctx()).removeprefix("OPEN PULL REQUESTS: ")
        return {part.split(" ", 1)[0]: part for part in re.split(r"; (?=#\d)", text)
                if part.startswith("#")}

    def status(self) -> dict[str, str]:
        """`claude-bp status`'s PULL REQUESTS section, one line per pull request, by its number."""
        proc = subprocess.run([sys.executable, str(BIN / "claude-bp"), "status"],
                              cwd=str(self.repo), capture_output=True, text=True, timeout=120)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return {line.split()[0]: line for line in proc.stdout.splitlines()
                if line.startswith("  #")}


class TestAFoldedPullRequestIsShownSuperseded(FoldedCase):
    def test_status_shows_it_superseded_with_the_command_that_closes_it(self):
        self.branch("feat/a")
        self.folding("feat/b", "feat/a")
        self.opened("feat/a", 58)
        self.opened("feat/b", 77)

        listed = self.status()

        self.assertIn("superseded by #77", listed.get("#58", ""), listed)
        self.assertIn("gh pr close 58", listed.get("#58", ""), listed)
        self.assertNotIn("ready to merge", listed.get("#58", ""), listed)
        self.assertIn("ready to merge", listed.get("#77", ""), listed)

    def test_the_founders_status_line_does_not_count_it_as_waiting_for_their_word(self):
        self.branch("feat/a")
        self.folding("feat/b", "feat/a")
        self.opened("feat/a", 58)
        self.opened("feat/b", 77)

        self.assertEqual(["#77"], self.waiting_for_the_word())
        row = self.glance_rows().get("#58", "")
        self.assertIn("superseded by #77", row)
        self.assertIn("gh pr close 58", row)
        self.assertNotIn("ready to merge", row)

    def test_the_sessions_board_says_it_is_superseded_and_how_to_close_it(self):
        self.branch("feat/a")
        self.folding("feat/b", "feat/a")
        self.opened("feat/a", 58)
        self.opened("feat/b", 77)

        segments = self.board_line()

        self.assertIn("superseded by #77", segments.get("#58", ""), segments)
        self.assertIn("gh pr close 58", segments.get("#58", ""), segments)
        self.assertNotIn("ready to merge", segments.get("#58", ""), segments)
        self.assertIn("ready to merge", segments.get("#77", ""), segments)

    def test_three_folded_into_one_are_each_superseded_by_it(self):
        """The incident's shape: three pull requests of their own, then one carrying all three."""
        for name in ("feat/a", "feat/b", "feat/c"):
            self.branch(name)
        self.folding("feat/all", "feat/a", "feat/b", "feat/c")
        for name, number in (("feat/a", 58), ("feat/b", 63), ("feat/c", 73), ("feat/all", 77)):
            self.opened(name, number)

        rows = self.glance_rows()

        for number in ("#58", "#63", "#73"):
            self.assertIn("superseded by #77", rows.get(number, ""), rows)
            self.assertIn(f"gh pr close {number[1:]}", rows.get(number, ""), rows)
        self.assertEqual(["#77"], self.waiting_for_the_word())

    def test_a_chain_names_the_one_that_is_itself_not_superseded(self):
        """#63 carries #58 and #77 carries #63: told "superseded by #63", a session would be sent
        to a pull request that is itself to be closed."""
        self.branch("feat/a")
        self.branch("feat/b", base="feat/a")
        self.branch("feat/c", base="feat/b")
        self.opened("feat/a", 58)
        self.opened("feat/b", 63)
        self.opened("feat/c", 77)

        rows = self.glance_rows()

        self.assertIn("superseded by #77", rows.get("#58", ""), rows)
        self.assertIn("superseded by #77", rows.get("#63", ""), rows)
        self.assertEqual(["#77"], self.waiting_for_the_word())

    def test_two_at_the_same_commit_leave_the_newer_one_ready(self):
        """Each contains the other: both called superseded, the founder would have nothing to merge."""
        tip = self.branch("feat/a")
        git(["branch", "feat/a-again", tip], self.repo)
        git(["push", "-q", "origin", "feat/a-again"], self.repo)
        self.opened("feat/a", 58)
        self.opened("feat/a-again", 77)

        rows = self.glance_rows()

        self.assertIn("superseded by #77", rows.get("#58", ""), rows)
        self.assertNotIn("superseded", rows.get("#77", ""), rows)
        self.assertEqual(["#77"], self.waiting_for_the_word())


class TestWhatNothingFoldsStaysReady(FoldedCase):
    def test_a_stacks_lower_pull_request_is_not_superseded_by_the_one_above(self):
        """`gh pr create --base feat/a` on feat/b: `pr-opened` files #63 with base main and into
        feat/a, and the stack lands #58 first (decision 0109)."""
        self.branch("feat/a")
        self.branch("feat/b", base="feat/a")
        self.opened("feat/a", 58)
        self.opened("feat/b", 63, into="feat/a")
        self.a_fold()

        rows = self.glance_rows()

        self.assertIn("superseded by #77", rows.get("#70", ""), rows)
        self.assertEqual("#58 on feat/a: ready to merge", rows.get("#58"), rows)
        self.assertEqual("#63 on feat/b: ready to merge", rows.get("#63"), rows)
        self.assertEqual(["#77", "#63", "#58"], self.waiting_for_the_word())
        listed = self.status()
        self.assertIn("ready to merge", listed.get("#58", ""), listed)

    def test_one_carrying_it_into_another_base_does_not_supersede_it(self):
        """Merged into `develop`, #63 lands nothing on main, where #58 is to go."""
        self.branch("develop")
        self.branch("feat/a")
        self.folding("feat/b", "feat/a")
        self.opened("feat/a", 58)
        self.opened("feat/b", 63, into="develop")
        self.a_fold()

        segments = self.board_line()

        self.assertIn("superseded by #77", segments.get("#70", ""), segments)
        self.assertEqual("#58 on feat/a: ready to merge", self.glance_rows().get("#58"))

    def test_a_draft_carrying_it_does_not_supersede_it(self):
        """A draft is paused work (decision 0024): #58 is still the one that can merge now."""
        self.branch("feat/a")
        self.folding("feat/b", "feat/a")
        self.opened("feat/a", 58)
        self.opened("feat/b", 63, draft=True)
        self.a_fold()

        rows = self.glance_rows()

        self.assertIn("superseded by #77", rows.get("#70", ""), rows)
        self.assertEqual("#58 on feat/a: ready to merge", rows.get("#58"), rows)
        self.assertEqual(["#77", "#58"], self.waiting_for_the_word())

    def test_two_that_diverged_are_both_ready_beside_a_fold(self):
        self.branch("feat/a")
        self.branch("feat/b")
        self.opened("feat/a", 58)
        self.opened("feat/b", 63)
        self.a_fold()

        rows = self.glance_rows()

        self.assertIn("superseded by #77", rows.get("#70", ""), rows)
        for number, branch in (("#58", "feat/a"), ("#63", "feat/b"), ("#77", "feat/y")):
            self.assertEqual(f"{number} on {branch}: ready to merge", rows.get(number), rows)
