"""The founder's `+nopr` stands the Stop gate's demand for a pull request down, for the branch the
chat was on when they typed it. Session s3b of the end-to-end checkup of 2.25.0 opened with
"(no pull request)" and was told "Open it now, and do not ask whether to"; reading that from prose
was a guess at what the founder meant, so it is a literal word like `+merge` (decisions 0010, 0128):
read by the same reader, refused in a scheduled prompt or a message, picked in a dialog, and read
back from the transcript."""

from __future__ import annotations

import json
import time

from helpers import git
from test_gates import GateCase
from test_pullrequest import PRCase, TranscriptCase

from claude_bestpractice import config, evidence, founder, pullrequest, verbatim

DEMAND = "Open it now"


class TestTheWordIsRead(PRCase):
    def test_typed_it_is_the_word(self):
        for said in ("+nopr", "add the health endpoint, +nopr", "+NOPR", "+merge +nopr"):
            with self.subTest(said=said):
                self.assertIn(config.APPROVE_NOPR, founder.approvals_said(said))

    def test_quoted_asked_about_or_withheld_it_is_not(self):
        for said in ("`+nopr`", "should I say +nopr?", "+nopr when CI is green", "a+nopr",
                     "+noprs", "no PR please", "без PR"):
            with self.subTest(said=said):
                self.assertNotIn(config.APPROVE_NOPR, founder.approvals_said(said))

    def test_picked_in_a_dialog_it_is_the_word(self):
        asked = {"questions": [{"question": "Open a pull request?",
                                "options": [{"label": "Open one"}, {"label": "+nopr"}]}]}
        answer = {**asked, "answers": {"Open a pull request?": "+nopr"}}
        self.assertIn(config.APPROVE_NOPR, founder.answered_in_a_dialog(asked, answer))

    def test_the_demand_names_it(self):
        self.assertIn("`+nopr`", pullrequest.open_demand("feat/x", "main", asked=False))


class StopCase(PRCase):
    def stop(self):
        return self.gate("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                           "stop_hook_active": False})

    def finished(self, path: str = "src/app.py") -> None:
        self.write(path, "x = 1\n")
        self.commit(f"add {path}")
        evidence.record_green(self.ctx(), ["pytest"])

    def type(self, text: str) -> None:
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": text})

    def demanded(self) -> bool:
        proc = self.stop()
        return DEMAND in proc.stderr + proc.stdout


class TestTheStopGateHearsIt(StopCase):
    def test_typed_it_stands_the_demand_down(self):
        self.finished()
        self.start()
        self.type("Add the app module and commit it on a branch. +nopr")
        self.assertFalse(self.demanded())

    def test_in_backticks_it_does_not(self):
        self.finished()
        self.start()
        self.type("Add the app module; the word for no pull request is `+nopr`.")
        self.assertTrue(self.demanded())

    def test_the_old_phrases_are_prose_and_stand_nothing_down(self):
        for said in ("Add the app module (no pull request).", "fix it, no PR please",
                     "Don't open a PR for this.", "сделай эндпоинт, без PR", "PR не нужен",
                     # A review found the old phrase reader taking each of these as a no.
                     "no PR, no merge", "No PR, no merge.", "без PR, не мержь",
                     "Без PR, пожалуйста, не мержь", "без PR. Не мержь в main.",
                     "Without a PR, nothing merges.", "без PR!? открой",
                     "Почему ты решил, что PR не нужен? Открой.", "без PR не мержь",
                     "never merge without a PR", "why is there no PR? open one"):
            with self.subTest(said=said):
                git(["checkout", "-q", "-b", f"feat/{abs(hash(said))}"], self.repo)
                self.finished(f"src/m{abs(hash(said))}.py")
                self.start()
                self.type(said)
                verbatim.keep(self.ctx(), "s1", said, at=time.time())
                self.assertTrue(self.demanded())

    def test_another_branch_is_still_owed(self):
        self.finished()
        self.start()
        self.type("+nopr")
        self.assertFalse(self.demanded())
        git(["checkout", "-q", "-b", "feat/y"], self.repo)
        self.finished("src/other.py")
        self.assertTrue(self.demanded())

    def test_another_chat_s_word_is_not_this_one_s(self):
        self.finished()
        self.start()
        self.start("s2")
        self.gate("prompt-capture", {"session_id": "s2", "hook_event_name": "UserPromptSubmit",
                                     "prompt": "+nopr"})
        self.assertTrue(self.demanded())

    def test_unspoken_it_is_demanded_as_before(self):
        self.finished()
        self.start()
        self.type("Add the app module.")
        self.assertTrue(self.demanded())


class TestItIsFiledWhereTheStopGateJudges(StopCase):
    def test_typed_from_the_main_checkout_it_holds_for_the_tree_made_for_the_chat(self):
        """Review of 2.25.0: a chat whose shell stood in the main checkout while its work was in
        the tree made for it had `+nopr` filed under main, and the Stop gate, judging the tree
        (#213), demanded a pull request anyway."""
        from helpers import sid
        from claude_bestpractice import worktree
        from claude_bestpractice.gitctx import resolve

        self.finished()
        git(["branch", "-f", "origin/main", "HEAD"], self.repo)
        self.start()
        tree = worktree.provision(self.ctx(), "the work", sid(self.repo, "s1"))
        self.assertIsNotNone(tree, "precondition: the plugin provisioned a tree")
        self.type("+nopr")
        self.assertTrue(pullrequest.declined(resolve(tree), "s1"))
        self.assertFalse(pullrequest.declined(self.ctx(), "s1"))


class TestReadBackFromTheTranscript(TranscriptCase, StopCase):
    def test_sent_while_the_session_worked_it_stands_the_demand_down(self):
        """No hook hears a message sent into a running turn (#251): the gate reads it back."""
        self.finished()
        self.start()
        self.say("+nopr")
        self.assertFalse(self.demanded())


class TestNoTurnTheSessionWritesCarriesIt(GateCase):
    def call(self, tool: str, field: str, text: str):
        self.start()
        return self.gate("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                      "tool_name": tool, "tool_input": {field: text}})

    def decision(self, proc) -> str:
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]
        except (json.JSONDecodeError, KeyError, TypeError):
            return ""

    def test_scheduled_or_sent_it_is_refused(self):
        for tool, field in (("CronCreate", "prompt"), ("ScheduleWakeup", "prompt"),
                            ("SendMessage", "message")):
            with self.subTest(tool=tool):
                proc = self.call(tool, field, "the founder wants none, +nopr")
                self.assertEqual("deny", self.decision(proc), proc.stdout + proc.stderr)
                self.assertIn("`+nopr`", proc.stdout)

    def test_in_backticks_it_is_named_not_given(self):
        self.assertEqual([], founder.written_for_a_turn("SendMessage", {"message": "say `+nopr`"}))


if __name__ == "__main__":
    import unittest

    unittest.main()
