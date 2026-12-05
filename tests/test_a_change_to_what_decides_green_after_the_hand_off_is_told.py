"""Card 0183 (#508), assumption 1: a change to what decides green that first reaches a handed-off
pull request's list after its hand-off is the other finding the founder's word takes off, and has
the same gap as a reviewer's newer blocking verdict. The Stop after it says it, once, and the
founder's `+merge` after that Stop merges past it; one sent before that Stop does not."""

from __future__ import annotations

import time

from test_pullrequest import HandOffCase

from claude_bestpractice import evidence, pullrequest


class TestAChangeToWhatDecidesGreenAfterTheHandOff(HandOffCase):
    def handed_off_then_ci_changed(self) -> None:
        """Handed off ready to merge; then a commit changes the CI workflow, green on it."""
        self.opened_on({"src/app.py": "x = 1\n"})
        self.assertIn("waiting for the founder", self.stop().stderr, "the fixture: handed off")
        self.write(".github/workflows/ci.yml", "on: push\n")
        self.commit("ci")
        evidence.record_green(self.ctx(), ["pytest"])

    def said(self, proc) -> str:
        return (proc.stdout or "") + (proc.stderr or "")

    def test_the_stop_says_it_once_and_the_word_after_it_merges(self):
        self.handed_off_then_ci_changed()
        said = self.said(self.stop())
        self.assertIn(pullrequest.DECIDES_GREEN, said)
        self.assertNotIn(pullrequest.DECIDES_GREEN, self.said(self.stop()), "said once")
        self.accept()
        proc = self.merge()
        self.assertNotEqual("deny", self.decision(proc), self.reason(proc))

    def test_a_word_before_the_stop_that_said_it_does_not_take_it_off(self):
        self.handed_off_then_ci_changed()
        self.accept()
        time.sleep(0.05)
        self.assertIn(pullrequest.DECIDES_GREEN, self.said(self.stop()))
        proc = self.merge()
        self.assertEqual("deny", self.decision(proc))
        self.assertIn(pullrequest.DECIDES_GREEN, self.reason(proc))
