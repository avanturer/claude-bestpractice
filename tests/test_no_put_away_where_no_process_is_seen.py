"""Card 0219 (#534, decision 0191): where no process can be read (no /proc: Windows, macOS) a tree
someone works in looks empty, so a session start sets off no automatic put-away there."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from helpers import RepoCase  # noqa: F401  (sets up sys.path for the plugin library)

from claude_bestpractice import hostos, worktree


class TestNoPutAwayWhereNoProcessIsSeen(RepoCase):
    def test_a_start_sets_off_nothing_without_proc(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != worktree.PUT_AWAY_OFF_ENV}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(hostos, "has_proc", return_value=False), \
                mock.patch.object(worktree, "_put_away_due", return_value=True) as due:
            self.assertFalse(worktree.put_away_soon(self.ctx()))
        due.assert_not_called()


if __name__ == "__main__":
    unittest.main()
