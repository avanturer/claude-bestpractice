"""Records Claude Code still loads from the rules are moved by a session, told how at its start.

Repair 0070 moved them with `git mv` in the founder's tree and needed guards for the main checkout,
another session, a rebase under way and the trunk. The founder's rule (card 0101): files the founder
commits are never rewritten by a repair; the session that upgraded is told the exact command, and
ships it as work. Both directories are still read meanwhile.
"""

from __future__ import annotations

import json
import os
import subprocess
import unittest

from helpers import BIN, RepoCase, git

from claude_bestpractice import knowledge, migrate

LEGACY = knowledge.DECISIONS_UNDER_RULES
RECORD = "---\ntitle: {title}\npaths: src/*.py\n---\n\n## Decision\nx\n\n## Rejected\ny\n"


class RecordsUnderTheRules(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("src/app.py", "x = 1\n")
        self.write(f"{LEGACY}/0001-a.md", RECORD.format(title="A"))
        self.write(f"{LEGACY}/0002-b.md", RECORD.format(title="B"))
        self.write(f"{knowledge.RULES_DIR}/{knowledge.INDEX}", "# Decisions\n")
        self.commit("records in the old place")

    def run_the_line(self) -> subprocess.CompletedProcess:
        """The command the line names, as a session runs it in its tree."""
        line = knowledge.records_to_move_line(self.ctx())
        command = line.split("`")[1]
        env = {**os.environ, "PATH": f"{BIN}{os.pathsep}{os.environ['PATH']}"}
        return subprocess.run(["bash", "-c", command], cwd=str(self.repo), env=env,
                              capture_output=True, text=True, timeout=120)


@unittest.skipIf(os.name == "nt", "the command is a POSIX shell line")
class TestTheLineSaysTheMove(RecordsUnderTheRules):
    def test_it_is_said_while_a_record_is_there_and_names_the_move(self):
        line = knowledge.records_to_move_line(self.ctx())
        self.assertIn(f"{LEGACY}/", line)
        self.assertIn(knowledge.MOVE_RECORDS, line)
        self.assertIn("not the main checkout", line)
        self.assertIn("next pull request", line)

    def test_the_command_leaves_validation_clean_and_the_line_gone(self):
        ran = self.run_the_line()
        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        self.assertEqual([], [str(problem) for problem in knowledge.validate_decisions(self.ctx())])
        self.assertEqual("", knowledge.records_to_move_line(self.ctx()))
        index = (self.repo / knowledge.RULES_DIR / knowledge.INDEX).read_text()
        self.assertIn(f"{knowledge.DECISIONS_DIR}/0002-b.md", index)
        self.assertTrue((self.repo / knowledge.DECISIONS_DIR / "0001-a.md").is_file())

    def test_before_the_move_validation_refuses_them(self):
        self.assertTrue(knowledge.validate_decisions(self.ctx()))

    def test_a_session_start_says_it(self):
        proc = self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                               "source": "startup"})
        body = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn(knowledge.MOVE_RECORDS, body)


class TestNoRepairRewritesThem(RecordsUnderTheRules):
    def test_the_repairs_leave_them_where_they_are_and_stage_nothing(self):
        migrate.repair(self.ctx())
        self.assertTrue((self.repo / LEGACY / "0001-a.md").is_file())
        self.assertEqual("", git(["diff", "--cached", "--name-only"], self.repo))
