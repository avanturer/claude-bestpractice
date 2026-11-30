"""One rule says a path belongs to a card: component by component (card 0041).

Three readers of a card's files each had their own: `plan.carried_by` took the file or a
folder over it, `plan._still_on_it` took the file alone, and `evidence.scope_drift` added a
substring test. So a card naming `src` read its owner touching `src/app.py` as idle, and the
sweep handed a live card back after a day; and a card naming `x.py` covered `src/box.py`, so
the drift gate let a file no card named through. `--paths` is documented as files ("the files
this touches, comma separated"), and no card names a glob, so a glob is matched as the name
it is.
"""

from __future__ import annotations

import time
import unittest
from pathlib import Path

from helpers import RepoCase

from claude_bestpractice import evidence, plan, sessions


def card(*paths: str) -> plan.Task:
    return plan.Task(id="0001", title="a card", state=plan.DOING, path=Path("0001-a-card.md"),
                     paths=list(paths))


class TestTheRule(unittest.TestCase):
    def test_the_file_and_what_a_folder_holds(self):
        for named, rel in (("src/app.py", "src/app.py"), ("src", "src/app.py"),
                           ("src/", "src/deep/app.py"), ("./src", "src/app.py"),
                           ("./src/app.py", "src/app.py"), (".", "anything/at/all.py")):
            self.assertTrue(plan.covers(named, rel), (named, rel))

    def test_never_a_piece_of_a_name(self):
        for named, rel in (("x.py", "src/box.py"), ("src", "src2/app.py"),
                           ("app.py", "src/app.py"), ("src/app", "src/app.py"),
                           ("", "src/app.py"), ("src/*.py", "src/app.py")):
            self.assertFalse(plan.covers(named, rel), (named, rel))


class TestEveryReaderUsesIt(unittest.TestCase):
    def test_drift_a_card_of_x_py_does_not_cover_src_box_py(self):
        self.assertEqual(["src/box.py"], evidence.scope_drift(["src/box.py"], ["x.py"], []))

    def test_drift_a_folder_on_the_task_or_a_card_covers_what_it_holds(self):
        self.assertEqual([], evidence.scope_drift(["src/app.py"], ["./src/"], []))
        self.assertEqual(["srcx/a.py"], evidence.scope_drift(["srcx/a.py"], ["src"], []))
        self.assertEqual([], evidence.scope_drift(["lib/a.py"], ["src"], [], ["./lib"]))

    def test_drift_an_exemption_is_read_the_same_way(self):
        self.assertEqual([], evidence.scope_drift(["docs/a.md"], ["src"], ["./docs/"]))
        self.assertEqual(["docsx/a.md"], evidence.scope_drift(["docsx/a.md"], ["src"], ["docs"]))

    def test_carried_by_reads_a_spelled_path_as_its_file(self):
        self.assertEqual(["./src/app.py"], plan.carried_by(card("./src/app.py"), ["src/app.py"]))
        self.assertEqual(["src/"], plan.carried_by(card("src/"), ["src/app.py"]))
        self.assertEqual([], plan.carried_by(card("x.py"), ["src/box.py"]))


class TestAnOwnerInTheCardsFolderIsOnIt(RepoCase):
    def owned(self, paths: list[str], touching: list[str]) -> plan.Task:
        rec = self.session_record("busy")
        rec.last_touched = touching
        sessions.register(self.ctx(), rec)
        task = plan.add(self.ctx(), "the task", paths=paths, done_when="stated")
        plan.claim(self.ctx(), task.id, "busy", "feat/x")
        return plan.find(self.ctx(), task.id)

    def aged(self, task: plan.Task, hours: float) -> None:
        import re

        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - hours * 3600))
        task.path.write_text(re.sub(r"updated_at: .*", f"updated_at: {stamp}",
                                    task.path.read_text()))

    def test_a_card_of_src_touched_at_src_app_py_stays(self):
        task = self.owned(["src"], touching=["src/app.py"])
        self.aged(task, 30)
        self.assertTrue(plan._still_on_it(self.ctx(), task))
        self.assertEqual([], plan.sweep_idle(self.ctx(), 24.0))
        self.assertEqual(plan.DOING, plan.find(self.ctx(), task.id).state)

    def test_a_touch_beside_the_folder_is_not_on_it(self):
        task = self.owned(["src"], touching=["srcx/app.py"])
        self.assertFalse(plan._still_on_it(self.ctx(), task))


if __name__ == "__main__":
    unittest.main()
