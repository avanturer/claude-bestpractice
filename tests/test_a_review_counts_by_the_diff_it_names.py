"""A review counts by the diff its verdict names, and a continued reviewer is heard (card 0102).

The founder's process: the first review is a fresh `independent-reviewer`; every later round goes
to the SAME reviewer, continued with SendMessage, reading only what changed. The plugin broke it
twice: a continued reviewer's verdict came back under the SendMessage call's id and was never
recorded, and a verdict was filed under whatever branch the reviewer was started on, so a plan
review in #461's tree blocked #461 and a clean one would have passed as a code review.
"""

from __future__ import annotations

import json
import time

from helpers import REPO_ROOT, git
from test_a_merge_is_judged_by_its_diff import REVIEWER, DiffCase, TestTheRouteIsReadOffTheDiff

from claude_bestpractice import mergecheck, migrate, pullrequest, store, subagents

BIG = TestTheRouteIsReadOffTheDiff.BIG
BLOCKING = "1. src/big.py:3 divides by zero on an empty cart.\nVERDICT: 2 blocking, 0 worth fixing"


class ReviewCase(DiffCase):
    def verdicts(self) -> list[dict]:
        held = store.read_json(mergecheck._reviews_file(self.ctx(), "feat/x"), default={})
        return list(mergecheck._kept(held, mergecheck.VERDICTS).values())

    def unnamed(self, reply: str, agent: str = "a1") -> None:
        """Reviewer `agent`, started in this tree, came back with `reply` as written: no id."""
        self.brief(agent)
        self.gate("pr-opened", {
            "session_id": "s1", "hook_event_name": "PostToolUse", "tool_name": "Agent",
            "tool_use_id": f"toolu_{agent}", "tool_input": {"subagent_type": REVIEWER},
            "tool_response": {"status": "completed", "agentId": agent, "agentType": REVIEWER,
                              "content": [{"type": "text", "text": reply}]}})

    def notified(self, agent: str, call: str, reply: str) -> None:
        """A task notification as Claude Code queues one for an agent continued with SendMessage:
        the SendMessage call's id, the agent's own as the task's."""
        now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + 1))
        entry = {"type": "queue-operation", "operation": "enqueue", "timestamp": now,
                 "content": f"<task-notification>\n<task-id>{agent}</task-id>\n"
                            f"<tool-use-id>{call}</tool-use-id>\n<status>completed</status>\n"
                            f"<result>{reply}</result>\n</task-notification>"}
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, separators=(",", ":")) + "\n")


class TestTheSameReviewerContinued(ReviewCase):
    def test_two_blocking_then_clean_twice_on_new_commits_merges(self):
        self.ready({"src/big.py": BIG})
        self.came_back(BLOCKING, "a1")
        self.change("src/big.py", BIG + "fix_one = 1\n")
        self.accept()
        self.came_back("Both fixed.\nVERDICT: 0 blocking", "a1")
        self.change("src/big.py", BIG + "fix_one = 1\nfix_two = 2\n")
        self.accept()
        self.came_back("Still nothing.\nVERDICT: 0 blocking", "a1")
        self.assert_merges()

    def test_each_round_of_one_agent_is_its_own_row(self):
        """Criterion 2: by agent and diff, so a second clean verdict on a new diff is kept."""
        self.ready({"src/big.py": BIG})
        self.came_back("VERDICT: 0 blocking", "a1")
        self.change("src/big.py", BIG + "late = 1\n")
        self.came_back("VERDICT: 0 blocking", "a1")
        rows = [row for row in self.verdicts() if row.get("agent") == "a1"]
        self.assertEqual(2, len({row["patch"] for row in rows}), rows)

    def test_the_same_reply_heard_twice_is_one_row(self):
        self.ready({"src/big.py": BIG})
        self.came_back("VERDICT: 0 blocking", "a1")
        reply = self.naming("VERDICT: 0 blocking", self.diff_id())
        self.assertFalse(mergecheck.heard_a_review(self.ctx(), "a1", reply))
        self.assertEqual(1, len(self.verdicts()))

    def test_a_reply_queued_under_the_sendmessage_call_is_recorded(self):
        """Criterion 1: the reviewer was spawned from a script, so no Agent call is in the
        transcript; its SubagentStart named it, and the notification carries its id as the task's."""
        self.ready({"src/big.py": BIG})
        self.brief("a1")
        self.notified("a1", "toolu_sendmessage", self.naming(BLOCKING, self.diff_id()))
        self.assertEqual(1, mergecheck.hear_the_reviews(self.ctx(), str(self.transcript)))
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())

    def test_another_agents_notification_is_not_a_review(self):
        self.ready({"src/big.py": BIG})
        self.brief("a1")
        self.notified("a5", "toolu_other", self.naming("VERDICT: 0 blocking", self.diff_id()))
        self.assertEqual(0, mergecheck.hear_the_reviews(self.ctx(), str(self.transcript)))

    def test_the_transcript_reader_takes_known_agents(self):
        self.notified("a1", "toolu_sendmessage", "VERDICT: 0 blocking on 0123abcd")
        back = subagents.came_back(str(self.transcript), mergecheck.REVIEWER, frozenset({"a1"}))
        self.assertEqual([("a1", "VERDICT: 0 blocking on 0123abcd")], [b[:2] for b in back])
        self.assertEqual([], subagents.came_back(str(self.transcript), mergecheck.REVIEWER))


class TestTheReviewersIdComesFromItsSpawn(ReviewCase):
    def spawned(self, call: str, agent: str) -> None:
        """An Agent call for a reviewer sent to the background, and its result naming the agent."""
        now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        entries = [
            {"type": "assistant", "timestamp": now, "message": {"content": [
                {"type": "tool_use", "id": call, "name": "Agent",
                 "input": {"subagent_type": f"bestpractice:{REVIEWER}", "prompt": "review"}}]}},
            {"type": "user", "timestamp": now,
             "toolUseResult": {"status": "async_launched", "agentId": agent},
             "message": {"content": [{"type": "tool_result", "tool_use_id": call,
                                      "content": "launched"}]}}]
        with self.transcript.open("a", encoding="utf-8") as handle:
            for entry in entries:
                handle.write(json.dumps(entry, separators=(",", ":")) + "\n")

    def test_the_agent_call_s_result_names_the_reviewer(self):
        """#465 review: no brief named it; the transcript's own spawn does."""
        self.spawned("toolu_spawn", "a9")
        self.notified("a9", "toolu_sendmessage", "VERDICT: 0 blocking on 0123abcd")
        back = subagents.came_back(str(self.transcript), mergecheck.REVIEWER)
        self.assertEqual([("a9", "VERDICT: 0 blocking on 0123abcd")], [b[:2] for b in back])

    def test_a_result_for_another_call_names_nobody(self):
        entry = {"toolUseResult": {"agentId": "a9"},
                 "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_other"}]}}
        self.assertEqual(set(), subagents._agent_given(entry, {"toolu_spawn"}))
        self.assertEqual({"a9"}, subagents._agent_given(
            {**entry, "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_spawn"}]}},
            {"toolu_spawn"}))


class TestAVerdictNamesWhatItRead(ReviewCase):
    def test_the_brief_names_the_current_diff(self):
        """Criterion 3."""
        self.ready({"src/big.py": BIG})
        brief = self.brief("a1")
        self.assertIn(f"The current diff of this tree: `{self.diff_id()}`", brief)
        self.assertIn(f"VERDICT: <n> blocking on {self.diff_id()}", brief)

    def test_the_definition_says_when_the_id_is_written(self):
        text = (REPO_ROOT / "plugin" / "agents" / "independent-reviewer.md").read_text(encoding="utf-8")
        self.assertIn("VERDICT: <n> blocking on\n<id>", text)
        self.assertIn("only when you read that diff", text)
        self.assertIn("a review of a plan or a design", text)

    def test_a_plan_reviewer_in_the_tree_does_nothing_to_its_merge(self):
        """Criterion 4: a start is no review, and a verdict with no id counts for nothing."""
        self.ready()
        self.unnamed("The plan misses a step.\nVERDICT: 3 blocking")
        self.assert_merges()
        self.assertEqual([], self.verdicts())

    def test_a_plan_reviewers_clean_verdict_is_no_code_review(self):
        self.ready({"src/big.py": BIG})
        self.unnamed("The plan holds.\nVERDICT: 0 blocking")
        self.assertIn(mergecheck.UNREVIEWED, self.refused())

    def test_a_verdict_naming_a_diff_no_brief_handed_out_counts_for_nothing(self):
        self.ready({"src/big.py": BIG})
        self.unnamed("VERDICT: 0 blocking on deadbeef")
        self.assertIn(mergecheck.UNREVIEWED, self.refused())


class TestABlockingVerdictHoldsTheFix(ReviewCase):
    def test_a_small_fix_with_no_new_review_is_held(self):
        self.ready()
        self.came_back(BLOCKING, "a1")
        self.change("src/app.py", "x = 2\n")
        self.accept()
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())

    def test_the_continued_reviewers_clean_verdict_on_the_fix_lets_it_through(self):
        self.ready()
        self.came_back(BLOCKING, "a1")
        self.change("src/app.py", "x = 2\n")
        self.accept()
        self.came_back("Fixed.\nVERDICT: 0 blocking", "a1")
        self.assert_merges()

    def test_the_founders_word_after_it_was_shown_merges_past_it(self):
        self.ready()
        self.came_back(BLOCKING, "a1")
        self.change("src/app.py", "x = 2\n")
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())
        self.accept()
        self.assert_merges()


class TestACleanVerdictClearsOnlyItsOwnDiff(ReviewCase):
    """#465 review: a clean verdict on another commit of the line cleared a blocking one."""

    def test_clean_on_an_unpushed_fix_leaves_the_pushed_head_blocked(self):
        self.ready({"src/big.py": BIG})
        pushed = git(["rev-parse", "HEAD"], self.repo).strip()
        git(["update-ref", "refs/remotes/origin/feat/x", pushed], self.repo)
        self.came_back(BLOCKING, "a1")
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())
        self.change("src/big.py", BIG + "fixed = 1\n")
        self.came_back("Fixed.\nVERDICT: 0 blocking", "a1")
        record = pullrequest.outstanding(self.ctx())[0]
        self.assertEqual(pushed, mergecheck.head_of(self.ctx(), record, "feat/x"))
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())

    def test_a_late_clean_verdict_on_an_earlier_commit_leaves_the_current_one_blocked(self):
        self.ready({"src/big.py": BIG})
        self.brief("a1")
        earlier = self.diff_id()
        self.change("src/big.py", BIG + "more = 1\n")
        self.accept()
        self.came_back(BLOCKING, "a2")
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())
        mergecheck.heard_a_review(self.ctx(), "a1", "VERDICT: 0 blocking on " + earlier, time.time() + 5)
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())


class TestStartsAreKeptByDiff(ReviewCase):
    def test_a_start_is_kept_under_its_diff_with_branch_and_head(self):
        """Criterion 5: for the delta review's head (0154)."""
        self.ready({"src/big.py": BIG})
        self.brief("a1")
        held = store.read_json(mergecheck._reviews_file(self.ctx(), "feat/x"), default={})
        started = mergecheck._kept(held, mergecheck.STARTED)
        patch = mergecheck.patch_of(self.ctx(), mergecheck._record_here(self.ctx()), "HEAD")
        self.assertEqual({"branch": "feat/x", "head": self.ctx().head, "agents": ["a1"]}, started[patch])
        self.assertNotIn("patches", held)

    def test_attribution_by_the_tree_is_gone(self):
        for name in ("_started_on", "_began_at_head", "_a_verdict", "_reviewed"):
            self.assertFalse(hasattr(mergecheck, name), name)


class TestTheRefusalAsksForTheSameReviewer(ReviewCase):
    def test_it_says_continue_the_same_one(self):
        """Criterion 6."""
        self.ready({"src/big.py": BIG})
        self.came_back("VERDICT: 0 blocking", "a1")
        self.change("src/big.py", BIG + "late = 1\n")
        self.accept()
        said = self.refused()
        self.assertIn("Continue the same `independent-reviewer` with SendMessage", said)
        self.assertNotIn("not the earlier one resumed", said)

    def test_after_a_blocking_one_too(self):
        self.ready()
        self.came_back(BLOCKING, "a1")
        self.assertIn("continue the same `independent-reviewer` with SendMessage", self.refused())


class TestTheRepair(ReviewCase):
    def old_record(self, verdict: dict) -> None:
        """A reviews file as 2.28 kept it: started diffs, starts by agent, a verdict naming none."""
        store.write_json(mergecheck._reviews_file(self.ctx(), "feat/x"), {
            "branch": "feat/x", "patches": [verdict["patch"]],
            mergecheck.STARTED: {"a0": {"patch": verdict["patch"], "head": verdict["head"]}},
            mergecheck.VERDICTS: {"a0": verdict}})

    def current(self) -> dict:
        patch = mergecheck.patch_of(self.ctx(), mergecheck._record_here(self.ctx()), "HEAD")
        return {"patch": patch, "head": self.ctx().head, "at": time.time()}

    def test_an_old_clean_verdict_counts_for_nothing_and_the_merge_asks_one_round_more(self):
        self.ready({"src/big.py": BIG})
        self.old_record({**self.current(), "blocking": 0})
        said = migrate._reviews_name_their_diff(self.ctx())
        self.assertIn("one more round", said)
        held = store.read_json(mergecheck._reviews_file(self.ctx(), "feat/x"), default={})
        self.assertNotIn("patches", held)
        self.assertEqual({}, held[mergecheck.STARTED])
        self.assertEqual(1, len(held[mergecheck.VERDICTS]), "verdict rows are kept")
        self.assertIn(mergecheck.UNREVIEWED, self.refused())

    def test_an_old_blocking_verdict_still_holds(self):
        self.ready()
        self.old_record({**self.current(), "blocking": 1})
        migrate._reviews_name_their_diff(self.ctx())
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())

    def test_it_runs_once_and_is_a_repair(self):
        self.ready()
        self.old_record({**self.current(), "blocking": 0})
        self.assertTrue(migrate._reviews_name_their_diff(self.ctx()))
        self.assertEqual("", migrate._reviews_name_their_diff(self.ctx()))
        self.assertIn("0071-reviews-name-their-diff", migrate._REPAIRS)
