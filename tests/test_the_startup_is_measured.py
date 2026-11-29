"""A session's start is measured from its transcript, and what this plugin adds to it fits one
budget (decision 0115, #392-#397).

The plugin counted its own 400 tokens and the founder's rule files, and saw under a third of an
85,000-token first request: the skill listing, the MCP servers' instructions and its own
session-start lines, 8.2 KB of them, went uncounted.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, RepoCase


def _row(kind: str, **attachment) -> str:
    return json.dumps({"type": "attachment", "timestamp": "2026-11-28T10:00:00.000Z",
                       "attachment": {"type": kind, **attachment}})


def _answer(**usage) -> str:
    return json.dumps({"type": "assistant", "timestamp": "2026-11-28T10:00:05.000Z",
                       "message": {"usage": usage, "content": []}})


def _start(*extra: str) -> list[str]:
    """A session's first rows as Claude Code 2.1.330 writes them, then its first answer."""
    board = json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                               "additionalContext": "доска " * 50}})
    return [
        _row("hook_success", hookEvent="SessionStart", command="bin/session-start", stdout=board),
        _row("hook_success", hookEvent="SessionStart", command="echo hi", stdout="plain words\n"),
        _row("skill_listing", isInitial=True, names=["deploy", "ship-local", "growth:aso"],
             content="- deploy: ship it\n- ship-local (ship): open a pull request\n"
                     "- growth:aso: store listings\n"),
        _row("mcp_instructions_delta", addedNames=["claude.ai Consensus"], addedBlocks=["x" * 300]),
        _row("instructions", files=[{"path": "/r/CLAUDE.md", "type": "Project", "content": "y" * 900}]),
        _row("deferred_tools_delta", addedLines=["mcp__claude_ai_Consensus__search", "WebSearch"]),
        *extra,
        _answer(input_tokens=10, cache_creation_input_tokens=20_000, cache_read_input_tokens=5_000),
    ]


class StartupCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.home = self.tmp / "home"
        patcher = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": ""})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("CLAUDE_CONFIG_DIR")

    def transcript(self, name: str, rows: list[str]) -> Path:
        key = re.sub(r"[^A-Za-z0-9]", "-", self.repo.resolve().as_posix())
        path = self.home / ".claude" / "projects" / key / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return path

    def _crowd(self) -> None:
        from claude_bestpractice import attempts, board, plan

        ctx = self.ctx()
        for n in range(12):
            attempts.record(ctx, f"подход {n}", "не сработало, потому что " * 6, [f"src/m{n}.py"])
            board.add_open_item(ctx, f"item-{n}", f"открытый вопрос {n} про модуль " * 5,
                                ctx.branch, "s0", [])
        for n in range(12):
            plan.add(ctx, f"задача {n}: " + "описание " * 8, paths=[f"src/t{n}.py"], done_when="x")


class TestTheFirstRequestIsItemised(StartupCase):
    def test_each_part_is_read_off_the_rows_before_the_first_answer(self):
        from claude_bestpractice import startup

        found = startup.read(self.transcript("s1", _start()))
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(found.total_tokens, 25_010)
        self.assertEqual([command for command, _size in found.hooks], ["bin/session-start", "echo hi"])
        # The board's JSON is counted as what it adds, Cyrillic at two bytes a letter.
        self.assertEqual(found.hooks[0][1], len(("доска " * 50).encode("utf-8")))
        named = dict(found.skills)
        self.assertEqual(set(named), {"deploy", "ship-local", "growth:aso"})
        self.assertGreater(named["ship-local"], 0, "an aliased line is found by its name")
        self.assertEqual(found.servers, [("claude.ai Consensus", 300)])
        self.assertEqual(found.instructions, [("/r/CLAUDE.md", 900)])
        self.assertEqual(found.deferred[0], 2)

    def test_a_file_this_cannot_read_as_a_start_is_no_start(self):
        from claude_bestpractice import startup

        no_listing = [row for row in _start() if '"skill_listing"' not in row]
        self.assertIsNone(startup.read(self.transcript("s2", no_listing)))
        self.assertIsNone(startup.read(self.transcript("s3", _start()[:-1])), "no answer yet")

    def test_the_newest_start_is_the_one_reported(self):
        from claude_bestpractice import startup

        old = self.transcript("old", _start())
        os.utime(old, (time.time() - 3600, time.time() - 3600))
        self.transcript("new", _start())
        found = startup.latest(self.ctx(), self.home)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(found.session, "new")


class TestAServerIsCalledOnlyByACall(StartupCase):
    def test_a_call_by_name_or_inside_a_script_counts_and_the_listing_does_not(self):
        from claude_bestpractice import startup

        called = json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "mcp__claude_ai_Exa__web_search_exa", "input": {}},
            {"type": "tool_use", "name": "REPL",
             "input": {"code": "await tools.mcp__plugin_bestpractice_parallel__search({})"}}]}})
        self.transcript("s1", _start(called))
        found = startup.called_servers(self.ctx(), home=self.home)
        self.assertTrue(startup.was_called("claude.ai Exa", found))
        self.assertTrue(startup.was_called("parallel", found), "a plugin's server by its own name")
        self.assertFalse(startup.was_called("claude.ai Consensus", found),
                         "named only by the deferred-tools listing, which every session gets")


class TestATranscriptIsReadOnce(StartupCase):
    def test_an_unchanged_transcript_is_not_read_again_and_a_grown_one_is(self):
        from claude_bestpractice import startup

        call = json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "mcp__claude_ai_Exa__web_search_exa", "input": {}}]}})
        path = self.transcript("s1", _start(call))
        self.assertTrue(startup.was_called("claude.ai Exa", startup.called_servers(self.ctx(), home=self.home)))
        with mock.patch.object(startup, "_called_in", side_effect=AssertionError("read again")):
            self.assertTrue(startup.was_called("claude.ai Exa",
                                               startup.called_servers(self.ctx(), home=self.home)))
        with path.open("a", encoding="utf-8") as handle:
            handle.write(call.replace("claude_ai_Exa", "claude_ai_GitHub") + "\n")
        self.assertTrue(startup.was_called("claude.ai GitHub",
                                           startup.called_servers(self.ctx(), home=self.home)))

    def test_transcripts_are_read_with_the_lock_free(self):
        """A second `claude-bp rules` waited for the lock while the first re-read every changed
        transcript, seconds of a founder's 5.1 GB, and died on `LockTimeout`."""
        from claude_bestpractice import startup, store

        self.transcript("s1", _start())
        calls = store.tier_b(self.ctx(), startup.CALLS_FILE)
        lock = calls.with_suffix(calls.suffix + ".lock")

        def read_beside_another_caller(_path: Path) -> set[str]:
            with store.file_lock(lock, timeout=0.2):
                return {"claude_ai_exa"}

        with mock.patch.object(startup, "_called_in", side_effect=read_beside_another_caller):
            found = startup.called_servers(self.ctx(), home=self.home)
        self.assertTrue(startup.was_called("claude.ai Exa", found))
        self.assertTrue(startup.was_called("claude.ai Exa",
                                           startup.called_servers(self.ctx(), home=self.home)),
                        "what was read outside the lock is still written down")


class TestAListedSkillIsNotGone(StartupCase):
    def test_a_skill_the_newest_session_was_listed_is_loadable_though_no_disk_has_it(self):
        from claude_bestpractice import skilluse

        ctx = self.ctx()
        skilluse.counting(ctx)
        # From a file: one loaded from none is never gone (#433), listed or not.
        skilluse.used(ctx, "update-config", path="/elsewhere/update-config/SKILL.md")
        self.assertIn("update-config", [name for name, _where in skilluse.vanished(ctx, [])])
        self.assertEqual(skilluse.vanished(ctx, [], frozenset({"update-config"})), [])


class TestTheBoardFitsItsBudget(StartupCase):
    def test_whole_parts_go_least_needed_first_and_the_board_says_where_they_are(self):
        from claude_bestpractice import board

        self._crowd()
        # A budget smaller than this crowd needs, the board's own caps keeping each part short.
        shown = board.render(self.ctx(), self.session_record("s1"), [], 0, {}, budget=1_400)
        self.assertLessEqual(board.size(shown), 1_400)
        self.assertIn("health:", shown.splitlines()[-1])
        self.assertIn("left off for room: what was tried here (`claude-bp-attempt list`)", shown)
        self.assertNotIn("ALREADY TRIED", shown)

    def test_a_session_start_with_everything_to_say_stays_inside_the_budget(self):
        from claude_bestpractice import board

        self._crowd()
        proc = self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                               "source": "startup"})
        body = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertLessEqual(board.size(body), board.SESSION_START_BYTES)


class TestWhatIsSaidOnceIsNeverHeldBack(StartupCase):
    def test_a_card_filed_and_a_refresh_are_said_at_the_start_they_happened(self):
        """Each is true at one start only. In the rotation they came last among the notices
        never shown, were left off for room, and no later start had them to show."""
        from claude_bestpractice import board, store

        from test_a_skill_followed_as_written import BROKEN

        self._crowd()
        self.write(".claude/skills/stack/SKILL.md", BROKEN)
        ctx = self.ctx()
        store.write_json(store.tier_b(ctx, "auto-mode-denials.json"),
                         [{"tool": "Bash", "detail": "rm -rf build"}] * 4)
        proc = self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                               "source": "startup"})
        body = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("auto-mode policy: refreshed", body)
        self.assertIn("cannot be followed as written", body)
        self.assertLessEqual(board.size(body), board.SESSION_START_BYTES)
        left = " ".join(board.notices_left_off(ctx))
        self.assertNotIn("auto-mode policy", left)
        self.assertNotIn("cannot be followed", left)


class TestNoticesTakeTurns(StartupCase):
    def test_a_notice_left_off_is_shown_next_and_listed_meanwhile(self):
        from claude_bestpractice import board

        ctx = self.ctx()
        first, second = "\nТРЕТЬЕ: " + "а" * 200, "\nAUTO MODE REFUSED 20 call(s): " + "b" * 200
        room = board.size(first) + 230
        shown = board.fit_notices(ctx, [first, second], room, now=100.0)
        self.assertIn(first, shown)
        self.assertNotIn(second, shown)
        self.assertIn("1 more notice(s)", shown)
        self.assertEqual(board.notices_left_off(ctx), [second.strip()])
        # The count in it moved; it is the same notice, and its turn has come.
        again = board.fit_notices(ctx, [first, second.replace("20", "21")], room, now=200.0)
        self.assertIn(second.replace("20", "21"), again)
        self.assertNotIn(first, again)

    def test_a_notice_that_stopped_holding_is_forgotten(self):
        from claude_bestpractice import board, store

        ctx = self.ctx()
        board.fit_notices(ctx, ["\nTREE fuddy-a: gone"], 1_000, now=1.0)
        board.fit_notices(ctx, ["\nTREE fuddy-b: gone"], 1_000, now=2.0)
        state = store.read_json(store.tier_b(ctx, board.NOTICES_FILE), default={})
        self.assertEqual(list(state["shown"]), ["TREE fuddy-b"])

    def test_everything_that_fits_is_shown_with_no_line_about_room(self):
        from claude_bestpractice import board

        shown = board.fit_notices(self.ctx(), ["\none: a", "", "\ntwo: b"], 1_000)
        self.assertEqual(shown, "\none: a\ntwo: b")
        self.assertEqual(board.notices_left_off(self.ctx()), [])


def _session_start():
    loader = importlib.machinery.SourceFileLoader("session_start", str(BIN / "session-start"))
    spec = importlib.util.spec_from_loader("session_start", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(os.environ, {"CLAUDE_BESTPRACTICE_NO_HANDOVER": "1"}):
        loader.exec_module(module)
    return module


class TestAPullRequestIsNamedOnce(StartupCase):
    def test_one_the_board_names_is_not_named_again_as_idle(self):
        from claude_bestpractice import config, pullrequest

        start = _session_start()
        shown = [{"number": 1097, "branch": "feat/a"}]
        with mock.patch.object(pullrequest, "on_board", return_value=shown), \
                mock.patch.object(pullrequest, "idle", return_value=[(1097, "feat/a", 12.0),
                                                                     (1001, "feat/b", 30.0)]), \
                mock.patch.object(pullrequest, "branches_without_one", return_value=[]):
            said = start._unfinished_line(self.ctx(), config.load(self.ctx()))
        self.assertIn("PR #1001", said)
        self.assertNotIn("#1097", said)


class TestTheRulesSaySectionsPastTheLine(StartupCase):
    def test_sections_are_counted_by_heading_and_a_fence_is_no_heading(self):
        from claude_bestpractice import rulescope

        fence = "```"
        text = f"---\npaths: []\n---\nintro\n## One\nтекст\n{fence}\n## not a heading\n{fence}\n### Two\nx\n"
        names = [name for name, _size in rulescope.sections(text)]
        self.assertEqual(names, ["(before the first heading)", "One", "Two"])


if __name__ == "__main__":
    unittest.main()
