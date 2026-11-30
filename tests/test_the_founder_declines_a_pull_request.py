"""The founder's "no pull request" stands the demand for one down. Session s3b of the end-to-end
checkup of 2.25.0 opened with "(no pull request)", and the Stop gate told it "Open it now, and do not
ask whether to". The words are read as the founder wrote them, the newest that speaks of a pull
request deciding: a later message asking for one turns the demand back on."""

from __future__ import annotations

import time
import unittest

from test_pullrequest import PRCase

from claude_bestpractice import evidence, hookio, pullrequest, sessions, verbatim


class TestTheWordsThatDeclineOne(unittest.TestCase):
    def test_english_and_russian(self):
        for said in ("Add the health endpoint (no pull request).", "fix it, no PR please",
                     "Don't open a PR for this.", "do not create a pull request",
                     "a PR is not needed here", "and no PR for now",
                     "сделай эндпоинт, без PR", "без пулл-реквеста", "не открывай PR",
                     "PR не нужен", "пулреквест не нужен", "не создавай пул реквест"):
            with self.subTest(said=said):
                self.assertTrue(pullrequest.declined([said]))

    def test_words_that_do_not(self):
        for said in ("open a PR when it is green", "fix the PR description", "add tests",
                     "the PR is not merged yet", "открой PR", "", "no problem, carry on",
                     # Review of 2.25.0: insisting on one, or asking where it is, read as a no.
                     "без PR не мержь", "не мержи без PR", "никогда не мержи в main без PR",
                     "never merge without a PR", "why is there no PR? open one",
                     "there is no PR yet?", "I see no PR, where is it",
                     "without a PR I cannot review it"):
            with self.subTest(said=said):
                self.assertFalse(pullrequest.declined([said]))

    def test_a_later_message_asking_for_one_turns_it_back_on(self):
        self.assertFalse(pullrequest.declined(["без PR пока", "теперь открой PR"]))
        self.assertFalse(pullrequest.declined(["no pull request", "ok, open a pull request now"]))

    def test_the_newest_word_decides(self):
        self.assertTrue(pullrequest.declined(["open a PR", "actually, no PR"]))
        self.assertTrue(pullrequest.declined(["no PR", "add a test too"]))


class TestTheStopGateHearsIt(PRCase):
    def stop(self):
        return self.gate("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                           "stop_hook_active": False})

    def finished(self) -> None:
        self.write("src/app.py", "x = 1\n")
        self.commit("add the app module")
        evidence.record_green(self.ctx(), ["pytest"])

    def said(self, text: str) -> None:
        verbatim.keep(self.ctx(), "s1", text, at=time.time())

    def test_a_declined_pull_request_is_not_demanded(self):
        self.finished()
        self.start()
        self.said("Add the app module and commit it on a branch (no pull request).")
        proc = self.stop()
        self.assertNotIn("Open it now", proc.stderr + proc.stdout)

    def test_asked_for_later_it_is_demanded(self):
        self.finished()
        self.start()
        self.said("Add the app module, без PR.")
        self.stop()
        self.said("Теперь открой PR.")
        proc = self.stop()
        self.assertIn("Open it now", proc.stderr + proc.stdout)

    def test_the_sessions_own_statement_declines_nothing(self):
        """Review of 2.25.0: with no word of the founder's kept, the task statement any prompt
        sets (a `claude -p` a session started among them) was read as theirs."""
        self.finished()
        self.start()
        sessions.touch(self.ctx(), hookio.compose_session_id("s1", str(self.repo)),
                       task_statement="Add the app module (no pull request).")
        proc = self.stop()
        self.assertIn("Open it now", proc.stderr + proc.stdout)

    def test_unspoken_it_is_demanded_as_before(self):
        self.finished()
        self.start()
        self.said("Add the app module.")
        proc = self.stop()
        self.assertIn("Open it now", proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()
