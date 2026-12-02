"""The move a start names takes a record git does not track yet too (#464 review).

`git mv` of a glob holding one untracked file says "not under version control" and moves none of
them; the command adds the old folder first. The line is read off a walk that a folder gone
mid-walk does not end (#340).
"""

from __future__ import annotations

import os
import subprocess
import unittest

from helpers import RepoCase

from claude_bestpractice import knowledge

from test_a_start_says_how_to_move_the_records import RECORD, RecordsUnderTheRules


@unittest.skipIf(os.name == "nt", "the command is a POSIX shell line")
class TestAnUntrackedRecordMovesToo(RecordsUnderTheRules):
    def test_every_record_moves_and_validation_is_clean(self):
        self.write(f"{knowledge.DECISIONS_UNDER_RULES}/0003-c.md", RECORD.format(title="C"))
        ran = self.run_the_line()
        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        for name in ("0001-a.md", "0003-c.md"):
            self.assertTrue((self.repo / knowledge.DECISIONS_DIR / name).is_file(), name)
        self.assertEqual([], [str(problem) for problem in knowledge.validate_decisions(self.ctx())])
        self.assertEqual("", knowledge.records_to_move_line(self.ctx()))


class TestNoFolderNoLine(RepoCase):
    def test_a_tree_without_the_old_folder_is_told_nothing(self):
        self.assertEqual("", knowledge.records_to_move_line(self.ctx()))
