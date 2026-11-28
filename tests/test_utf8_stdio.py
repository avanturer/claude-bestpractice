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

from claude_bestpractice import migrate, plan, sessions

# No capital И: its second UTF-8 byte, 0x98, is the one cp1251 leaves undefined, and an older
# hook given it raised instead of keeping it wrong.
SAID = "не надо +merge — продолжи всё…"


def as_cp1251_read_it(text: str) -> str:
    return text.encode("utf-8").decode("cp1251")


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
        with mock.patch("locale.getpreferredencoding", return_value=page):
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
                migrate._mark(self.ctx(), "0054-mend-words-read-in-the-wrong-code-page", 0, "")
                self.repaired()
                self.assertEqual(right, self.statement_now())

    def test_nothing_is_read_again_where_the_locale_is_utf8(self):
        wrong = as_cp1251_read_it(SAID)
        self.session_saying(wrong)
        self.repaired("UTF-8")
        self.assertEqual(wrong, self.statement_now())
