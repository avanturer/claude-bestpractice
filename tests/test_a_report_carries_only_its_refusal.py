"""A defect report carries only the refusal it is about (card 0178, #503).

#503 was filed for sweep keeping finished trees; `claude-bp-report defect` attached the session's
refusal from thirteen minutes earlier, about `.claude/` in a command, because the two shared one
word ("name"), and the issue was titled "gate refused wrongly". A refusal is carried when the
report comes right after it, or when the report's words name it; otherwise the report stands alone.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

from helpers import BIN, RepoCase

from claude_bestpractice import defects, hookio, sessions

REFUSAL_505 = ("claude-bestpractice: this line names `.claude/`, which is this plugin's own "
               "enforcement state, in a command that is not a plain read. The session a gate judges")
REPORT_503 = (
    "sweep keeps a finished worktree forever once the project's own CI has run in it (2.30.0). "
    "Symptom: after merged work, `claude-bp sweep` prints \"kept ...: holds ignored files no other "
    "tree has\" naming only tool output such as mobile/.expo/, backend/logs/, a symlinked "
    "node_modules; 13 trees kept this way, 1 removed. Repro: Expo or pytest project, run the CI in a "
    "linked worktree, merge, run sweep. Expected: known tool caches are not counted as unique "
    "files, or a repository can name its regenerable paths in config.")
# A report about the refusal, sharing one distinctive word with it and no path.
REPORT_ABOUT_IT = "a grep of the enforcement docs was turned away as a write"


class TestAReportCarriesOnlyItsRefusal(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.configure(report_defects="local")
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                        "source": "startup", "cwd": str(self.repo)})

    def refused(self, ago: float, *older: str) -> None:
        sessions.touch(self.ctx(), hookio.compose_session_id("s1", str(self.repo)),
                       refusal={"at": time.time() - ago, "calls": 0, "said": REFUSAL_505},
                       refusals=[*older, REFUSAL_505])

    def report(self, what: str) -> dict:
        proc = subprocess.run(
            [sys.executable, str(BIN / "claude-bp-report"), "defect", what],
            cwd=str(self.repo), capture_output=True, text=True, timeout=60,
            env={**os.environ, "CLAUDE_CODE_SESSION_ID": "s1"},
        )
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        return defects.load(self.ctx())[0]

    def test_503_a_report_later_than_the_refusal_and_not_about_it_carries_none(self):
        self.refused(13 * 60)
        report = self.report(REPORT_503)
        self.assertNotIn("refused", report)
        self.assertTrue(defects.title(report).startswith("plugin misbehaved: sweep keeps"),
                        defects.title(report))
        self.assertNotIn("refused:", defects.body(report))

    def test_a_report_right_after_the_refusal_carries_it(self):
        self.refused(20)
        self.assertEqual(REFUSAL_505, self.report(REPORT_ABOUT_IT).get("refused"))

    def test_the_same_words_long_after_carry_it_only_when_they_name_it(self):
        self.refused(13 * 60)
        self.assertNotIn("refused", self.report(REPORT_ABOUT_IT))
        named = "the gate refused a plain read of the enforcement state under .claude/"
        self.assertEqual(REFUSAL_505, self.report(named).get("refused"))

    def test_an_older_refusal_is_carried_only_when_the_words_name_it(self):
        older = "claude-bestpractice: nothing on the board covers src/app.py"
        self.refused(20, older)
        self.assertNotIn("refused", self.report("the board view lists cards twice"))
        self.assertEqual(older, self.report("the gate refused src/app.py, which a card covers").get(
            "refused"))


class TestTheWordsNameARefusal(RepoCase):
    def test_one_shared_word_names_nothing_but_the_fresh_one(self):
        said = ["claude-bestpractice: refused X", REFUSAL_505]
        self.assertEqual("", defects.refusal_meant(REPORT_503, said))
        self.assertEqual(REFUSAL_505, defects.refusal_meant(REPORT_503, said, fresh=True))

    def test_a_shared_path_names_it(self):
        said = ["claude-bestpractice: nothing on the board covers src/app.py", REFUSAL_505]
        self.assertEqual(said[0], defects.refusal_meant("it was wrong about src/app.py", said))
