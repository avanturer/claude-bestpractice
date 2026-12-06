"""Card 0217, fix round (review of 2.31.0): at most one `claude rm` on the machine at a time.

Each start's run was one `claude rm` after another, but two repositories' starts, or a start's run and
`claude-bp sweep`, ran theirs side by side: each is a CLI start of about 150 MB. A lock beside the
machine's heavy-run lock now takes them one at a time; a run that cannot have it in time leaves the
sessions to the next start, their cooldown unspent.

A `claude` of the test's own writes when each `rm` began and ended; no real session is touched.
"""

from __future__ import annotations

import os
import shlex
import time
from pathlib import Path
from unittest import mock

from helpers import make_repo, stub_program
from test_finished_background_sessions_leave_the_list import JobsCase

from claude_bestpractice import background, store
from claude_bestpractice.gitctx import resolve

# `rm <id>` writes "<id> <began> <ended>" to times.log after a pause of PAUSE seconds.
STUB = r'''#!/bin/sh
D={here}
[ "$1" = rm ] || exit 0
began=$(date +%s.%N)
sleep {pause}
echo "$2 $began $(date +%s.%N)" >> "$D/times.log"
echo "removed $2"
'''


class RmCase(JobsCase):
    PAUSE = 1

    def setUp(self) -> None:
        super().setUp()
        self.calls = self.tmp / "claude-calls"
        self.calls.mkdir()
        stub_program(self.calls, "claude", STUB.format(here=shlex.quote(str(self.calls)), pause=self.PAUSE))
        patched = mock.patch.dict(os.environ, {
            "PATH": f"{self.calls}{os.pathsep}{os.environ.get('PATH', '')}",
            "XDG_CACHE_HOME": str(self.tmp / "cache")})
        patched.start()
        self.addCleanup(patched.stop)
        self.addCleanup(self.settle)

    def times(self) -> list[tuple[str, float, float]]:
        path = self.calls / "times.log"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return [(job, float(began), float(ended)) for job, began, ended in (line.split() for line in lines)]

    def settle(self, count: int = 0, seconds: float = 60.0) -> None:
        end = time.time() + seconds
        while time.time() < end and len(self.times()) < count:
            time.sleep(0.1)


class TestOneClaudeRmAtATime(RmCase):
    def test_two_repositories_handing_off_at_once_run_one_rm_at_a_time(self):
        other = make_repo(self.tmp, "other")
        for short in ("mine0001", "mine0002"):
            self.job(short)
        for short in ("othr0001", "othr0002"):
            self.job(short, cwd=other)

        background.hand_off(self.ctx())
        background.hand_off(resolve(other))
        self.settle(4)

        ran = sorted(self.times(), key=lambda one: one[1])
        self.assertEqual({"mine0001", "mine0002", "othr0001", "othr0002"}, {job for job, _b, _e in ran})
        overlaps = [(a[0], b[0]) for a, b in zip(ran, ran[1:]) if b[1] < a[2]]
        self.assertEqual([], overlaps, f"two claude rm ran at once: {ran}")

    def test_a_run_that_cannot_have_the_lock_leaves_its_sessions_to_the_next_start(self):
        self.job("wait0001")
        self.job("wait0002")
        ctx = self.ctx()
        due = background._not_asked_lately(ctx, ["wait0001", "wait0002"])
        self.assertEqual(["wait0001", "wait0002"], due, "precondition: a start asked about both")

        with store.file_lock(background._rm_lock()), mock.patch.object(background, "RM_LOCK_WAIT_SECONDS", 0.3):
            background.remove_each(due, str(ctx.worktree_root))

        self.assertEqual([], self.times(), "claude rm ran while another held the machine's lock")
        self.assertEqual(["wait0001", "wait0002"], background._not_asked_lately(ctx, ["wait0001", "wait0002"]),
                         "the cooldown was spent on sessions nobody asked about")

    def test_the_sweep_waits_its_turn_and_says_so_when_it_cannot_have_it(self):
        self.job("swep0001")

        with store.file_lock(background._rm_lock()), mock.patch.object(background, "RM_LOCK_WAIT_SECONDS", 0.3):
            said = background.sweep_lines(self.ctx())

        self.assertEqual([], self.times())
        self.assertEqual(1, len(said), said)
        self.assertIn("kept the background session swep0001", said[0])
        self.assertIn("another `claude rm`", said[0])

        self.assertIn("removed the background session swep0001", background.sweep_lines(self.ctx())[0])

    def test_the_lock_is_the_machines_not_the_repositorys(self):
        self.assertEqual(Path(os.environ["XDG_CACHE_HOME"]) / "claude-bestpractice" / background.RM_LOCK,
                         background._rm_lock())
