"""Peer notices about one branch come as one message, not one a file (cards 0075, 0080; 0105).

One version bump drew six "session X is editing <file> too" messages, one for each file. A notice
on the same topic that has not gone yet now takes the next file in, and goes once no file has
joined it for `inbox.GATHER_SECONDS`.
"""

from __future__ import annotations

import time
from unittest import mock

from helpers import RepoCase, sid

from claude_bestpractice import inbox, store

from test_a_chats_own_agents_are_not_news import AChatWithAgents


class TestANoticeGathersItsFiles(RepoCase):
    def say(self, item: str) -> bool:
        return inbox.gather(self.ctx(), "s2", "editing-too:s1", item,
                            "session s1 is editing {items} too.", sender="s1")

    def test_files_of_one_topic_make_one_notice_naming_each_once(self):
        self.assertTrue(self.say("README.md"))
        self.assertTrue(self.say("plugin.json"))
        self.assertFalse(self.say("README.md"))
        notes = inbox.pending(self.ctx(), "s2")
        self.assertEqual(["session s1 is editing README.md, plugin.json too."],
                         [note["text"] for note in notes])

    def test_it_waits_while_files_join_and_then_goes_once(self):
        self.say("README.md")
        sent = []
        notes = inbox.pending(self.ctx(), "s2")
        now = time.time()
        with mock.patch.object(inbox, "_send", side_effect=lambda *a: sent.append(a[2]) or True):
            self.assertEqual(0, inbox._deliver(notes, "addr", "token", now))
            self.assertEqual(1, inbox._deliver(notes, "addr", "token", now + inbox.GATHER_SECONDS))
            self.assertEqual(0, inbox._deliver(notes, "addr", "token", now + 2 * inbox.GATHER_SECONDS))
        self.assertEqual([f"{inbox.PREFIX} session s1 is editing README.md too."], sent)

    def test_a_file_after_the_notice_went_starts_a_new_one(self):
        self.say("README.md")
        with store.guarded_json(inbox._path(self.ctx(), "s2"), default=[]) as box, \
                mock.patch.object(inbox, "_send", return_value=True):
            inbox._deliver(box[0], "addr", "token", time.time() + inbox.GATHER_SECONDS)
        self.assertFalse(self.say("README.md"), "told within the cooldown")
        self.assertTrue(self.say("CHANGELOG.md"))
        waiting = [note for note in inbox.pending(self.ctx(), "s2") if note.get("delivered_at") is None]
        self.assertEqual(["session s1 is editing CHANGELOG.md too."], [note["text"] for note in waiting])


class TestTwoFilesOfOneBatchAreOneMessageEachWay(AChatWithAgents):
    def test_each_chat_is_told_once_of_both_files(self):
        self.write("src/other.py", "z = 1\n")
        self.commit("a second file both trees write")
        neighbour = self.add_worktree("neighbour")
        self.at(neighbour, "session-start", "chat-2", hook_event_name="SessionStart",
                source="startup")
        for tree, session in ((self.chat_tree, "chat-1"), (neighbour, "chat-2")):
            for name in ("src/shared.py", "src/other.py"):
                self.at(tree, "pre-tool", session, hook_event_name="PreToolUse", tool_name="Edit",
                        tool_input={"file_path": str(tree / name), "old_string": "x",
                                    "new_string": "y"})
        for tree, session in ((self.chat_tree, "chat-1"), (neighbour, "chat-2")):
            told = [note["text"] for note in inbox.pending(self.ctx(), sid(tree, session))
                    if "too" in note.get("text", "")]
            self.assertEqual(1, len(told), told)
            self.assertIn("src/shared.py, src/other.py", told[0])
