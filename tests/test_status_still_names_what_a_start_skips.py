"""Card 0158, what stays: `claude-bp status` still names what a session start no longer pays for.

A start keeps two lines for `claude-bp status` (decision 0160) whose cost grew with the clone: the
trees nobody is in (decision 0054) and a scratch TODO file a session wrote instead of a card
(decision 0143). The start stops paying for them at every start (`test_a_start_reads_no_`
`transcripts_and_no_trees.py`); where the founder looks, both are still said.
"""

from __future__ import annotations

import subprocess
import sys
import unittest

from helpers import BIN, git
from test_a_start_reads_no_transcripts_and_no_trees import StartCase, left_alone


class TestStatusStillNamesThem(StartCase):

    def status(self) -> str:
        """What the founder reads after a session started here."""
        self.start()
        ran = subprocess.run([sys.executable, str(BIN / "claude-bp"), "status"], cwd=str(self.repo),
                             capture_output=True, text=True, timeout=180)
        self.assertEqual(0, ran.returncode, ran.stderr)
        return ran.stdout

    def test_a_merged_tree_nobody_is_in_is_named_with_its_command(self):
        tree = self.add_worktree("left-behind")
        (tree / "done.py").write_text("z = 3\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", "the work"], tree)
        git(["merge", "--no-ff", "-q", "-m", "merge left-behind", "left-behind"], self.repo)
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.repo)
        left_alone(tree)

        said = self.status()
        self.assertIn("TREES NOBODY IS IN", said)
        self.assertIn("left-behind", said)
        self.assertIn("worktree remove", said)
        self.assertTrue(tree.is_dir(), "naming a tree removes nothing")

    def test_a_scratch_todo_a_session_wrote_is_named_with_the_adopt_command(self):
        self.start()  # a clone's first start runs its repairs, one of which adopts such files
        todo = self.write("docs/TODO-later.md", "# TODO: later\n\n- [ ] the polymers\n")
        self.transcript(made=todo)

        said = self.status()
        self.assertIn("scratch TODO file(s)", said)
        self.assertIn("claude-bp-plan adopt --brief docs/TODO-later.md", said)
        self.assertTrue(todo.is_file())


if __name__ == "__main__":
    unittest.main()
