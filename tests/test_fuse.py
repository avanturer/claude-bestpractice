"""The fuse: each card's cost against the repository's first twenty, a ladder that steps down
when the work gets dearer, and the escaped bugs beside it that refuse a cheaper rung.

Transcripts and commits are written by hand with their timestamps, so every cost and every
escaped bug here can be worked out on paper: a request reading 1,000 cached tokens on Sonnet
spends 100.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from unittest import mock

from helpers import BIN, RepoCase, sid

from claude_bestpractice import fuse, plan, store, subagents

DAY = 86400.0


def request(ident: str, at: float, read: int = 1000, side: bool = False) -> str:
    """One reply as Claude Code writes it: 1,000 cached tokens on Sonnet spend 100."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(at))
    return json.dumps({"type": "assistant", "timestamp": stamp, "isSidechain": side,
                       "message": {"id": ident, "model": "claude-sonnet-5-5",
                                   "usage": {"cache_read_input_tokens": read}}})


class FuseCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.config = self.tmp / "config"
        patcher = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def transcript(self, harness: str, lines: list[str], agent: str = "") -> Path:
        key = re.sub(r"[^A-Za-z0-9]", "-", self.repo.resolve().as_posix())
        project = self.config / "projects" / key
        path = project / harness / "subagents" / f"{agent}.jsonl" if agent else \
            project / f"{harness}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def book(self, n: int, cost: float | None, done: float, paths: list[str] | None = None):
        return fuse.book(self.ctx(), {"id": f"{n:04d}", "title": f"card {n}", "cost": cost,
                                      "done": done, "paths": paths or [f"src/m{n}.py"]}, now=done)

    def costed(self, costs: list[float], start: float, first: int = 1) -> None:
        for offset, cost in enumerate(costs):
            self.book(first + offset, cost, start + (first + offset) * 3600)

    def state(self) -> dict:
        return store.read_json(store.tier_b(self.ctx(), fuse.FILE), default={}) or {}


class TestACardCostsWhatItsHoldersSpentWhileHoldingIt(FuseCase):
    def test_the_holders_requests_between_claim_and_done_are_its_cost(self):
        """The session's own requests and its subagents', inside the window and no others."""
        ctx = self.ctx()
        self.transcript("s1", [request("before", 900), request("in1", 1100),
                               request("in2", 1500, read=2000), request("after", 2100)])
        self.transcript("s1", [request("agent", 1200, read=500, side=True)], agent="agent-1")
        self.transcript("s2", [request("other", 1300)])
        fuse.claimed(ctx, "0007", sid(self.repo, "s1"), at=1000)
        task = plan.Task("0007", "a card", plan.DONE, self.repo, paths=["src/a.py"])
        self.assertEqual(100 + 200 + 50, fuse.closed(ctx, task, at=2000))
        card = self.state()["cards"][-1]
        self.assertEqual(("0007", 350.0, ["src/a.py"]), (card["id"], card["cost"], card["paths"]))

    def test_a_holder_started_above_the_repository_is_still_read(self):
        """#425: a session started in a folder that is no repository, with the repository made
        in a subfolder, is filed under the folder's name and not the checkout's."""
        ctx = self.ctx()
        above = self.config / "projects" / re.sub(r"[^A-Za-z0-9]", "-",
                                                  self.repo.resolve().parent.as_posix())
        above.mkdir(parents=True)
        (above / "s1.jsonl").write_text(request("in", 1500) + "\n", encoding="utf-8")
        fuse.claimed(ctx, "0007", sid(self.repo, "s1"), at=1000)
        task = plan.Task("0007", "a card", plan.DONE, self.repo, paths=["src/a.py"])
        self.assertEqual(100, fuse.closed(ctx, task, at=2000))

    def test_a_card_nothing_can_be_read_for_gets_no_cost_never_zero(self):
        ctx = self.ctx()
        fuse.claimed(ctx, "0008", sid(self.repo, "gone"), at=1000)
        task = plan.Task("0008", "a card", plan.DONE, self.repo)
        self.assertIsNone(fuse.closed(ctx, task, at=2000))
        never_claimed = plan.Task("0009", "never claimed", plan.DONE, self.repo)
        self.assertIsNone(fuse.closed(ctx, never_claimed, at=2000))
        self.assertEqual([None, None], [card["cost"] for card in self.state()["cards"]])

    def test_a_session_holding_two_cards_splits_its_spend_between_them(self):
        ctx = self.ctx()
        first, second = self.claim_a_task("s1", "src/a.py"), self.claim_a_task("s1", "src/b.py")
        self.held_from(first.id, 1000)
        self.held_from(second.id, 1000)
        self.transcript("s1", [request("both", 1500)])
        self.assertEqual(50, fuse.closed(ctx, first, at=2000))

    def test_a_card_no_longer_in_doing_splits_nothing(self):
        """A paused card's claim stays in the record, and is not work beside the next one."""
        ctx = self.ctx()
        first, second = self.claim_a_task("s1", "src/a.py"), self.claim_a_task("s1", "src/b.py")
        self.held_from(first.id, 1000)
        self.held_from(second.id, 1000)
        plan.pause(ctx, second.id, "waits on the founder's key")
        self.transcript("s1", [request("one", 1500)])
        self.assertEqual(100, fuse.closed(ctx, first, at=2000))

    def held_from(self, card_id: str, at: float) -> None:
        with store.guarded_json(store.tier_b(self.ctx(), fuse.FILE), default={}) as box:
            box[0]["held"][card_id][0][1] = at

    def test_the_ledger_claims_and_closes_through_the_fuse(self):
        ctx = self.ctx()
        task = self.claim_a_task("s1", "src/app.py")
        held = self.state()["held"][task.id]
        self.assertEqual("s1", held[0][0])
        now = time.time()
        with store.guarded_json(store.tier_b(ctx, fuse.FILE), default={}) as box:
            box[0]["held"][task.id][0][1] = now - 100
        self.transcript("s1", [request("work", now - 50)])
        plan.complete(ctx, task.id, sid(self.repo, "s1"))
        card = self.state()["cards"][-1]
        self.assertEqual((task.id, 100.0), (card["id"], card["cost"]))
        self.assertNotIn(task.id, self.state()["held"])


class TestACountThatFailsLeavesTheLedgerStanding(FuseCase):
    """The fuse counts; it never stops a close or a session start."""

    def test_a_close_whose_cost_cannot_be_read_is_still_a_close(self):
        task = self.claim_a_task("s1", "src/app.py")
        with mock.patch.object(fuse, "closed", side_effect=OSError("a transcript went")):
            landed, error = plan.complete(self.ctx(), task.id, sid(self.repo, "s1"))
        self.assertIsNotNone(landed, error)
        self.assertEqual(plan.DONE, plan.find(self.ctx(), task.id).state)

    def test_the_board_line_says_nothing_while_the_record_is_held(self):
        self.costed([100.0] * 20 + [200.0] * 10, start=10 * DAY)
        with mock.patch.object(store, "guarded_json", side_effect=store.LockTimeout("held")):
            self.assertEqual("", fuse.board_line(self.ctx()))


class TestTheBaselineIsTheFirstTwentyCards(FuseCase):
    def test_before_twenty_the_fuse_is_off_and_spend_says_so(self):
        self.costed([100.0] * 19, start=10 * DAY)
        self.assertEqual(0, fuse.rung(self.ctx()))
        self.assertIn("fuse: off — 19 of 20 cards costed", fuse.status(self.ctx()))

    def test_twenty_cards_set_the_baseline_at_their_median(self):
        self.costed([float(n) for n in range(1, 21)], start=10 * DAY)
        self.assertEqual(10.5, self.state()["baseline"])
        self.assertIn("fuse: rung 0", fuse.status(self.ctx()))

    def test_an_uncosted_card_is_not_counted_towards_it(self):
        self.costed([100.0] * 19, start=10 * DAY)
        self.book(20, None, 10 * DAY + 20 * 3600)
        self.assertNotIn("baseline", self.state())


class TestTheLadderMovesOncePerTenCards(FuseCase):
    def test_a_rise_steps_up_once_and_not_again_within_ten_cards(self):
        self.costed([100.0] * 20, start=10 * DAY)
        self.costed([200.0] * 10, start=10 * DAY, first=21)
        self.assertEqual(1, fuse.rung(self.ctx()))
        self.costed([200.0] * 9, start=10 * DAY, first=31)
        self.assertEqual(1, fuse.rung(self.ctx()))
        self.costed([200.0], start=10 * DAY, first=40)
        self.assertEqual(2, fuse.rung(self.ctx()))
        self.costed([200.0] * 10, start=10 * DAY, first=41)
        self.assertEqual(2, fuse.rung(self.ctx()), "two rungs is the bottom of the ladder")

    def test_within_the_margin_nothing_moves(self):
        self.costed([100.0] * 20 + [115.0] * 10, start=10 * DAY)
        self.assertEqual(0, fuse.rung(self.ctx()))

    def test_a_fall_back_to_the_baseline_steps_down(self):
        self.costed([100.0] * 20 + [200.0] * 10 + [100.0] * 10, start=10 * DAY)
        self.assertEqual(0, fuse.rung(self.ctx()))
        self.assertEqual(["up", "down"], [move["why"] for move in self.state()["moves"]])


class TestABugThatEscapesRefusesTheCheaperRung(FuseCase):
    def fix(self, path: str, at: float, subject: str) -> None:
        self.write(path, f"fixed at {at}\n")
        stamp = f"@{int(at)} +0000"
        env = {**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
        subprocess.run(["git", "add", "-A"], cwd=self.repo, check=True, env=env)
        subprocess.run(["git", "commit", "-qm", subject], cwd=self.repo, check=True, env=env)

    def climb(self, start: float) -> None:
        self.costed([100.0] * 20 + [200.0] * 10, start=start)
        self.assertEqual(1, fuse.rung(self.ctx()))

    def test_more_bugs_after_a_step_up_step_back_down_and_hold(self):
        start = time.time() - 30 * DAY
        self.climb(start)
        for n in range(31, 41):
            done = start + n * 3600
            self.fix(f"src/m{n}.py", done + 600, f"fix(m{n}): what the cheaper rung let through")
        self.costed([200.0] * 10, start=start, first=31)
        state = self.state()
        self.assertEqual(0, state["rung"])
        self.assertEqual("escaped", state["moves"][-1]["why"])
        self.costed([200.0] * 10, start=start, first=41)
        self.assertEqual(0, fuse.rung(self.ctx()), "the rung that leaked is held off")

    def test_no_more_bugs_after_it_lets_the_ladder_go_on(self):
        start = time.time() - 30 * DAY
        self.climb(start)
        self.costed([200.0] * 10, start=start, first=31)
        self.assertEqual(2, fuse.rung(self.ctx()))

    def test_fixes_and_reverts_on_a_cards_files_are_its_escaped_bugs(self):
        start = time.time() - 30 * DAY
        # In the order they were made: `git log --since` stops at the first commit older.
        self.fix("src/a.py", start - DAY, "fix: before it was done")
        self.book(1, 100.0, start, paths=["src/a.py", "lib/"])
        self.fix("src/a.py", start + DAY, "fix: a")
        self.fix("lib/b.py", start + 2 * DAY, 'Revert "feat: b"')
        self.fix("src/a.py", start + 3 * DAY, "feat: more of a")
        self.fix("other.py", start + 4 * DAY, "fix: elsewhere")
        self.fix("src/a.py", start + 15 * DAY, "fix: past the fortnight")
        escaped = fuse.escaped(self.ctx(), self.state()["cards"], fuse.ESCAPE_DAYS)
        self.assertEqual(2, escaped["0001"])

    def test_the_fuse_report_names_each_cards_escaped_bugs(self):
        start = time.time() - 30 * DAY
        self.book(1, 100.0, start, paths=["src/a.py"])
        self.fix("src/a.py", start + DAY, "fix: a")
        shown = subprocess.run([sys.executable, str(BIN / "claude-bp"), "spend", "--fuse"],
                               cwd=self.repo, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, shown.returncode, shown.stderr)
        self.assertIn("0001", shown.stdout)
        self.assertIn("1 escaped", shown.stdout)


class TestTheBoardSaysARungChangeOnce(FuseCase):
    def test_a_change_is_said_at_one_start_and_then_nothing(self):
        self.costed([100.0] * 20, start=10 * DAY)
        self.assertEqual("", fuse.board_line(self.ctx()))
        self.costed([200.0] * 10, start=10 * DAY, first=21)
        line = fuse.board_line(self.ctx())
        self.assertIn("fuse: rung 1 since", line)
        self.assertIn("planner at high", line)
        self.assertEqual("", fuse.board_line(self.ctx()))

    def test_the_session_start_carries_it(self):
        self.costed([100.0] * 20 + [200.0] * 10, start=10 * DAY)
        said = [subprocess.run(
            [sys.executable, str(BIN / "session-start")], cwd=self.repo, capture_output=True,
            text=True, timeout=120, input=json.dumps({
                "cwd": str(self.repo), "session_id": "s1", "hook_event_name": "SessionStart",
                "source": "startup"})).stdout for _ in range(2)]
        self.assertEqual([True, False], ["fuse: rung 1 since" in out for out in said])

    def test_the_record_outlives_a_reindex(self):
        self.assertIn(fuse.FILE, store.CARRIED)


class TestThePlannerRunsAtHighOnlyOnTheLadder(FuseCase):
    PLANNER = ("---\nname: planner\ndescription: plans\ntools: Read, Write, Edit, Bash\n"
               "model: opus\neffort: xhigh\n---\n\nPlan it.\n")

    def setUp(self) -> None:
        super().setUp()
        self.write(".claude/agents/planner.md", self.PLANNER)

    def at_rung(self, rung: int) -> None:
        store.write_json(store.tier_b(self.ctx(), fuse.FILE), {"rung": rung})

    def test_at_rung_zero_high_moves_the_role(self):
        self.assertIn("is a role", subagents.role_refusal(self.ctx(), "planner", "", "high"))

    def test_on_the_ladder_high_passes_and_no_effort_is_sent_back_for_it(self):
        self.at_rung(1)
        ctx = self.ctx()
        self.assertEqual("", subagents.role_refusal(ctx, "bestpractice:planner", "", "high"))
        self.assertEqual("", subagents.role_refusal(ctx, "planner", "opus", "xhigh"))
        self.assertIn('effort: "high"', subagents.role_refusal(ctx, "planner", "", ""))
        self.assertIn("is a role", subagents.role_refusal(ctx, "planner", "", "medium"))

    def test_only_the_planner_moves(self):
        self.at_rung(2)
        self.write(".claude/agents/implementer.md", self.PLANNER.replace("planner", "implementer")
                   .replace("xhigh", "high"))
        self.assertIn("is a role", subagents.role_refusal(self.ctx(), "implementer", "", "medium"))
