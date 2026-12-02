"""Card 0124, after review: the repair and the Stop's look at GitHub, on the shapes the frozen
acceptance tests do not write.

The founder's Tier B holds, for #477 under feat/0071-suite-in-minutes, three rows: the opening
`pre-tool` wrote before the number was known (number 0, open), the one `pr-opened` stamped (477,
open) and the trunk's settlement (477, merged), all with one `opened_at`. Dropping only the rows
numbered 477 left the number-0 opening row as that branch's latest, open, for the trunk to settle
again with no number.
"""

from __future__ import annotations

import os
import time
from unittest import mock

from claude_bestpractice import migrate, pullrequest
from helpers import git, sid, stub_program
from test_a_pull_request_is_recorded_as_github_has_it import (DEFAULTS, REFUSALS, SESSION,
                                                               RecordsCase, by_number,
                                                               pull_request)


class TestTheOpeningRowGoesWithIt(RecordsCase):
    def test_the_sessions_branch_is_back_to_its_merged_record(self):
        self.the_sessions_branch_merged()
        self.a_tree_pushed("founder-defaults", DEFAULTS)
        self.github([pull_request(477, DEFAULTS), pull_request(463, SESSION, state="MERGED")])
        ctx = self.ctx()
        opened = time.time() - 1800
        # As the founder's Tier B has them: #463 opened and merged a day before; then #477's
        # opening row with no number, the row its number was stamped on, and the trunk's merge.
        for number, state, at, settled in ((463, "open", opened - 86400, None),
                                           (463, "merged", opened - 86400, opened - 3600),
                                           (0, "open", opened, None),
                                           (477, "open", opened, None),
                                           (477, "merged", opened, opened + 1200)):
            pullrequest._write(ctx, {
                "branch": SESSION, "base": "main", "into": "main", "number": number,
                "state": state, "opened_at": at, "session_id": sid(self.repo, "s1"), "url": "",
                "draft": False, "handed_off_at": 0.0,
                **({"settled_at": settled} if settled else {})})
        migrate.repair(ctx)
        record = pullrequest._records(ctx)[SESSION]
        self.assertEqual((463, pullrequest.MERGED), (record["number"], record["state"]))
        self.assertEqual((DEFAULTS, pullrequest.OPEN),
                         (pullrequest.named_by(ctx, 477)["branch"],
                          pullrequest.named_by(ctx, 477)["state"]))
        self.stop()
        record = pullrequest._records(ctx)[SESSION]
        self.assertEqual((463, pullrequest.MERGED), (record["number"], record["state"]),
                         "the trunk settled the opening row again")


class TestAGitHubThatHangsIsLeftAlone(RecordsCase):
    def test_a_stop_after_one_that_timed_out_asks_nothing(self):
        self.a_tree_pushed("refusals", REFUSALS)
        self.opened_from_a_tree(471, REFUSALS)
        hung = self.tmp / "hung-gh"
        hung.mkdir()
        stub_program(hung, "gh", f'#!/bin/sh\necho "$*" >> "{self.log}"\nexec sleep 30\n')
        path = {"PATH": f"{hung}{os.pathsep}{os.environ.get('PATH', '')}"}
        self.forget_asks()
        with mock.patch.dict(os.environ, path), \
                mock.patch.object(pullrequest, "_GH_LOOK_SECONDS", 1):
            self.assertEqual("", pullrequest.ask_github_once(self.ctx()))
            self.assertEqual("", pullrequest.ask_github_once(self.ctx()))
        self.assertEqual(1, len(self.log.read_text(encoding="utf-8").splitlines()))
        self.github([pull_request(471, REFUSALS, state="MERGED")])
        self.forget_asks()
        self.stop()
        self.assertEqual([], self.asked(), "asked again within the quiet time")
        self.assertEqual(pullrequest.OPEN, self.record(REFUSALS)["state"])
        later = time.time() + pullrequest._HUNG_SECONDS + 1
        with mock.patch.object(pullrequest.time, "time", return_value=later):
            self.assertEqual(REFUSALS, pullrequest.ask_github_once(self.ctx()))


class TestTheBranchTheStopStandsOn(RecordsCase):
    """#471's shape for a session that stays on the branch: asked once the remote let go of it."""

    def opened_here(self) -> None:
        self.committed("x = 1\n")
        git(["push", "-q", "-u", "origin", SESSION], self.repo)
        self.opened_from_a_tree(471, SESSION)
        self.github([pull_request(471, SESSION, state="MERGED")])

    def test_asked_once_its_remote_branch_is_gone(self):
        self.opened_here()
        git(["push", "-q", "origin", "--delete", SESSION], self.repo)
        git(["fetch", "-q", "--prune", "origin"], self.repo)
        self.forget_asks()
        self.stop()
        calls = self.asked()
        self.assertEqual(1, len(calls), calls)
        self.assertTrue(by_number(calls[0]), calls)
        self.assertEqual(pullrequest.MERGED, self.record(SESSION)["state"])

    def test_not_asked_while_the_remote_has_it(self):
        self.opened_here()
        self.forget_asks()
        self.stop()
        self.assertEqual([], [call for call in self.asked() if by_number(call)])
