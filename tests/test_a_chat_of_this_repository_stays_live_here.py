"""What stays live when a chat is live only in the repository of its project (card 0231).

`test_a_chat_is_live_in_the_repository_of_its_project.py` takes a chat's record out of a repository
that is not its project's. These hold the records that rule leaves live, each green before the change
and after it: a chat whose project is here, in a folder of it or in a worktree outside the clone, one
whose live CLI's entry is here beside a dead one elsewhere, one with an unfinished agent in a tree here,
and one no registry entry names a project in a repository for.
"""

from __future__ import annotations

import json
import os
import time
import unittest
import uuid

from helpers import sid
from test_a_chat_is_live_in_the_repository_of_its_project import MERGED, ProjectCase

from claude_bestpractice import claude_process, inbox, sessions


class TestAChatOfThisRepositoryIsLiveHere(ProjectCase):

    def test_its_project_is_this_clone(self):
        self.lists(self.repo)
        rec = self.registered_in(self.repo)
        self.assertIn(rec.session_id, self.live())
        self.assertEqual(1, inbox.broadcast(self.ctx(), sid(self.repo, "merger"), MERGED))
        self.assertEqual([], self.reaped_by_a_start_here())

    def test_its_project_is_a_folder_of_this_clone(self):
        (self.repo / "mobile").mkdir()
        self.lists(self.repo / "mobile")
        rec = self.registered_in(self.repo)
        self.assertIn(rec.session_id, self.live())

    def test_its_project_is_a_worktree_of_this_clone_outside_it(self):
        """EnterWorktree, or a sibling tree such as claude-bestpractice-wt-*: one git common dir."""
        tree = self.outside_the_clone("wt-1")
        self.lists(tree)
        in_main = self.registered_in(self.repo)
        in_tree = self.registered_in(tree)
        self.assertIn(in_main.session_id, self.live())
        self.assertIn(in_tree.session_id, self.live())
        self.assertEqual([], self.reaped_by_a_start_here())

    def test_a_chat_of_a_tree_here_is_live_in_the_main_checkout_too(self):
        tree = self.add_worktree("its-tree")
        self.lists(tree)
        rec = self.registered_in(self.repo)
        self.assertIn(rec.session_id, self.live())


class TestTheLiveCliHereKeepsItHere(ProjectCase):

    def test_a_dead_entry_elsewhere_and_the_live_one_here(self):
        self.lists(self.repo, updated=time.time() - 3600)
        self.lists(self.own, pid=self.a_dead_pid(), start="12345", updated=time.time())
        rec = self.registered_in(self.repo, trust=sessions.PID_TRUST_PARENT)
        self.assertIn(rec.session_id, self.live())


class TestAnAgentRunningHereKeepsTheChatHere(ProjectCase):

    def test_an_unfinished_agent_in_a_tree_here(self):
        self.lists(self.own)
        self.agent_of_it(self.add_worktree("agent-tree"), finished=False)
        rec = self.registered_in(self.repo)
        self.assertIn(rec.session_id, self.live())
        self.assertEqual([], self.reaped_by_a_start_here())


class TestWhereNothingNamesAProjectTheRecordIsJudgedAsBefore(ProjectCase):

    def test_no_registry_entry(self):
        rec = self.registered_in(self.repo)
        self.assertIn(rec.session_id, self.live())
        self.assertEqual([], self.reaped_by_a_start_here())

    def test_a_registry_with_entries_of_other_chats_only(self):
        self.lists(self.own)
        registry = claude_process.registry_dir()
        entry = json.loads((registry / f"{os.getpid()}.json").read_text(encoding="utf-8"))
        entry["sessionId"] = str(uuid.uuid4())
        (registry / f"{os.getpid()}.json").write_text(json.dumps(entry), encoding="utf-8")
        rec = self.registered_in(self.repo, trust=sessions.PID_TRUST_PARENT)
        self.assertIn(rec.session_id, self.live())

    def test_a_project_outside_every_repository(self):
        """A chat started in the home folder that `cd`-ed here: no repository is its own."""
        home = self.tmp / "home"
        home.mkdir()
        self.lists(home)
        rec = self.registered_in(self.repo)
        self.assertIn(rec.session_id, self.live())


if __name__ == "__main__":
    unittest.main()
