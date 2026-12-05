"""Card 0183 (#508): the founder's `+merge` sent after the session reported the review's newer
blocking verdict is refused, because the Stop's hand-off had shown an older one.

Live, you_kassa_mcp, PR #77, 05.12 (times UTC): the Stop's hand-off (04:51) listed the
`independent-reviewer`'s "2 blocking" on diff 3bbd356c. A fix was pushed and a reviewer sent to
the background came back "2 blocking" on diff 7446fa7c (05:12). The session described those two
findings to the founder in its own words (08:22); they typed `+merge` (08:24:57); the merge was
refused over the 7446fa7c verdict (08:25:12) and asked for another `+merge`.

The cause: a `+merge` takes off only the findings a hand-off or a refusal listed
(`pullrequest._shown` writes `findings_shown`, `_accept_its_findings` reads it). The hand-off is
said once per pull request; a Stop after it only rewrites the record's `blockers`
(`refresh_blockers`, which `pr-opened` also calls when it hears a verdict). The newer verdict
reached the status line and the board, never `findings_shown`, and was put to the founder only
by the refused merge. The record, as the clone kept it:

    hand-off 04:51  shown [3bbd356c]  blockers [3bbd356c]
    Stop after it   shown [3bbd356c]  blockers [7446fa7c]
    +merge 08:24    accepted [3bbd356c]
    refusal 08:25   shown [7446fa7c]  accepted [3bbd356c]
"""

from __future__ import annotations

import json
import time

import test_a_merge_is_judged_by_its_diff as judged

from claude_bestpractice import pullrequest

BLOCKING = judged.TestTheReviewersVerdictHoldsTheMerge.BLOCKING


class NewerVerdictCase(judged.DiffCase):
    """A pull request of feat/x, green, handed off by the Stop over a blocking verdict on its
    first diff; then a fix, and a reviewer in the background blocking on the new diff."""

    def stop(self):
        return self.gate("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                           "stop_hook_active": False})

    @staticmethod
    def said(proc) -> str:
        return (proc.stdout or "") + (proc.stderr or "")

    def handed_off_over_a_verdict(self) -> str:
        """No word yet; reviewer a1 came back 2 blocking on the diff; the Stop handed the pull
        request off listing that verdict. The id of the diff it named."""
        self.start()
        self.write("src/app.py", "x = 1\n")
        self.commit("the work")
        self.green()
        self.open_a_pr()
        self.came_back(BLOCKING, "a1")
        first = self.diff_id()
        said = self.said(self.stop())
        self.assertIn(f"({first})", said, "the fixture: the hand-off lists the first verdict")
        return first

    def in_the_background(self, agent: str, reply: str) -> None:
        """Reviewer `agent` started on the diff at HEAD and sent to the background, its reply
        naming that diff reaching the chat as a task notification, which no hook is handed: the
        entries Claude Code 2.1.331 writes to the transcript."""
        self.brief(agent)
        reply = self.naming(reply, self.diff_id())
        now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + 1))
        use = f"toolu_{agent}"
        entries = [
            {"type": "assistant", "timestamp": now, "message": {"content": [
                {"type": "tool_use", "id": use, "name": "Agent",
                 "input": {"subagent_type": judged.REVIEWER, "run_in_background": True}}]}},
            {"type": "user", "timestamp": now,
             "toolUseResult": {"isAsync": True, "status": "async_launched", "agentId": agent},
             "message": {"content": [{"type": "tool_result", "tool_use_id": use,
                                      "content": "launched"}]}},
            {"type": "queue-operation", "operation": "enqueue", "timestamp": now,
             "content": "<task-notification>\n"
                        f"<task-id>{agent}</task-id>\n<tool-use-id>{use}</tool-use-id>\n"
                        f"<status>completed</status>\n<result>{reply}</result>\n"
                        "</task-notification>"},
        ]
        with self.transcript.open("a", encoding="utf-8") as handle:
            for entry in entries:
                handle.write(json.dumps(entry, separators=(",", ":")) + "\n")

    def a_newer_verdict(self) -> str:
        """A fix committed, the suite passing on it, and reviewer a2, in the background, came back
        2 blocking on the new diff. The new diff's id."""
        self.change("src/app.py", "x = 2\n")
        self.in_the_background("a2", BLOCKING)
        return self.diff_id()


class TestTheWordAfterTheNewerVerdictWasReportedCounts(NewerVerdictCase):
    def test_the_founders_word_after_the_stop_that_followed_the_newer_verdict_merges(self):
        """Criterion 1, the live sequence through the gates: hand-off over the first verdict, a
        newer blocking verdict, a Stop, then `+merge`. The merge goes through."""
        first = self.handed_off_over_a_verdict()
        newer = self.a_newer_verdict()
        self.assertNotEqual(first, newer, "the fixture: the fix is a new diff")
        self.stop()
        listed = pullrequest.blockers(self.ctx(), "main", "feat/x")
        self.assertTrue(any(f"({newer})" in item for item in listed),
                        f"the fixture: the newer verdict holds the pull request {listed}")
        self.accept()
        self.assert_merges()


class TestTheStopShowsTheNewerVerdict(NewerVerdictCase):
    def test_the_stop_after_a_newer_verdict_says_it_and_says_it_once(self):
        """Criteria 2 and 3: the first Stop after a newer blocking verdict reached a handed-off
        pull request's list says it, naming its diff; the next Stop does not say it again."""
        self.handed_off_over_a_verdict()
        newer = self.a_newer_verdict()
        said = self.said(self.stop())
        self.assertIn(pullrequest.REVIEW_BLOCKING, said)
        self.assertIn(f"({newer})", said)
        self.assertNotIn(f"({newer})", self.said(self.stop()), "said once, not on every Stop")

    def test_a_verdict_that_came_after_a_hand_off_with_none_is_said_too(self):
        """Criterion 2, the same gap from the other side: handed off ready to merge, then a
        reviewer in the background came back blocking. The Stop after it says the verdict."""
        self.start()
        self.write("src/app.py", "x = 1\n")
        self.commit("the work")
        self.green()
        self.open_a_pr()
        self.stop()
        record = pullrequest._records(self.ctx())["feat/x"]
        self.assertTrue(record.get("handed_off_at"), "the fixture: handed off")
        self.in_the_background("a1", BLOCKING)
        said = self.said(self.stop())
        self.assertIn(pullrequest.REVIEW_BLOCKING, said)
        self.assertIn(f"({self.diff_id()})", said)
