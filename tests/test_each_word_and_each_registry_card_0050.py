"""Card 0050, what the frozen tests leave unpinned (review of f791809).

- `shellcmd.STUCK_VALUES["git grep"]` alone keeps `git grep`'s pager door shut behind a flag
  that takes no value there: `-G` takes a regex in `git log` and none in `git grep`, so
  `git grep -GOtouch` runs `touch` on every file it matches.
- A record is read in the registry of the config dir its CLI runs with: one whose config dir
  keeps no registry says nothing by its absence there, whatever the reader's own keeps.
- A resumed chat's records handed to its new CLI (`sessions.taken_back_from_the_past`) name the
  config dir that CLI runs with, not the one before the resume.
"""

from __future__ import annotations

import os
import unittest
from pathlib import Path

import test_a_chat_is_one_session_where_its_process_acts as chat
import test_the_state_gate_reads_each_word_where_it_acts as state_gate
from helpers import session_record_for, sid
from test_a_cli_is_who_claude_code_says_it_is import RegistryCase

from claude_bestpractice import sessions, shellcmd

STATE = state_gate.STATE


class TestGitGrepsPagerDoorBehindAValuelessFlag(state_gate.StateGateCase):
    def test_a_flag_that_takes_no_value_in_git_grep_does_not_hide_its_o(self):
        self.assertEqual([], self.wrong(
            refused=(f"git grep -GOtouch x -- {STATE}/config.json",
                     f"git grep -GOrm x -- {STATE}/config.json"),
            let_through=(f"git log -SOME -- {STATE}/config.json",
                         f"git log -GOME -- {STATE}/config.json")))

    def test_the_door_is_read_by_subcommand(self):
        self.assertTrue(shellcmd.opens_a_door("git", ["grep", "-GOrm", "x"]))
        self.assertFalse(shellcmd.opens_a_door("git", ["log", "-GOME"]))


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "processes are read through /proc")
class TestARecordIsReadInItsOwnRegistry(RegistryCase):
    def record_under(self, config: Path) -> sessions.SessionRecord:
        """This process as a sibling's CLI, its record stamped under `config`."""
        rec = session_record_for(self.ctx(), sid(self.repo, "B"))
        rec.pid, rec.pid_trust = os.getpid(), sessions.PID_TRUST_OWNER
        sessions.register(self.ctx(), rec)
        return sessions.touch(self.ctx(), rec.session_id, config_dir=str(config))

    def test_a_config_dir_with_no_registry_leaves_the_pid_to_answer(self):
        # The reader's Claude Code keeps a registry, and does not list the sibling's CLI.
        (self.config / "sessions").mkdir(parents=True)
        rec = self.record_under(self.tmp / "claude-older")
        self.assertTrue(sessions.works_now(rec))

    def test_a_registry_that_does_not_list_it_says_it_is_gone(self):
        other = self.tmp / "claude-x"
        (other / "sessions").mkdir(parents=True)
        rec = self.record_under(other)
        self.assertFalse(sessions.works_now(rec))


class TestAResumedChatsRecordNamesItsConfigDir(chat.ChatCase):
    def test_the_record_taken_back_names_the_config_dir_the_chat_runs_with_now(self):
        chat.TestTheUpgradeHandsTheChatTheRecordsItWrote.as_an_older_version_left_it(self)
        before, now = str(self.tmp / "config-before"), str(self.tmp / "config-now")
        sessions.amend(self.ctx(), sid(self.repo, "S"), config_dir=now)
        sessions.amend(chat.resolve(self.hand), sid(self.hand, "S"), config_dir=before)
        self.assertEqual(1, sessions.taken_back_from_the_past(chat.resolve(self.hand)))
        self.assertEqual(now, self.record(self.hand).config_dir)


if __name__ == "__main__":
    unittest.main()
