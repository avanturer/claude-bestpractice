"""A branch inside a pull request merged before 2.30.2 kept its head, or long since, is not work
nobody is coming back to (card 0199, #522).

Card 0190 kept the head of each pull request settled as merged from 2.30.2 on, and fell back on the
branch's ref for a record without one. On fuddy none of the 386 merged records had a head, and
release/1.4.0, squash-merged as #963, was gone from the clone with its remote branch: build/1.4.0,
whose tip is inside #963's head, stayed under NOBODY IS COMING BACK. A repair asks GitHub for the
head of each merged pull request, and a merged record that ages out of the log leaves its head
behind while git still has it off the trunk.
"""

from __future__ import annotations

import json
import os
import sys
import time
from unittest import mock

import test_a_branch_inside_a_merged_pull_request as inside
from helpers import git, stub_program
from test_a_pull_request_is_recorded_as_github_has_it import (FAKE_GH, REFUSALS, RecordsCase,
                                                               pull_request)
from test_closing_the_work import TreeCase

from claude_bestpractice import migrate, pullrequest, store

DAY = 24 * 3600
REPAIR = "0083-keep-the-heads-of-merged-pull-requests"


class LongMergedCase(TreeCase):
    a_branch_with_commits = inside.TestABranchInsideAMergedPullRequest.a_branch_with_commits
    agents_merged_into = inside.TestABranchInsideAMergedPullRequest.agents_merged_into

    def setUp(self) -> None:
        super().setUp()
        stubs = self.tmp / "github"
        stubs.mkdir()
        program = stubs / "fake_gh.py"
        program.write_text(FAKE_GH, encoding="utf-8")
        stub_program(stubs, "gh", f'#!/bin/sh\nexec "{sys.executable}" "{program}" "$@"\n')
        self.state = self.tmp / "github.json"
        self.log = self.tmp / "github-calls.jsonl"
        self.github([])
        patched = mock.patch.dict(os.environ, {
            "PATH": f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}",
            "FAKE_GH_STATE": str(self.state), "FAKE_GH_LOG": str(self.log)})
        patched.start()
        self.addCleanup(patched.stop)
        # A remote, as a clone GitHub answers for has: never fetched from here.
        git(["remote", "add", "origin", str(self.tmp / "github.git")], self.repo)

    def github(self, prs) -> None:
        self.state.write_text(json.dumps(prs), encoding="utf-8")

    def a_release_squashed(self, number: int = 963) -> str:
        """release/1.4.0 with build/1.4.0 merged into it and more work after, squash-merged as
        `number`, its branch deleted. A record of it only where the test writes one. Its head."""
        self.agents_merged_into("release/1.4.0", ["build/1.4.0"])
        head = git(["rev-parse", "release/1.4.0"], self.repo)
        git(["merge", "--squash", "release/1.4.0"], self.repo)
        git(["commit", "-qm", f"release: 1.4.0 (#{number})"], self.repo)
        self.trunk()
        git(["branch", "-D", "release/1.4.0"], self.repo)
        return head

    def merged_record(self, number: int = 963, days: float = 34, branch: str = "release/1.4.0",
                      **more) -> None:
        """The record a version before 2.30.2 left: settled merged, no head kept."""
        pullrequest._write(self.ctx(), {
            "branch": branch, "base": "main", "number": number, "state": "merged",
            "opened_at": time.time() - (days + 14) * DAY, "settled_at": time.time() - days * DAY,
            "session_id": "s1", "url": "", "draft": False, "handed_off_at": 0.0, **more})

    def named(self) -> list[str]:
        return [name for name, _age in pullrequest.branches_without_one(self.ctx(), hours=12)]

    def repair(self) -> str:
        return migrate._REPAIRS[REPAIR][1](self.ctx())


class TestARecordSettledBeforeItsHeadWasKept(LongMergedCase):
    def test_the_repair_takes_its_head_from_github(self):
        head = self.a_release_squashed()
        self.merged_record()
        self.assertEqual(["build/1.4.0"], self.named(), "precondition: #522 as fuddy has it")
        self.github([pull_request(963, "release/1.4.0", state="MERGED", oid=head)])

        self.repair()

        self.assertEqual(head, pullrequest._records(self.ctx())["release/1.4.0"][
            pullrequest.MERGED_HEAD])
        self.assertEqual([], self.named())

    def test_a_github_that_cannot_be_asked_leaves_the_repair_to_the_next_start(self):
        self.a_release_squashed()
        self.merged_record()
        self.github("fail")

        with self.assertRaises(migrate.Unfinished):
            self.repair()
        self.assertEqual(["build/1.4.0"], self.named())

    def test_a_pull_request_github_merged_with_no_record_here_holds_its_branches(self):
        """Its record aged out before this version kept heads: GitHub still lists it merged."""
        head = self.a_release_squashed()
        self.merged_record(number=1001, branch="feat/another")
        self.github([pull_request(963, "release/1.4.0", state="MERGED", oid=head)])

        self.repair()

        self.assertEqual([], self.named())


class TestARecordPastThreeMonths(LongMergedCase):
    def test_its_head_outlives_it(self):
        head = self.a_release_squashed()
        self.merged_record(days=91, **{pullrequest.MERGED_HEAD: head})
        self.assertEqual([], self.named(), "precondition: the record still answers")

        pullrequest.compact(self.ctx())

        self.assertNotIn("release/1.4.0", pullrequest._records(self.ctx()))
        self.assertEqual([], self.named())

    def test_a_head_the_trunk_holds_or_git_lost_is_not_kept(self):
        head = self.a_release_squashed()
        on_trunk = git(["rev-parse", "main"], self.repo)
        for branch, kept in (("release/1.4.0", head), ("feat/merged", on_trunk),
                             ("feat/collected", "1" * 40)):
            pullrequest._write(self.ctx(), {
                "branch": branch, "base": "main", "number": 7, "state": "merged",
                "opened_at": time.time() - 120 * DAY, "settled_at": time.time() - 91 * DAY,
                pullrequest.MERGED_HEAD: kept})

        pullrequest.compact(self.ctx())

        self.assertEqual([head], store.read_json(
            store.tier_b(self.ctx(), pullrequest.MERGED_HEADS_FILE), default=[]))


class TestTheStopKeepsGitHubsHead(RecordsCase):
    def test_a_pull_request_github_merged_after_its_branch_went_keeps_its_head(self):
        tree = self.a_tree_pushed("refusals", REFUSALS)
        head = git(["rev-parse", "HEAD"], tree)
        self.opened_from_a_tree(471, REFUSALS)
        git(["worktree", "remove", "--force", str(tree)], self.repo)
        git(["branch", "-D", REFUSALS], self.repo)
        git(["push", "-q", "origin", "--delete", REFUSALS], self.repo)
        git(["fetch", "-q", "--prune", "origin"], self.repo)
        self.github([pull_request(471, REFUSALS, state="MERGED", oid=head)])
        self.forget_asks()

        self.assertEqual(REFUSALS, pullrequest.ask_github_once(self.ctx()))
        self.assertEqual(head, self.record(REFUSALS)[pullrequest.MERGED_HEAD])


if __name__ == "__main__":
    import unittest

    unittest.main()
