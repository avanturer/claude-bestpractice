"""What a session wrote that no card of its own names goes on its card at the finish.

"Scope drift" and "Nothing on the board says this session is working" refused the finish 18
times in thirty days. Each was answered by the session putting the file on its card, which is
all the board needed; the refusal itself kept nothing true that the write would not. The Stop
gate now does it: the paths go on the card the session holds, or the card its turn pauses, or
the card the founder's message opened for it (claimed), or one filed and claimed from the
founder's last message. It says so in one line, and the turn ends (decision 0144).
"""

from __future__ import annotations

import time

from helpers import sid

from claude_bestpractice import config, evidence, inbox, plan

from test_gates import JUNIT_PASS, GateCase
from test_the_task_is_the_card import CONFIG, TheCase


class StopCase(GateCase):
    def held(self) -> list:
        return plan.held_by(self.ctx(), sid(self.repo, "s1"))

    def told(self) -> str:
        return "\n".join(str(note.get("text")) for note in inbox.pending(self.ctx(), sid(self.repo, "s1")))

    def finished(self):
        time.sleep(0.02)
        self.write("junit.xml", JUNIT_PASS)
        return self.stop()


class TestAFileGoesOnTheCardTheSessionHolds(TheCase, StopCase):
    def test_a_file_the_card_did_not_name_is_put_on_it(self):
        card = self.claim_a_task("s1", "src/score.py")
        self.write("src/score.py", "VERSION = 2\n")
        self.write(CONFIG, "data_hash: new\n")

        proc = self.finished()
        self.assertNotEqual(2, proc.returncode, proc.stderr)
        self.assertNotIn("Scope drift", proc.stderr)
        self.assertEqual([card.id], [task.id for task in self.held()])
        self.assertIn(CONFIG, self.held()[0].paths)
        self.assertIn("src/score.py", self.held()[0].paths)
        self.assertIn(card.id, self.told())


class TestTheCardTheFoundersMessageOpenedIsTaken(TheCase, StopCase):
    def test_the_opened_card_is_claimed_with_the_files(self):
        opened = plan.opened_for(self.ctx(), "s1")
        self.assertIsNotNone(opened, "precondition: the founder's message opened a card")
        self.write(CONFIG, "data_hash: new\n")

        proc = self.finished()
        self.assertNotEqual(2, proc.returncode, proc.stderr)
        self.assertNotIn("Nothing on the board says", proc.stderr)
        self.assertEqual([opened.id], [task.id for task in self.held()])
        self.assertEqual([CONFIG], self.held()[0].paths)


class TestWithNoCardOneIsFiled(StopCase):
    def test_a_card_is_filed_and_held_with_the_files(self):
        self.write("app.py", "VERSION = 1\n")
        self.commit("a project to work on")
        self.start()
        self.write("app.py", "VERSION = 2\n")

        proc = self.finished()
        self.assertNotEqual(2, proc.returncode, proc.stderr)
        self.assertNotIn("Nothing on the board says", proc.stderr)
        held = self.held()
        self.assertEqual(1, len(held), held)
        self.assertEqual(["app.py"], held[0].paths)
        self.assertTrue(held[0].title.strip())


class TestTheRefusalsAndTheirSwitchAreGone(StopCase):
    def test_gone(self):
        self.assertNotIn("scope_drift_block", config.Config().to_dict())
        for name in ("scope_drift", "settle_drift", "settled_drift"):
            self.assertFalse(hasattr(evidence, name), name)


class TestTheUpgradeClearsWhatTheyLeft(StopCase):
    def test_their_switches_and_their_state_go(self):
        import json

        from claude_bestpractice import migrate, store

        self.configure(scope_drift_block=False, compare_dependencies=True, leases_enabled=False)
        config.record_switches(self.ctx(), {"scope_drift_block": "off"})
        store.write_json(store.tier_b(self.ctx(), "settled-drift.json"), {"s1": ["a.py"]})
        store.write_json(store.tier_a(self.ctx(), "review-dismissed.json"), {"findings": ["x:a.py"]})

        said = migrate._REPAIRS["0065-clear-what-the-stop-refusals-left"][1](self.ctx())

        kept = json.loads(config.config_path(self.ctx()).read_text(encoding="utf-8"))
        self.assertNotIn("scope_drift_block", kept)
        self.assertNotIn("compare_dependencies", kept)
        self.assertEqual(False, kept["leases_enabled"])
        self.assertIsNone(config.asked_for(self.ctx(), "scope_drift_block"))
        self.assertFalse(store.tier_b(self.ctx(), "settled-drift.json").exists())
        self.assertFalse(store.tier_a(self.ctx(), "review-dismissed.json").exists())
        self.assertIn("scope_drift_block", said)
        self.assertEqual("", migrate._REPAIRS["0065-clear-what-the-stop-refusals-left"][1](self.ctx()))
        self.assertEqual([], config.load_checked(self.ctx())[1])


if __name__ == "__main__":
    import unittest

    unittest.main()
