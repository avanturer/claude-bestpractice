"""Which of a chat's agents are still at work, read right (the 2.33 subagent count).

Read off a real 97 MB transcript (Claude Code on Windows, December 2026). Three ways the count
went wrong:

1. Any queued `<task-notification>` carrying the call's id was taken for the agent being back.
   Claude Code also queues an interim one, `completed` in its `<status>` and a `<note>` saying
   the agent "stopped with background work of its own still running" and that "the result below
   may be interim" (13 of 40 agents got one). The chat's agents then read as none at work while
   one ran, and a merge could settle a card under it (the failure of #318).
2. An agent whose final notification never reached the chat's transcript stayed at work until a
   turn ended with no agent at all, though each Stop's `background_tasks` said it had ended.
3. The compaction summary was asked to remember which agents ran; the restore named one that had
   ended and left out one still running. The checkpoint now says which, computed.
"""

from __future__ import annotations

import json
import os
import time
import unittest
import tempfile
from pathlib import Path

from helpers import a_transcript, sid, spawn_result, spawned, stamped

from claude_bestpractice import hostos, store, subagents

from test_gates import GateCase

INTERIM_NOTE = ("This agent stopped with background work of its own still running. It may resume "
                "on its own when that work completes or reports, and the same task-id notifies "
                "again if it does; the result below may be interim.")
FINAL_NOTE = ("A task-notification fires each time this agent stops with no live background "
              "children of its own. The user can send it another message and resume it, so the "
              "same task-id may notify more than once.")


def notified(call: str, at: float, agent: str, status: str | None = "completed",
             interim: bool = False, result: str = "Done.") -> dict:
    """A queued notification of a background agent, in the shape Claude Code wrote it."""
    parts = ["<task-notification>", f"<task-id>{agent}</task-id>",
             f"<tool-use-id>{call}</tool-use-id>",
             f"<output-file>/tmp/tasks/{agent}.output</output-file>"]
    if status is not None:
        parts.append(f"<status>{status}</status>")
    if interim:
        parts += ['<summary>Agent "x" is waiting on its own background work</summary>',
                  f"<note>{INTERIM_NOTE}</note>"]
    else:
        parts += [f'<summary>Agent "x" {status or "ended"}</summary>', f"<note>{FINAL_NOTE}</note>"]
    parts += [f"<result>{result}</result>", "</task-notification>"]
    return {"type": "queue-operation", "operation": "enqueue", "timestamp": stamped(at),
            "content": "\n".join(parts)}


def launched(call: str, at: float, agent: str, said: str) -> list[dict]:
    return [spawned(call, at, said), spawn_result(call, at, agent=agent)]


def running(agent: str, said: str = "look into it") -> dict:
    """An agent as Stop's `background_tasks` lists one still running."""
    return {"id": agent, "type": "subagent", "status": "running", "description": said,
            "agent_type": "general-purpose"}


class AnAgentIsBackOnlyAtItsFinalNotification(unittest.TestCase):
    def setUp(self) -> None:
        self.where = Path(tempfile.mkdtemp(prefix="claude-bestpractice-at-work-"))
        self.addCleanup(hostos.remove_tree, self.where)
        self.now = time.time()

    def how(self, *entries: dict) -> str:
        path = a_transcript(self.where / "chat.jsonl", *entries)
        return {call: how for call, (how, _, _) in subagents.standing(str(path)).items()}["c1"]

    def test_an_interim_notification_keeps_the_agent_at_work(self):
        self.assertEqual(subagents.AT_WORK, self.how(
            *launched("c1", self.now, "a1", "fix the parser"),
            notified("c1", self.now + 1, "a1", interim=True)))

    def test_a_final_notification_after_an_interim_one_releases_it(self):
        self.assertEqual(subagents.BACK, self.how(
            *launched("c1", self.now, "a1", "fix the parser"),
            notified("c1", self.now + 1, "a1", interim=True),
            notified("c1", self.now + 2, "a1")))

    def test_each_final_status_releases_it(self):
        for status in ("completed", "failed", "killed", "stopped"):
            with self.subTest(status=status):
                self.assertEqual(subagents.BACK, self.how(
                    *launched("c1", self.now, "a1", "fix the parser"),
                    notified("c1", self.now + 1, "a1", status=status)))

    def test_a_notification_whose_status_cannot_be_read_keeps_it_at_work(self):
        for status in (None, "running", ""):
            with self.subTest(status=status):
                self.assertEqual(subagents.AT_WORK, self.how(
                    *launched("c1", self.now, "a1", "fix the parser"),
                    notified("c1", self.now + 1, "a1", status=status)))

    def test_the_agents_own_words_about_an_interim_result_do_not_hold_it(self):
        """What the agent wrote is its `<result>`; only the harness's own elements say interim."""
        self.assertEqual(subagents.BACK, self.how(
            *launched("c1", self.now, "a1", "fix the parser"),
            notified("c1", self.now + 1, "a1",
                     result="the result below may be interim; has not reported yet")))

    def test_an_interim_notification_is_no_reply_of_the_agent(self):
        """`came_back` reads a background reviewer's verdict off its notification: an interim
        one is not its last word."""
        entry = spawned("c1", self.now, "review the diff")
        entry["message"]["content"][0]["input"]["subagent_type"] = "bestpractice:independent-reviewer"
        path = a_transcript(self.where / "chat.jsonl", entry,
                            spawn_result("c1", self.now, agent="a1"),
                            notified("c1", self.now + 1, "a1", interim=True,
                                     result="VERDICT: 0 blocking"))
        self.assertEqual([], subagents.came_back(str(path), "independent-reviewer"))


class AStopSaysWhichAgentsStillRun(GateCase):
    """Stop's `background_tasks` is the harness's own list of what still runs for the chat: an
    agent sent off before a Stop that the Stop does not list as running has ended, whether or not
    its notification ever reached the transcript."""

    def setUp(self) -> None:
        super().setUp()
        self.start()
        self.transcript = self.tmp / "chat.jsonl"
        self.sent = time.time() - 60
        a_transcript(self.transcript,
                     *launched("c1", self.sent, "a1", "fix the parser"),
                     *launched("c2", self.sent, "a2", "write the docs"))

    def at_work(self) -> list[str]:
        return subagents.chat_at_work(self.ctx(), sid(self.repo, "s1"), str(self.transcript))

    def test_before_any_stop_both_are_at_work(self):
        self.assertEqual(["fix the parser", "write the docs"], self.at_work())

    def test_an_agent_the_stop_does_not_list_as_running_is_released(self):
        self.stop(transcript_path=str(self.transcript),
                  background_tasks=[running("a2", "write the docs")])
        self.assertEqual(["write the docs"], self.at_work())

    def test_an_agent_sent_after_the_stop_is_not_released_by_it(self):
        self.stop(transcript_path=str(self.transcript),
                  background_tasks=[running("a2", "write the docs")])
        with self.transcript.open("a", encoding="utf-8") as handle:
            for entry in launched("c3", time.time() + 5, "a3", "run the benchmarks"):
                handle.write(json.dumps(entry, separators=(",", ":")) + "\n")
        self.assertEqual(["write the docs", "run the benchmarks"], self.at_work())

    def test_a_stop_that_says_nothing_of_its_tasks_releases_nothing_by_them(self):
        """An older Claude Code sends no `background_tasks`: no list, no authority."""
        subagents.note_the_stop(self.ctx(), sid(self.repo, "s1"), None,
                                transcript_path=str(self.transcript))
        self.assertEqual(["fix the parser", "write the docs"], self.at_work())

    def test_a_stop_from_another_transcript_with_the_same_session_releases_nothing(self):
        """A `claude -p` child inherits the chat's session id and has its own transcript."""
        child = a_transcript(self.tmp / "child.jsonl")
        self.stop(transcript_path=str(child), background_tasks=[running("a9", "its own work")])
        self.assertEqual(["fix the parser", "write the docs"], self.at_work())

    def test_a_childs_settled_stop_with_the_same_session_does_not_settle_the_chat(self):
        """A `claude -p` child's turn the gate lets end with nothing at work is no settle of the
        chat's: a merge would read every agent sent before it as back (#318)."""
        child = a_transcript(self.tmp / "child.jsonl")
        self.stop(transcript_path=str(child), background_tasks=[])
        self.assertEqual(["fix the parser", "write the docs"], self.at_work())

    def test_the_chats_own_settled_stop_settles_its_agents(self):
        """No list from an older Claude Code: the settle alone says every agent is back."""
        self.stop(transcript_path=str(self.transcript))
        self.assertEqual([], self.at_work())

    def test_an_agent_whose_latest_notification_is_interim_is_not_released_by_a_stop(self):
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(notified("c1", self.sent + 1, "a1", interim=True)) + "\n")
        ended = {**running("a1", "fix the parser"), "status": "completed"}
        self.stop(transcript_path=str(self.transcript),
                  background_tasks=[ended, running("a2", "write the docs")])
        self.assertEqual(["fix the parser", "write the docs"], self.at_work())

    def test_old_stop_and_roster_files_are_dropped(self):
        old = time.time() - 30 * 86_400
        kept = [store.tier_b(self.ctx(), subagents.STOPS_DIR, "gone.json"),
                store.tier_b(self.ctx(), subagents.ROSTER_DIR, "gone.json")]
        for path in kept:
            store.write_json(path, {})
            os.utime(path, (old, old))
        subagents.note_the_stop(self.ctx(), sid(self.repo, "s1"), [], transcript_path="t.jsonl")
        self.assertEqual([False, False], [path.exists() for path in kept])

    def test_under_lite_the_stop_is_kept_too(self):
        store.write_json(store.tier_b(self.ctx(), "profile.json"), {"profile": "lite"})
        self.stop(transcript_path=str(self.transcript),
                  background_tasks=[running("a2", "write the docs")])
        self.assertEqual(["write the docs"], self.at_work())


class TheCheckpointNamesTheAgents(GateCase):
    """The summary is told which agents run and which ended, as computed, and asked to remember
    them itself only where they cannot be computed."""

    ASKED = "the agents and background commands still running, by what they were sent to do"

    def setUp(self) -> None:
        super().setUp()
        self.start()
        self.transcript = self.tmp / "chat.jsonl"
        now = time.time() - 60
        a_transcript(self.transcript,
                     *launched("c1", now, "a1", "fix the parser"),
                     notified("c1", now + 1, "a1", interim=True),
                     *launched("c2", now, "a2", "write the docs"),
                     notified("c2", now + 2, "a2"))

    def compacted(self, **event) -> str:
        proc = self.gate("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                        "trigger": "auto", **event})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return proc.stdout

    def test_the_summary_is_told_which_agents_are_at_work_and_which_ended(self):
        told = self.compacted(transcript_path=str(self.transcript))
        running_line = next(line for line in told.splitlines() if "still at work" in line)
        ended_line = next(line for line in told.splitlines() if "ended" in line)
        self.assertIn("fix the parser", running_line)
        self.assertNotIn("write the docs", running_line)
        self.assertIn("write the docs", ended_line)
        self.assertNotIn(self.ASKED, told)

    def test_the_checkpoint_lists_them_for_the_restore(self):
        self.compacted(transcript_path=str(self.transcript))
        written = "".join(path.read_text(encoding="utf-8")
                          for path in store.checkpoint_dir(self.ctx()).glob("*.md"))
        section = written.split("## Agents", 1)[1].split("## ", 1)[0]
        self.assertIn("still at work: fix the parser", section)
        self.assertIn("ended: write the docs", section)

    def test_none_at_work_is_said_as_none(self):
        a_transcript(self.transcript)
        told = self.compacted(transcript_path=str(self.transcript))
        self.assertIn("Agents still at work as this window closes: none", told)

    def test_where_they_cannot_be_computed_the_summary_is_asked_to_keep_them(self):
        told = self.compacted()
        self.assertIn(self.ASKED, told)
        self.assertNotIn("still at work as this window closes", told)


if __name__ == "__main__":
    unittest.main()
