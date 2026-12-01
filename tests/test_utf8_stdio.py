"""Claude Code speaks UTF-8 to every hook, and Python on a Russian Windows spoke cp1251 back.

Measured on the founder's machine, Python 3.12 with the cp1251 locale: `prompt-capture` kept
«продолжи всё» as «РїСЂРѕРґРѕР»Р¶Рё РІСЃС‘», on the board and in the title of every card a message
opened; the commit gate counted a 66-character Russian subject as 107; the hooks module read each
`—` of a digest as U+FFFD. `PYTHONIOENCODING=cp1251` makes any machine's Python decode and
encode its pipes the way that one did, so these hold on Linux as well.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from unittest import mock

from helpers import BIN, RepoCase, sid

from claude_bestpractice import migrate, plan, redact, sessions

# No capital И: its second UTF-8 byte, 0x98, is the one cp1251 leaves undefined, and an older
# hook given it raised instead of keeping it wrong.
SAID = "не надо +merge — продолжи всё…"


def as_cp1251_read_it(text: str) -> str:
    return text.encode("utf-8").decode("cp1251")


def as_prompt_capture_kept_it(text: str, truncated: bool = False) -> str:
    """What an older `prompt-capture` stored: the reading, less what `strip_control` drops,
    with its own marker written right after a statement it cut."""
    kept = redact.strip_control(as_cp1251_read_it(text))
    return kept + sessions.TRUNCATED if truncated else kept


def a_cp1251_machine() -> dict:
    env = {key: value for key, value in os.environ.items() if key != "PYTHONUTF8"}
    return {**env, "PYTHONIOENCODING": "cp1251"}


class TestEveryCommandSpeaksUTF8(RepoCase):
    def test_what_a_command_reads_and_writes_comes_through_whole(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import claude_bestpractice; "
                "sys.stdout.write(sys.stdin.read()); sys.stderr.write('—')")
        ran = subprocess.run([sys.executable, "-c", code, str(BIN.parent / "lib")],
                             input=SAID.encode("utf-8"), capture_output=True,
                             env=a_cp1251_machine(), timeout=60)
        self.assertEqual(SAID.encode("utf-8"), ran.stdout)
        self.assertEqual("—".encode("utf-8"), ran.stderr)

    def test_the_founders_message_is_kept_as_they_wrote_it(self):
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                        "source": "startup"})
        event = {"cwd": str(self.repo), "session_id": "s1",
                 "hook_event_name": "UserPromptSubmit", "prompt": SAID}
        subprocess.run([sys.executable, str(BIN / "prompt-capture")],
                       input=json.dumps(event, ensure_ascii=False).encode("utf-8"),
                       capture_output=True, cwd=str(self.repo), env=a_cp1251_machine(),
                       timeout=180, check=True)
        self.assertEqual(SAID, sessions.get(self.ctx(), sid(self.repo, "s1")).task_statement)

    def test_a_listing_of_the_plan_reaches_the_session_whole(self):
        plan.add(self.ctx(), "Починить импорт каталога — пустые цены")
        ran = subprocess.run([sys.executable, str(BIN / "claude-bp-plan"), "list"],
                             capture_output=True, cwd=str(self.repo), env=a_cp1251_machine(),
                             timeout=180, check=True)
        self.assertIn("Починить импорт каталога — пустые цены", ran.stdout.decode("utf-8"))


class TestWhatAnOlderVersionKeptWrongIsPutBack(RepoCase):
    def session_saying(self, statement: str) -> None:
        sessions.adopt(self.ctx(), "s1")
        sessions.touch(self.ctx(), "s1", task_statement=statement)

    def statement_now(self) -> str:
        return sessions.get(self.ctx(), "s1").task_statement

    def repaired(self, page: str = "cp1251") -> list[str]:
        for key in ("0054-mend-words-read-in-the-wrong-code-page",
                    "0055-mend-the-words-0054-left-wrong"):
            migrate._mark(self.ctx(), key, 0, "")
        with mock.patch.object(migrate, "_ansi_code_page", return_value=page):
            return migrate.repair(self.ctx())

    def test_a_task_statement_and_a_card_title(self):
        self.session_saying(as_cp1251_read_it(SAID))
        card = plan.add(self.ctx(), as_cp1251_read_it("у меня пропал чат"))
        changed = self.repaired()
        self.assertEqual(SAID, self.statement_now())
        self.assertEqual("у меня пропал чат", plan.find(self.ctx(), card.id).title)
        self.assertTrue([line for line in changed if "code page" in line], changed)

    def test_a_title_cut_inside_a_character_loses_that_half(self):
        card = plan.add(self.ctx(), as_cp1251_read_it("продолжи")[:-1])
        self.repaired()
        self.assertEqual("продолж", plan.find(self.ctx(), card.id).title)

    def test_russian_written_right_is_left_alone(self):
        for right in ("продолжи всё", "Fix — the login", "café"):
            with self.subTest(right=right):
                self.session_saying(right)
                self.repaired()
                self.assertEqual(right, self.statement_now())

    def test_what_prompt_capture_stored_beside_the_reading(self):
        """A capital Р or Э lost its second byte to `strip_control`, and a long statement
        carried the plugin's own `…`: 0054 read either whole, failed, and left it wrong."""
        for said, truncated in (
            ("Релиз не ставил, сказал Родион", False),
            ("Это надо починить. ЭТО — нет, РФ и ПОРТ", False),
            ("продолжи всё " * 30, True),
        ):
            with self.subTest(said=said[:20]):
                self.session_saying(as_prompt_capture_kept_it(said, truncated))
                self.repaired()
                want = said + sessions.TRUNCATED if truncated else said
                if "ЭТО" in said:
                    want = said.replace("ЭТО", "РТО")  # all capitals: Э is not told from Р
                self.assertEqual(want, self.statement_now())

    def test_a_statement_cut_inside_a_character_before_the_marker(self):
        """`prompt-capture` cut the reading by characters, then added its marker: the half
        pair before it is dropped, not read as a stray Р or С."""
        said = "Сделай релиз и проверь всё"
        for cut in (11, 14, 16, 18):
            with self.subTest(cut=cut):
                kept = redact.strip_control(as_cp1251_read_it(said))[:cut] + sessions.TRUNCATED
                self.session_saying(kept)
                self.repaired()
                got = self.statement_now()
                self.assertTrue(got.endswith(sessions.TRUNCATED), got)
                self.assertTrue(said.startswith(got[:-len(sessions.TRUNCATED)]), got)

    def test_a_few_right_letters_are_no_reading(self):
        """A right Р at the end of a statement took a guessed byte, and the letter after it
        was dropped as a cut: counted as decoded, «РФ» came back as «Р»."""
        for right in ("Deploy to РФ", "Support payments in РФ", "Fix: Ра"):
            with self.subTest(right=right):
                self.session_saying(right)
                self.repaired()
                self.assertEqual(right, self.statement_now())

    def test_a_repair_does_not_say_the_session_is_alive(self):
        self.session_saying(as_cp1251_read_it(SAID))
        before = sessions.get(self.ctx(), "s1").heartbeat_at
        with mock.patch("time.time", return_value=before + 10 * 86400):
            self.repaired()
        self.assertEqual(SAID, self.statement_now())
        self.assertEqual(before, sessions.get(self.ctx(), "s1").heartbeat_at)

    def test_the_code_page_is_the_locales_in_utf8_mode_too(self):
        """`locale.getpreferredencoding` says utf-8 under `PYTHONUTF8=1` on any machine."""
        code = ("import sys; sys.path.insert(0, sys.argv[1]); "
                "from claude_bestpractice import migrate; print(migrate._ansi_code_page())")
        env = {**os.environ, "PYTHONUTF8": "1", "LC_ALL": "C", "LANG": "C"}
        ran = subprocess.run([sys.executable, "-c", code, str(BIN.parent / "lib")],
                             capture_output=True, text=True, env=env, timeout=60)
        if sys.version_info >= (3, 11) or os.name == "nt":
            self.assertNotIn("utf", ran.stdout.lower().replace("-", ""), ran.stderr)

    def test_nothing_is_read_again_where_the_locale_is_utf8(self):
        wrong = as_cp1251_read_it(SAID)
        self.session_saying(wrong)
        self.repaired("UTF-8")
        self.assertEqual(wrong, self.statement_now())
