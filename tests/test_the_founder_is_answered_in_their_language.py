"""The reply the founder reads is in their language, however much English the turn read.

Live incident, 11.12.2026: with `"language": "russian"` in the founder's settings and the Orchestrator style
saying the founder is answered in their language, the main session wrote several final replies in English
after long English agent reports. Nothing read the reply. The Stop gate now does: a reply mostly in Latin
letters, where the language setting names a non-Latin script, goes back once to be said again in it.
Code blocks, backtick spans and paths are not prose. No setting, nothing checked.
"""

from __future__ import annotations

import json

from test_lite_keeps_the_pipeline_and_drops_the_time_costs import LiteCase

SILENT = json.dumps({"continue": True, "suppressOutput": True})
ENGLISH = ("PR 542 merged, and the release workflow on GitHub is running now. I started all three "
           "deferred items: the Windows update, trimming the tests split between two agents, and the "
           "agent tree cleanup. These three items go into the next release, which I will report on.")
RUSSIAN = ("PR 542 влит, релизный процесс на GitHub идёт. Запустил все три отложенные задачи: обновление "
           "на Windows, сокращение тестов двумя агентами и уборку деревьев агентов. Всё это пойдёт в "
           "следующий релиз, о нём отчитаюсь отдельно.")


class TheReplyIsInTheFoundersLanguage(LiteCase):

    def setUp(self) -> None:
        super().setUp()
        self.lite()

    def speaks(self, language: str) -> None:
        self.write(".claude/settings.local.json", json.dumps({"language": language}))

    def turn_ends(self, said: str):
        return self.run_hook("evidence-gate-after-the-turn", {
            "session_id": "S", "hook_event_name": "Stop", "stop_hook_active": False,
            "last_assistant_message": said})

    def test_a_reply_in_their_language_ends_the_turn(self):
        self.speaks("russian")
        proc = self.turn_ends(RUSSIAN)
        self.assertEqual((0, SILENT), (proc.returncode, proc.stdout), proc.stderr)

    def test_a_reply_in_english_goes_back_once(self):
        self.speaks("russian")
        sent_back = self.turn_ends(ENGLISH)
        self.assertEqual(2, sent_back.returncode, sent_back.stdout)
        self.assertIn('"russian"', sent_back.stderr)
        again = self.turn_ends(ENGLISH)
        self.assertEqual((0, SILENT), (again.returncode, again.stdout), again.stderr)
        self.assertEqual(2, self.turn_ends(ENGLISH).returncode)

    def test_code_and_paths_are_not_read_as_prose(self):
        self.speaks("russian")
        code = "```python\n" + "def restate(reply: str) -> str:\n    return reply.strip()\n" * 8 + "```"
        said = (f"Готово, правка в `plugin/lib/claude_bestpractice/quick.py`, ветка "
                f"worktree-agent-ad90d0a1ca9290364, путь /home/user/dev/claude-bestpractice/plugin/bin.\n"
                f"{code}\nТесты прошли.")
        proc = self.turn_ends(said)
        self.assertEqual((0, SILENT), (proc.returncode, proc.stdout), proc.stderr)

    def test_no_language_setting_checks_nothing(self):
        proc = self.turn_ends(ENGLISH)
        self.assertEqual((0, SILENT), (proc.returncode, proc.stdout), proc.stderr)
