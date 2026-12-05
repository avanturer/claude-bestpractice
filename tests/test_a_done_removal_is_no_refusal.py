"""A removal the gate performs is reported as done, not as a refusal (card 0192, issue #518).

The gate removes a session's own tree from the main checkout and denies the call so it does
not run twice. That denial is the only channel a PreToolUse hook has, and it went through the
same `deny` every refusal goes through: the message said "done — the tree is removed" and then
"A GATE refused this, not the founder … file it with claude-bp-report defect", and the session
filed a defect about a success. The same message said "1 process(es) still running there:
python3" with no pid, so nobody could tell what had been stopped.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import sid
from test_closing_the_cleanup import CleanupCase

from claude_bestpractice import sessions, worktree

SLEEPS = [sys.executable, "-c", "import time; time.sleep(300)"]


class TestARemovalThatWorkedIsNoRefusal(CleanupCase):
    def a_live_session(self, tree) -> None:
        record = self.session_record("s1")
        record.worktree = tree.as_posix()
        sessions.register(self.ctx(), record)

    def removing(self, tree):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"git worktree remove {tree}"},
        }, cwd=self.repo)

    def test_done_carries_no_refusal_footer(self):
        tree, _branch = self.a_tree()
        self.a_live_session(tree)

        said = self.hook_reason(self.removing(tree))

        self.assertFalse(tree.is_dir(), "precondition: the gate removed the tree")
        self.assertIn("done", said)
        self.assertNotIn("A GATE refused this", said)
        self.assertNotIn("claude-bp-report defect", said)

    def test_done_is_not_kept_as_the_sessions_last_refusal(self):
        """`claude-bp-report` quotes the refusals a record keeps: a success kept there is the
        one a later defect report would carry as what the gate got wrong."""
        tree, _branch = self.a_tree()
        self.a_live_session(tree)

        self.removing(tree)

        record = sessions.get(self.ctx(), sid(self.repo, "s1"))
        kept = [*(record.refusals or []), (record.refusal or {}).get("said", "")] if record else []
        self.assertFalse([line for line in kept if "done" in line], kept)

    def test_a_removal_git_refuses_is_still_a_refusal(self):
        tree, _branch = self.a_tree()
        self.a_live_session(tree)
        (tree / "unsaved.py").write_text("half a thought\n", encoding="utf-8")

        said = self.hook_reason(self.removing(tree))

        self.assertTrue(tree.is_dir())
        self.assertIn("git refused to remove", said)
        self.assertIn("A GATE refused this", said)


@unittest.skipUnless(Path("/proc").is_dir(), "processes are read through /proc")
class TestWhatWasStoppedIsNamedByPid(CleanupCase):
    def test_the_note_names_the_pid_it_stopped(self):
        tree, branch = self.a_tree()
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("CLAUDE_CODE")}
        server = subprocess.Popen(SLEEPS, cwd=str(tree), env=env)
        self.addCleanup(server.wait)
        self.addCleanup(server.kill)

        notes: list[str] = []
        self.assertTrue(worktree._release(self.ctx(), (str(tree), branch), Path(), notes=notes))

        self.assertEqual(-15, server.wait(timeout=10))
        said = [note for note in notes if "process(es) still running there" in note]
        self.assertTrue(said, notes)
        self.assertIn(f"pid {server.pid}", said[0])
        self.assertIn("stopped", said[0])


if __name__ == "__main__":
    unittest.main()
