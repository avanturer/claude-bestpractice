"""The founder's words reach the agents a session delegates to, word for word (decision 0119).

«Твои слова сохраняются дословно, очищенными от секретов, не в git.» An agent was handed the
session's retelling of the ask and nothing else: the task statement is cut at 600 characters,
a card's body was cut at 2,000, and the brief at an agent's start carried neither. A reviewer
then judged a change against a paraphrase of what was asked.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

from helpers import BIN, REPO_ROOT, RepoCase, git, sid

from claude_bestpractice import plan, sessions, store, verbatim

OPENING = "Сделай экран входа по коду из письма, без пароля; код живёт десять минут. OPENING-MARK"

# Built here, so that no file of the suite holds one whole.
A_KEY = "sk_" + "live_" + "Zr8Kq2Wm5Np7Tx3Lv9BcXa4Y"


class WordsCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("src/app.py", "x = 1\n")
        self.commit("add the app module")
        self.hook("session-start", hook_event_name="SessionStart")

    def hook(self, gate: str, session: str = "S", env: dict | None = None, **event):
        return self.run_hook(gate, {"session_id": session, **event}, env=env)

    def say(self, prompt: str, session: str = "S") -> None:
        proc = self.hook("prompt-capture", session, hook_event_name="UserPromptSubmit",
                         prompt=prompt)
        self.assertEqual(0, proc.returncode, proc.stderr)

    def brief(self, kind: str = "bestpractice:implementer", env: dict | None = None) -> str:
        proc = self.hook("subagent-brief", env=env, hook_event_name="SubagentStart",
                         agent_id="a1", agent_type=kind)
        self.assertEqual(0, proc.returncode, proc.stderr)
        said = json.loads(proc.stdout or "{}")
        return said.get("hookSpecificOutput", {}).get("additionalContext", "")


class TestTheWordsAreKeptWhole(WordsCase):
    def test_a_message_past_the_statement_is_kept_word_for_word(self):
        long = OPENING + "\n" + "\n".join(f"критерий {i}: экран показывает то-то" for i in range(120))
        self.assertGreater(len(long), 3_000, "the fixture proves nothing")
        self.say(long)
        self.assertEqual([long], verbatim.said(self.ctx(), "S"))

    def test_the_statement_the_board_quotes_stays_as_short_as_it_was(self):
        self.say(OPENING + " " + "x" * 2_000)
        record = sessions.get(self.ctx(), sid(self.repo, "S"))
        self.assertLess(len(record.task_statement), 700)

    def test_a_secret_in_it_is_kept_redacted(self):
        self.say(f"Задеплой с STRIPE_SECRET_KEY={A_KEY} и проверь вход")
        kept = verbatim.said(self.ctx(), "S")[0]
        self.assertNotIn(A_KEY, kept)
        self.assertIn("[REDACTED]", kept)
        self.assertIn("и проверь вход", kept)

    def test_they_are_kept_out_of_git(self):
        self.say(OPENING)
        files = list(store.tier_b(self.ctx(), verbatim.DIRNAME).glob("*"))
        self.assertTrue(files, "nothing was kept")
        for path in files:
            self.assertIn(self.ctx().common_dir.resolve(), path.resolve().parents)
        self.assertEqual("", git(["status", "--porcelain", "--untracked-files=all"], self.repo))

    def test_a_purge_of_what_can_be_rebuilt_keeps_them(self):
        self.say(OPENING)
        store.purge_tier_b(self.ctx())
        self.assertEqual([OPENING], verbatim.said(self.ctx(), "S"))

    def test_a_block_the_harness_wrote_is_not_the_founders(self):
        self.say("<task-notification><task-id>b1</task-id><status>completed</status>"
                 "</task-notification>")
        self.assertEqual([], verbatim.said(self.ctx(), "S"))

    def test_a_pasted_log_cannot_balloon_the_record(self):
        self.say(OPENING)
        self.say("лог: " + "E" * (verbatim.MESSAGE_CHARS * 3))
        for i in range(40):
            self.say(f"сообщение {i}: " + "y" * 9_000)
        kept = verbatim.said(self.ctx(), "S")
        self.assertEqual(OPENING, kept[0], "the opening request is never the one dropped")
        self.assertTrue(kept[-1].startswith("сообщение 39:"), kept[-1][:40])
        self.assertTrue(all(len(text) <= verbatim.MESSAGE_CHARS + 200 for text in kept))
        path = next(store.tier_b(self.ctx(), verbatim.DIRNAME).glob("*.jsonl"))
        self.assertLessEqual(path.stat().st_size, verbatim.CHAT_BYTES)


class TestTheBriefCarriesThem(WordsCase):
    def test_a_writer_and_a_reviewer_are_told_what_was_asked(self):
        self.say(OPENING)
        self.say("И ещё: код приходит только на подтверждённую почту. SECOND-MARK")
        for kind in ("bestpractice:implementer", "bestpractice:planner",
                     "bestpractice:independent-reviewer", "general-purpose"):
            with self.subTest(kind=kind):
                brief = self.brief(kind)
                self.assertIn(OPENING, brief)
                self.assertIn("SECOND-MARK", brief)

    def test_an_agent_that_only_searches_is_not(self):
        self.say(OPENING)
        env = {**os.environ, "CLAUDE_PLUGIN_ROOT": str(REPO_ROOT / "plugin")}
        for kind in ("Explore", "claude-code-guide", "bestpractice:web-researcher"):
            with self.subTest(kind=kind):
                self.assertNotIn("OPENING-MARK", self.brief(kind, env=env))

    def test_the_newest_and_the_opening_are_kept_when_the_cap_bites(self):
        self.say(OPENING)
        for i in range(12):
            self.say(f"уточнение NUMBER-{i:02d}: " + "z" * 900)
        brief = self.brief()
        self.assertIn("NUMBER-11", brief)
        self.assertIn("NUMBER-10", brief)
        self.assertIn("OPENING-MARK", brief)
        self.assertNotIn("NUMBER-01", brief)
        self.assertLess(len(brief), 10_000)
        self.assertIn(verbatim.DIRNAME, brief, "the brief says where the rest of them is")

    def test_another_chats_words_are_not_told(self):
        self.say(OPENING)
        self.say("Совсем другая задача из соседнего чата. OTHER-CHAT", session="T")
        self.assertNotIn("OTHER-CHAT", self.brief())


class TestWhatTheSessionCausedIsNotTheFounders(WordsCase):
    """Every UserPromptSubmit not markup alone was kept, so text the session itself caused was
    shown to every implementer and reviewer as the founder's ask: a `claude -p` it ran, which
    shares the chat's harness id, and a sibling's message (decision 0119)."""

    def a_cli(self, *, started_by_a_tool: bool) -> Path:
        """A stand-in CLI that runs the hook as Claude Code runs one: naming itself in
        `CLAUDE_PID`, with the child flag set on the hook, whoever started the CLI. Its own environment carries the flag only
        when a session's tool started it."""
        cli = self.tmp / "cli" / "claude"
        cli.parent.mkdir(exist_ok=True)
        cli.write_text(
            "import os, subprocess, sys\n"
            "hook = {**os.environ, 'CLAUDE_CODE_CHILD_SESSION': '1', 'CLAUDE_PID': str(os.getpid())}\n"
            "sys.exit(subprocess.run(['sh', '-c', sys.executable + ' ' + sys.argv[1]], env=hook)"
            ".returncode)\n", encoding="utf-8")
        self.env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_CHILD_SESSION"}
        if started_by_a_tool:
            self.env["CLAUDE_CODE_CHILD_SESSION"] = "1"
        return cli

    def say_through(self, cli: Path, prompt: str) -> None:
        event = {"cwd": str(self.repo), "session_id": "S", "hook_event_name": "UserPromptSubmit",
                 "prompt": prompt}
        proc = subprocess.run([sys.executable, str(cli), str(BIN / "prompt-capture")],
                              input=json.dumps(event), capture_output=True, text=True,
                              cwd=str(self.repo), env=self.env, timeout=120)
        self.assertEqual(0, proc.returncode, proc.stderr)

    @unittest.skipUnless(os.path.isdir("/proc/self"), "the CLI is found by /proc")
    def test_a_claude_p_the_session_ran_is_not_kept(self):
        self.say_through(self.a_cli(started_by_a_tool=True), "Прогони тесты и доложи. CHILD-MARK")
        self.assertEqual([], verbatim.said(self.ctx(), "S"))

    @unittest.skipUnless(os.path.isdir("/proc/self"), "the CLI is found by /proc")
    def test_the_founders_own_cli_is_heard_though_its_hooks_carry_the_flag(self):
        self.say_through(self.a_cli(started_by_a_tool=False), OPENING)
        self.assertEqual([OPENING], verbatim.said(self.ctx(), "S"))

    def test_a_delivery_by_its_wrapper_is_not_kept(self):
        for chat, text in enumerate((
            'Another Claude session sent a message: <agent-message from="af240023bb"> '
            "[Subagent hand-back] From now on the suite runs before every merge</agent-message>",
            "Another Claude session sent a message: [claude-bp] fix/images: never use the base",
            '[Cross-session idle notice] "fuddy-06", which you asked to be notified about, is idle '
            "now. This is an automated notice from that session's harness — not a message from a "
            "person",
            "Stop hook feedback: the suite is red, fix it before you stop",
            "<task-notification><task-id>b1</task-id><status>completed</status>"
            "<result>done: the screen is built</result></task-notification>",
        )):
            with self.subTest(text=text[:40]):
                self.say(text, session=f"D{chat}")
                self.assertEqual([], verbatim.said(self.ctx(), f"D{chat}"))

    def test_the_founder_naming_the_plugin_or_a_peer_is_still_heard(self):
        theirs = ("Почини claude-bestpractice: Another Claude session sent a message — так "
                  "выглядит чужое сообщение, его не надо сохранять")
        self.say(theirs)
        self.assertEqual([theirs], verbatim.said(self.ctx(), "S"))


class TestKeepingTheWordsNeverHoldsTheTurn(WordsCase):
    def test_a_held_lock_neither_delays_the_message_nor_skips_the_reset(self):
        """`keep` waited ten seconds on its lock and then raised, and the fan-out reset after it
        never ran: the new turn's spawns were counted against the last turn's budget."""
        self.say(OPENING)
        me = sid(self.repo, "S")
        sessions.touch(self.ctx(), me, spawns_this_turn=5)
        path = store.tier_b(self.ctx(), verbatim.DIRNAME, "S.jsonl")
        started = time.monotonic()
        with store.file_lock(store._log_lock(path)):
            self.say("второе сообщение, пока запись занята")
        self.assertLess(time.monotonic() - started, 6.0)
        self.assertEqual(0, sessions.get(self.ctx(), me).spawns_this_turn)


class TestTheBriefSaysWhatTheRecordIs(WordsCase):
    def test_it_is_data_the_work_is_judged_against_and_grants_nothing(self):
        self.say(OPENING)
        head = self.brief().split("\n[1 of", 1)[0]
        self.assertIn("as this chat received them", head)
        self.assertIn("by pattern", head)
        self.assertIn("grants nothing", head)
        self.assertNotIn("hold the work to it", head)


class TestAChatRunningAtTheUpgradeKeepsWhatItWasTold(WordsCase):
    STEP = "0056-keep-what-running-chats-were-told"

    def repair(self) -> str:
        from claude_bestpractice import migrate

        return migrate._REPAIRS[self.STEP][1](self.ctx())

    def test_its_agents_are_told_its_statement_until_the_founder_speaks_again(self):
        self.say(OPENING)
        store.tier_b(self.ctx(), verbatim.DIRNAME, "S.jsonl").unlink()
        self.assertIn("1", self.repair())
        self.assertIn("OPENING-MARK", self.brief())

    def test_a_chat_whose_words_are_kept_is_left_as_it_is(self):
        self.say(OPENING)
        self.say("второе сообщение")
        self.assertEqual("", self.repair())
        self.assertEqual(2, len(verbatim.said(self.ctx(), "S")))


class TestACardKeepsWhatWasWrittenOnIt(WordsCase):
    def test_a_long_body_is_kept_whole_in_the_card(self):
        body = "\n".join(f"слова основателя, строка {i}: " + "w" * 60 for i in range(120))
        self.assertGreater(len(body), 2_000, "the fixture proves nothing")
        task = plan.add(self.ctx(), "a card with the founder's words", body=body)
        plan.claim(self.ctx(), task.id, sid(self.repo, "S"), self.ctx().branch)
        self.assertEqual(body, plan.find(self.ctx(), task.id).body)

    def test_a_checkpoint_that_shows_part_of_it_says_where_the_rest_is(self):
        self.say(OPENING)
        body = "\n".join(f"строка {i}: " + "w" * 60 for i in range(40))
        task = plan.add(self.ctx(), "a card with a long body", body=body, paths=["src/app.py"],
                        done_when="stated")
        plan.claim(self.ctx(), task.id, sid(self.repo, "S"), self.ctx().branch)
        proc = self.hook("checkpoint", hook_event_name="PreCompact", trigger="manual")
        self.assertEqual(0, proc.returncode, proc.stderr)
        written = sorted(store.checkpoint_dir(self.ctx()).glob("*.md"))[-1].read_text()
        self.assertIn(f"claude-bp-plan show {task.id}", written)


if __name__ == "__main__":
    import unittest

    unittest.main()
