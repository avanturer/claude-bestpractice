"""A spawn goes as the call makes it, and how each spawn stands is read off the transcript.

Driven through the real `pre-tool` executable rather than the module, because the harness
sends the spawn to a PreToolUse hook only where the matcher carries `Agent`.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from helpers import (BIN, RepoCase, a_transcript, harness_matches, reported, sid, spawn_result,
                     spawned)

from claude_bestpractice import hostos, sessions, subagents


class SpawnCase(RepoCase):
    def gate(self, tool_input: dict, session_id: str = "s1", **event) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(BIN / "pre-tool")],
            input=json.dumps({
                "cwd": str(self.repo),
                "session_id": session_id,
                "hook_event_name": "PreToolUse",
                "tool_name": "Agent",
                "tool_input": tool_input,
                **event,
            }),
            capture_output=True,
            text=True,
            cwd=str(self.repo),
            timeout=120,
        )

    def start(self, session_id: str = "s1") -> None:
        subprocess.run(
            [sys.executable, str(BIN / "session-start")],
            input=json.dumps({
                "cwd": str(self.repo),
                "session_id": session_id,
                "hook_event_name": "SessionStart",
                "source": "startup",
            }),
            capture_output=True, text=True, cwd=str(self.repo), timeout=120,
        )

    def decision(self, result: subprocess.CompletedProcess) -> tuple[str, str]:
        if not result.stdout.strip():
            return "", ""
        payload = json.loads(result.stdout).get("hookSpecificOutput", {})
        return payload.get("permissionDecision", ""), payload.get("permissionDecisionReason", "")

    def record(self, session_id: str = "s1"):
        return sessions.get(self.ctx(), sid(self.repo, session_id))


class ASpawnIsNotRefused(SpawnCase):
    """Claude Code decides what a spawn runs on and how many a turn starts (decision 0145): the
    call's `model`, the definition, `CLAUDE_CODE_SUBAGENT_MODEL`, the founder's global
    defaults. 101 refusals of a spawn naming no model in a month were right none of the time."""

    def test_a_spawn_naming_no_model_goes_through(self):
        self.start()
        for kind in ("general-purpose", "Explore", "fork"):
            with self.subTest(kind=kind):
                self.assertNotEqual("deny", self.decision(self.gate({"subagent_type": kind,
                                                                     "prompt": "look"}))[0])

    def test_a_role_called_on_another_model_or_effort_goes_through(self):
        self.start()
        self.write(".claude/agents/implementer.md",
                   "---\nname: implementer\nmodel: opus\neffort: xhigh\n---\nBuild it.\n")
        said = self.decision(self.gate({"subagent_type": "implementer", "model": "sonnet",
                                        "effort": "max", "prompt": "build"}))
        self.assertNotEqual("deny", said[0], said[1])

    def test_a_turn_starts_as_many_as_it_asks_for(self):
        self.start()
        said = [self.decision(self.gate({"subagent_type": "Explore", "prompt": f"find {i}"}))
                for i in range(6)]
        self.assertEqual([], [why for verdict, why in said if verdict == "deny"])


class HowASpawnStandsIsReadOffTheTranscript(unittest.TestCase):
    """The shapes Claude Code 2.1.322 wrote for a spawn and its end (#316, #318)."""

    def setUp(self):
        self.where = Path(tempfile.mkdtemp(prefix="claude-bestpractice-spawns-"))
        self.addCleanup(hostos.remove_tree, self.where)
        self.now = time.time()

    def read(self, *entries: dict, since: float = 0.0) -> dict:
        path = a_transcript(self.where / "chat.jsonl", *entries)
        return {call: how for call, (how, _, _) in subagents.standing(str(path), since).items()}

    def test_a_call_that_came_back_an_error_never_started(self):
        self.assertEqual({"c1": subagents.NEVER_STARTED},
                         self.read(spawned("c1", self.now), spawn_result("c1", self.now, error=True)))

    def test_an_agent_sent_to_the_background_is_at_work_until_it_reports(self):
        launched = [spawned("c1", self.now), spawn_result("c1", self.now, agent="a1")]
        self.assertEqual({"c1": subagents.AT_WORK}, self.read(*launched))
        self.assertEqual({"c1": subagents.BACK}, self.read(*launched, reported("c1", self.now)))

    def test_a_report_filed_before_the_result_that_launched_it_still_counts(self):
        self.assertEqual({"c1": subagents.BACK}, self.read(
            spawned("c1", self.now), reported("c1", self.now), spawn_result("c1", self.now, agent="a1")))

    def test_an_agent_in_the_foreground_is_at_work_until_its_answer(self):
        self.assertEqual({"c1": subagents.AT_WORK}, self.read(spawned("c1", self.now)))
        self.assertEqual({"c1": subagents.BACK},
                         self.read(spawned("c1", self.now), spawn_result("c1", self.now)))

    def test_the_old_name_of_the_tool_is_a_spawn_too(self):
        call = spawned("c1", self.now)
        call["message"]["content"][0]["name"] = "Task"
        self.assertEqual({"c1": subagents.AT_WORK}, self.read(call))

    def test_only_a_queued_notification_is_a_report(self):
        """A message that quotes one, or the queue taking one off, ends no agent."""
        quoted = {**reported("c1", self.now), "content": "see <tool-use-id>c1</tool-use-id>"}
        removed = {**reported("c1", self.now), "operation": "remove"}
        launched = [spawned("c1", self.now), spawn_result("c1", self.now, agent="a1")]
        self.assertEqual({"c1": subagents.AT_WORK}, self.read(*launched, quoted, removed))

    def test_a_spawn_from_before_since_is_not_read(self):
        self.assertEqual({"c2": subagents.AT_WORK}, self.read(
            spawned("c1", self.now - 60), spawned("c2", self.now), since=self.now - 1))

    def test_what_an_agent_at_work_was_sent_to_do_is_named_on_one_line(self):
        path = a_transcript(self.where / "chat.jsonl",
                            spawned("c1", self.now, "fix\nthe   parser"),
                            spawned("c2", self.now, "write the docs"),
                            spawn_result("c2", self.now, agent="a2"))
        self.assertEqual(["fix the parser", "write the docs"], subagents.at_work(str(path)))
        self.assertEqual(["fix the parser"], subagents.at_work(str(path), but="a2"))

    def test_a_transcript_that_cannot_be_read_holds_no_spawn(self):
        self.assertEqual({}, subagents.standing(str(self.where / "missing.jsonl")))


class WhatASpawnCameBackWithIsReadOffTheTranscript(unittest.TestCase):
    """The reviewer's verdict, wherever the harness wrote it (#426): a foreground spawn's in its
    call's result, a background one's in the notification queued when it ended."""

    REVIEWER = "bestpractice:independent-reviewer"

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name) / "s1.jsonl"

    def reviewer(self, call: str, at: float) -> dict:
        entry = spawned(call, at, "review the diff")
        entry["message"]["content"][0]["input"]["subagent_type"] = self.REVIEWER
        return entry

    def test_a_foreground_reply_and_a_background_one_are_both_read(self):
        now = time.time()
        answered = spawn_result("toolu_1", now)
        answered["toolUseResult"] = {"status": "completed", "agentId": "a1",
                                     "content": [{"type": "text", "text": "VERDICT: 2 blocking"}]}
        ended = reported("toolu_2", now + 2, agent="a2")
        ended["content"] = ended["content"].replace(
            "</task-notification>", "<result>VERDICT: 0 blocking</result>\n</task-notification>")
        a_transcript(self.path, self.reviewer("toolu_1", now), answered,
                     self.reviewer("toolu_2", now + 1), spawn_result("toolu_2", now + 1, agent="a2"),
                     ended)
        back = subagents.came_back(str(self.path), "independent-reviewer")
        self.assertEqual([("a1", "VERDICT: 2 blocking"), ("a2", "VERDICT: 0 blocking")],
                         [(agent, said) for agent, said, _ in back])

    def test_another_kind_of_agent_and_a_launch_are_no_reply(self):
        now = time.time()
        a_transcript(self.path, spawned("toolu_1", now), spawn_result("toolu_1", now),
                     self.reviewer("toolu_2", now), spawn_result("toolu_2", now, agent="a2"))
        self.assertEqual([], subagents.came_back(str(self.path), "independent-reviewer"))

    def test_a_reply_is_its_text_and_a_launch_has_none(self):
        self.assertEqual("one\ntwo", subagents.said(
            {"content": [{"type": "text", "text": "one"}, {"type": "image"},
                         {"type": "text", "text": "two"}]}))
        self.assertEqual("", subagents.said(
            {"status": "async_launched", "prompt": "End with VERDICT: 0 blocking"}))


class TheFoundersDefaultsSayWhatIsEnforced(unittest.TestCase):
    """Issue #428: delegation was marked enforced, planner first on every risky path included,
    and nothing refused a session writing a payments module itself."""

    def test_the_planner_before_code_is_called_advisory(self):
        from helpers import REPO_ROOT

        text = (REPO_ROOT / "plugin" / "skills" / "founder-defaults" / "SKILL.md").read_text(
            encoding="utf-8")
        section = text.split("## Delegating to a subagent", 1)[1].split("\n## ", 1)[0]
        self.assertNotIn("**[enforced]**", section.splitlines()[0])
        planner = next(line for line in section.splitlines() if "bestpractice:planner" in line)
        self.assertIn("[advisory]", planner)


class TheMatcherCarriesTheTool(unittest.TestCase):
    def test_hooks_json_sends_the_spawn_to_the_gate(self):
        """The rule is worth nothing if the harness never calls the hook for `Agent`."""
        hooks = json.loads((BIN.parent / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        matcher = hooks["hooks"]["PreToolUse"][0]["matcher"]
        for name in subagents.SPAWN_TOOLS:
            self.assertTrue(harness_matches(matcher, name), name)


if __name__ == "__main__":
    unittest.main()


class TheAgentIsToldItsCard(SpawnCase):
    """An agent was handed a task and nothing of the work it is part of: the files the session's
    finish measures drift against were invisible to it (decision 0078)."""

    def brief(self) -> str:
        proc = subprocess.run(
            [sys.executable, str(BIN / "subagent-brief")],
            input=json.dumps({"cwd": str(self.repo), "session_id": "s1", "agent_id": "a1",
                              "hook_event_name": "SubagentStart", "agent_type": "general-purpose"}),
            capture_output=True, text=True, cwd=str(self.repo), timeout=60,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout).get("hookSpecificOutput", {}).get("additionalContext", "") \
            if proc.stdout.strip() else ""

    def test_the_card_of_the_session_that_started_it_is_in_its_brief(self):
        self.start()
        card = self.claim_a_task("s1", "src/invoice.py")
        body = self.brief()
        # Named as the session's, one card as of several: the hook is not told what an agent was
        # sent to do (card 0169).
        self.assertIn(f"The session that started this agent holds card {card.id}", body)
        self.assertNotIn("works under card", body)
        self.assertIn("src/invoice.py", body)

    def test_it_is_told_where_the_cards_spec_is_read(self):
        """Every role is pointed at one place for the spec, the card (#447), however many files
        the card names: the line comes after the cut a long card takes."""
        self.start()
        card = self.claim_a_task("s1", ",".join(f"src/module_{n}/a_long_file_name.py"
                                                for n in range(20)))
        self.assertIn(f"claude-bp-plan show {card.id}", self.brief())

    def test_a_session_that_holds_no_card_hands_none(self):
        self.start()
        brief = self.brief()
        self.assertNotIn("works under card", brief)
        self.assertNotIn("holds card", brief)
