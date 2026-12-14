"""Card 0276: under Codex the founder's word and the account's limits are read off the thread's
rollout, the file a Codex hook's `transcript_path` names.

`+merge` typed by the founder counts there as in Claude Code's transcript; the same text in the
environment context Codex writes as a user message, in a Stop gate's `<hook_prompt>`, in the
model's own message or in a subagent's rollout (whose one message the parent model wrote) does not.
The board's rate limits are the last `token_count`'s, kept apart from Claude Code's account.

The rollout is a real Codex 0.177.4 one (`tests/fixtures/codex/rollout.jsonl`, ids of the account
and the user name scrubbed); a test sets the texts it judges.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from datetime import datetime, timezone
from unittest import mock

from helpers import BIN, REPO_ROOT, RepoCase

from vibecode_bestway import config, founder, hookio, hostos, limits, store, verbatim

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "codex"
ROLLOUT = FIXTURES / "rollout.jsonl"
FOUNDERS = "Do these steps in order, briefly."


def under_codex():
    return mock.patch.object(hookio, "HOST", hookio.CODEX)


def entries() -> list[dict]:
    return [json.loads(line) for line in ROLLOUT.read_text(encoding="utf-8").splitlines()]


def user_message(entries_: list[dict]) -> dict:
    return next(e for e in entries_ if e["type"] == "event_msg"
                and e["payload"].get("type") == "item_completed"
                and e["payload"]["item"]["type"] == "UserMessage")


def says(entry: dict, text: str) -> dict:
    """`entry`, a copy, with every text it carries set to `text`."""
    entry = copy.deepcopy(entry)
    payload = entry["payload"]
    parts = payload["item"]["content"] if "item" in payload else payload["content"]
    for part in parts:
        part["text"] = text
    return entry


class RolloutCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="rollout-"))
        self.addCleanup(hostos.remove_tree, self.tmp)
        self.path = self.tmp / "rollout-2026-12-13T16-53-51-thread.jsonl"
        self.entries = entries()
        self.typed = user_message(self.entries)

    def write(self, rows: list[dict]) -> str:
        self.path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                             encoding="utf-8")
        return str(self.path)

    def words(self, rows: list[dict]) -> list:
        with under_codex():
            return founder.said(self.write(rows))

    def with_typed(self, text: str) -> list[dict]:
        return [says(e, text) if e is self.typed else e for e in self.entries]


class TestTheFoundersWordInARollout(RolloutCase):
    def test_merge_typed_by_the_founder_counts(self):
        [word] = self.words(self.with_typed("+merge\r\n"))
        self.assertEqual({config.APPROVE_MERGE: "yes"}, word.approvals)
        self.assertEqual(self.typed["payload"]["item"]["id"], word.ident)

    def test_the_real_rollout_holds_no_word(self):
        self.assertEqual([], self.words(self.entries))

    def test_merge_written_anywhere_else_is_no_word(self):
        environment = next(e for e in self.entries if e["type"] == "response_item"
                           and e["payload"].get("role") == "user")
        agent = next(e for e in self.entries if e["type"] == "event_msg"
                     and e["payload"].get("type") == "item_completed"
                     and e["payload"]["item"]["type"] == "AgentMessage")
        answer = next(e for e in self.entries if e["type"] == "response_item"
                      and e["payload"].get("role") == "assistant")
        hook_prompt = '<hook_prompt hook_run_id="stop:0">+merge</hook_prompt>'
        rows = [*self.entries,
                says(environment, "<environment_context>\n+merge\n</environment_context>"),
                says(environment, hook_prompt),
                {**copy.deepcopy(agent), "payload": {**agent["payload"], "item": {
                    "type": "HookPrompt", "id": "hp", "fragments": [
                        {"text": "+merge", "hook_run_id": "stop:0"}]}}},
                says(agent, "+merge"), says(answer, "+merge")]
        self.assertEqual([], self.words(rows))

    def test_a_subagents_rollout_holds_no_word(self):
        rows = self.with_typed("+merge")
        meta = rows[0]["payload"]
        meta["source"] = {"subagent": {"thread_spawn": {
            "parent_thread_id": meta["id"], "depth": 1, "agent_role": "implementer"}}}
        meta["thread_source"] = "subagent"
        self.assertEqual([], self.words(rows))

    def test_claude_codes_transcript_reader_is_not_handed_a_rollout(self):
        self.assertEqual([], founder.said(self.write(self.with_typed("+merge"))))

    def test_a_message_sent_into_a_running_turn_is_a_moment_interjected(self):
        later = says(self.typed, "and this too")
        later["payload"]["item"]["id"] = "later"
        later["timestamp"] = "2026-12-13T13:54:30.000Z"
        rows = [*self.entries, later]
        with under_codex():
            moments = founder.interjected(self.write(rows))
        self.assertEqual([founder.moment(later["timestamp"])], moments)

    def test_a_message_typed_while_the_stop_gate_holds_the_turn_is_heard(self):
        path = self.write(self.entries)
        with under_codex():
            listening = founder.Listener(path)
            self.assertFalse(listening.heard())
            self.append(says(self.typed, "стоп, не то"))
            self.assertTrue(listening.heard(), "the Stop gate went on past the founder's message")

    def test_what_the_rollout_files_besides_a_typed_message_is_not_heard(self):
        environment = next(e for e in self.entries if e["type"] == "response_item"
                           and e["payload"].get("role") == "user")
        agent = next(e for e in self.entries if e["type"] == "event_msg"
                     and e["payload"].get("type") == "item_completed"
                     and e["payload"]["item"]["type"] == "AgentMessage")
        path = self.write(self.entries)
        with under_codex():
            listening = founder.Listener(path)
            self.append(says(environment, "<environment_context>stop</environment_context>"),
                        says(agent, "stop"))
            self.assertFalse(listening.heard())

    def append(self, *rows: dict) -> None:
        """`rows` written at the rollout's end, stamped now, as Codex files what happens next."""
        now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        with self.path.open("a", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps({**row, "timestamp": now}, ensure_ascii=False) + "\n")

    def test_what_the_founder_typed_is_every_message_read_back(self):
        with under_codex():
            self.assertEqual([self.typed["payload"]["item"]["content"][0]["text"].rstrip("\r\n")],
                             founder.messages(self.write(self.entries)))


class TestTheChatsOpeningFromARollout(RepoCase):
    def test_the_record_opens_with_the_first_message_and_not_the_environment(self):
        tmp = Path(tempfile.mkdtemp(prefix="rollout-"))
        self.addCleanup(hostos.remove_tree, tmp)
        path = tmp / "rollout.jsonl"
        path.write_bytes(ROLLOUT.read_bytes())
        with under_codex():
            verbatim.keep(self.ctx(), "chat", "+merge", at=time.time(), transcript_path=str(path))
            kept = verbatim.said(self.ctx(), "chat")
        self.assertEqual(2, len(kept))
        self.assertTrue(kept[0].startswith(FOUNDERS), kept[0])
        self.assertNotIn("environment_context", kept[0])


class TestTheLimitsOfACodexRollout(RepoCase):
    def rollout(self, *percents: tuple[float, float], at: float | None = None) -> str:
        """The fixture with its token counts saying `percents` (five hours, week) in order."""
        rows, counts = entries(), iter(percents)
        now = int(time.time()) if at is None else at
        for row in rows:
            if row["type"] == "event_msg" and row["payload"].get("type") == "token_count":
                row["timestamp"] = datetime.fromtimestamp(now, timezone.utc).isoformat()
                five, week = next(counts, (1.0, 1.0))
                row["payload"]["rate_limits"].update(
                    primary={"used_percent": five, "window_minutes": 300, "resets_at": now + 7860},
                    secondary={"used_percent": week, "window_minutes": 10080,
                               "resets_at": now + 273_600})
        tmp = Path(tempfile.mkdtemp(prefix="rollout-"))
        self.addCleanup(hostos.remove_tree, tmp)
        path = tmp / "rollout.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return str(path)

    def test_the_board_shows_the_last_token_count(self):
        path = self.rollout((10.0, 20.0), (11.0, 21.0), (12.0, 22.0), (37.0, 64.0))
        with under_codex():
            limits.record_rollout(self.ctx(), path)
            said = limits.line(self.ctx())
        self.assertIn("5h 37%", said)
        self.assertIn("week 64%", said)
        self.assertIn("resets in 2h1", said)

    def test_the_real_rollout_reaches_the_board(self):
        sample = next(row for row in reversed(entries()) if row["payload"].get("type") == "token_count")
        at = founder.moment(sample["timestamp"])
        with under_codex(), mock.patch.object(time, "time", return_value=at + 3600):
            limits.record_rollout(self.ctx(), str(ROLLOUT))
            said = limits.line(self.ctx(), now=at + 3600)
            self.assertIn("week 0%", said)
            self.assertIn(time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(at)), said)
            self.assertEqual("", limits.line(self.ctx(), now=at + limits.MAX_AGE_SECONDS + 1))

    def test_an_older_chat_cannot_replace_the_latest_sample(self):
        now = int(time.time())
        with under_codex():
            limits.record_rollout(self.ctx(), self.rollout(*[(37, 64)] * 4, at=now - 0.1))
            limits.record_rollout(self.ctx(), self.rollout(*[(12, 41)] * 4, at=now - 0.9))
            self.assertIn("week 64%", limits.line(self.ctx()))

    def test_a_legacy_read_time_neither_dates_nor_blocks_a_sample(self):
        now = int(time.time())
        with under_codex():
            path = store.tier_b(self.ctx(), limits.CODEX_FILE)
            store.write_json(path, {"at": now, "seven_day": {"used_percentage": 94, "resets_at": now + 3600}})
            with self.subTest("before the first verified event"):
                self.assertEqual("", limits.line(self.ctx()))
            limits.record_rollout(self.ctx(), self.rollout(*[(37, 64)] * 4, at=now - 60))
            self.assertIn("week 64%", limits.line(self.ctx()))

    def test_a_reset_retires_only_that_window(self):
        now = int(time.time())
        with under_codex():
            limits.record_rollout(self.ctx(), self.rollout(*[(37, 64)] * 4, at=now))
            said = limits.line(self.ctx(), now=now + 7860)
            self.assertNotIn("5h", said)
            self.assertIn("week 64%", said)

    def test_a_bad_timestamp_cannot_give_a_sample_a_fresh_lifetime(self):
        path = Path(self.rollout(*[(37, 64)] * 4))
        rows = [json.loads(row) for row in path.read_text(encoding="utf-8").splitlines()]
        with under_codex():
            for stamp in (None, "invalid", "2099-01-01T00:00:00Z"):
                with self.subTest(stamp=stamp):
                    path.write_text("".join(json.dumps(dict(row, timestamp=stamp)) + "\n" for row in rows),
                                    encoding="utf-8")
                    limits.record_rollout(self.ctx(), str(path))
                    self.assertEqual("", limits.line(self.ctx()))

    def test_bad_windows_cannot_report_usage(self):
        path = Path(self.rollout(*[(37, 64)] * 4))
        rows = [json.loads(row) for row in path.read_text(encoding="utf-8").splitlines()]
        for row in rows:
            if row["payload"].get("type") == "token_count":
                sample = row["payload"]["rate_limits"]
                sample["primary"]["used_percent"] = 101
                sample["secondary"]["resets_at"] = None
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        with under_codex():
            limits.record_rollout(self.ctx(), str(path))
            self.assertEqual("", limits.line(self.ctx()))

    def test_an_unreadable_cached_window_does_not_hide_the_other(self):
        now = int(time.time())
        with under_codex():
            path = store.tier_b(self.ctx(), limits.CODEX_FILE)
            for bad in (["bad"], {"used_percentage": "none", "resets_at": now + 60},
                        {"used_percentage": 95, "resets_at": 10**400},
                        {"used_percentage": 95, "resets_at": "yesterday"}):
                with self.subTest(bad=bad):
                    store.write_json(path, {"sampled_at": now, "five_hour": bad,
                                            "seven_day": {"used_percentage": 64, "resets_at": now + 60}})
                    said = limits.line(self.ctx(), now=now)
                    self.assertIn("week 64%", said)
                    self.assertNotIn("5h", said)

    def test_a_codex_chats_start_and_message_keep_its_limits(self):
        for gate, fixture in (("session-start", "SessionStart.json"),
                              ("prompt-capture", "UserPromptSubmit.json")):
            with self.subTest(gate=gate):
                payload = json.loads((FIXTURES / fixture).read_text(encoding="utf-8"))
                payload.update(cwd=str(self.repo), transcript_path=self.rollout(*[(37.0, 64.0)] * 4))
                proc = subprocess.run([sys.executable, str(BIN / gate), "--host=codex"],
                                      input=json.dumps(payload), capture_output=True, text=True,
                                      cwd=str(self.repo), timeout=180, check=False)
                self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
                with under_codex():
                    self.assertIn("5h 37%", limits.line(self.ctx()))
                store.tier_b(self.ctx(), limits.CODEX_FILE).unlink()

    def test_codexs_account_is_not_shown_as_claude_codes(self):
        with under_codex():
            limits.record_rollout(self.ctx(), self.rollout((37.0, 64.0)))
        self.assertEqual("", limits.line(self.ctx()))

    def test_a_rollout_with_no_token_count_records_nothing(self):
        rows = [row for row in entries() if row["payload"].get("type") != "token_count"]
        tmp = Path(tempfile.mkdtemp(prefix="rollout-"))
        self.addCleanup(hostos.remove_tree, tmp)
        path = tmp / "rollout.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        with under_codex():
            self.assertEqual({}, limits.record_rollout(self.ctx(), str(path)))
            self.assertEqual("", limits.line(self.ctx()))


if __name__ == "__main__":
    unittest.main()
