"""What the reading of folded pull requests does beyond its card's acceptance tests (card 0173).

A draft another open pull request carries is shown superseded, not "draft": what a superseded row
says wins (the card's assumption 3). A pull request whose branch this clone has no ref for makes no
claim either way. And the reader the founder's glance runs every minute starts no git process
while no base has two open pull requests.
"""

from __future__ import annotations

import subprocess
import time
from unittest import mock

from helpers import RepoCase, add_origin, git

from claude_bestpractice import pullrequest


class FoldCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        add_origin(self.repo, self.tmp)

    def pushed(self, name: str, *merged: str) -> None:
        """`name` cut from main with a commit of its own and each of `merged` merged in, pushed."""
        git(["checkout", "-q", "-b", name, "main"], self.repo)
        for other in merged:
            git(["merge", "-q", "--no-ff", "--no-edit", other], self.repo)
        self.write(f"src/{name.replace('/', '_')}.py", f"name = {name!r}\n")
        self.commit(f"{name}: its own change")
        git(["push", "-q", "-u", "origin", name], self.repo)
        git(["checkout", "-q", "main"], self.repo)

    def opened(self, branch: str, number: int, **extra) -> None:
        pullrequest.opened(self.ctx(), branch, "main", "s1", number=number, **extra)
        time.sleep(0.01)


class TestWhatAFoldReadsBeyondTheCard(FoldCase):
    def test_a_folded_draft_reads_superseded_on_the_board(self):
        self.pushed("feat/a")
        self.pushed("feat/b", "feat/a")
        self.opened("feat/a", 58, draft=True)
        self.opened("feat/b", 77)

        line = pullrequest.line(self.ctx())

        self.assertIn("#58 on feat/a (superseded by #77, close it: gh pr close 58)", line)
        self.assertIn("#77 on feat/b (ready to merge)", line)

    def test_a_branch_this_clone_has_no_ref_for_makes_no_claim(self):
        self.pushed("feat/a")
        self.opened("feat/a", 58)
        self.opened("feat/never-fetched", 77)

        self.assertEqual({}, pullrequest.superseded(self.ctx()))
        self.assertIn("#58 on feat/a (ready to merge)", pullrequest.line(self.ctx()))

    def test_no_git_process_while_no_base_has_two(self):
        self.pushed("feat/a")
        self.pushed("feat/b")
        self.opened("feat/a", 58)
        self.opened("feat/b", 63, into="feat/a")
        ctx = self.ctx()
        rows = pullrequest.outstanding(ctx)

        with mock.patch.object(subprocess, "run", side_effect=AssertionError("git was asked")):
            self.assertEqual({}, pullrequest.superseded(ctx, rows))
