"""A dialog puts three questions to the founder at most (decision 0119).

«Не больше трёх вопросов, вариант по умолчанию идёт первым.» The count is checked where the call
is made; which option comes first is the session's to write, and the refusal says how.
"""

from __future__ import annotations

from helpers import RepoCase

from claude_bestpractice import founder


def question(i: int) -> dict:
    return {"question": f"Вопрос {i}?", "header": f"Q{i}", "multiSelect": False,
            "options": [{"label": "Да (Recommended)", "description": ""},
                        {"label": "Нет", "description": ""}]}


class TestADialogAsksThreeAtMost(RepoCase):
    def ask(self, count: int):
        return self.run_hook("pre-tool", {
            "session_id": "S", "hook_event_name": "PreToolUse",
            "tool_name": founder.QUESTION_TOOL, "tool_use_id": "toolu_q1",
            "tool_input": {"questions": [question(i) for i in range(count)]}})

    def test_four_questions_are_refused(self):
        proc = self.ask(4)
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)
        reason = self.hook_reason(proc)
        self.assertIn("at most three", reason)
        self.assertIn("(Recommended)", reason)

    def test_three_are_asked(self):
        for count in (1, 3):
            with self.subTest(count=count):
                proc = self.ask(count)
                self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))


if __name__ == "__main__":
    import unittest

    unittest.main()
