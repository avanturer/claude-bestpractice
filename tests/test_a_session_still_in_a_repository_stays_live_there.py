"""What stays when a chat that left a repository stops counting as live there (card 0231).

`test_a_session_that_left_a_repository_is_not_live_there.py` takes a chat out of a repository once
Claude Code's own records say it works elsewhere. These hold the chats that rule must leave alone,
each green before the change and after it: one still here, one in a tree of this repository, one
of this repository looking into another with a `cd`, one with an agent still running here, one
that has just stepped in, one quiet for hours, one whose records say nothing, and one that comes
back after it was reaped.
"""

from __future__ import annotations

import json
import time
import unittest

from helpers import sid, stamped
from test_a_session_that_left_a_repository_is_not_live_there import MERGED, ElsewhereCase

from claude_bestpractice import board, inbox, plan, sessions


class TestAChatStillHereStaysLiveHere(ElsewhereCase):
    """Criteria 5 and 6: no timeout, and nothing taken from a chat that is here."""

    def test_a_chat_whose_project_and_shell_are_here(self):
        self.lists(self.repo)
        rec = self.registered_in(self.repo)
        self.says(self.repo, rec.heartbeat_at + 1)
        self.assertIn(rec.session_id, self.live())
        self.assertIn("1 other session(s)", board.glance(self.ctx(), "somebody-else")["line"])
        self.assertEqual(1, inbox.broadcast(self.ctx(), sid(self.repo, "merger"), MERGED))
        self.assertEqual(1, len(inbox.pending(self.ctx(), rec.session_id)))
        self.assertEqual([], self.reaped_by_a_start_here())

    def test_a_chat_in_a_tree_of_this_repository(self):
        """EnterWorktree: its project and its shell in the tree. Its record in the main checkout,
        where it filed its card, and the one in the tree are both this repository's."""
        tree = self.add_worktree("its-tree")
        self.lists(tree)
        in_main = self.registered_in(self.repo)
        in_tree = self.registered_in(tree)
        self.says(tree, max(in_main.heartbeat_at, in_tree.heartbeat_at) + 1)
        self.assertIn(in_main.session_id, self.live())
        self.assertIn(in_tree.session_id, self.live())
        self.assertIn("1 other session(s)", board.glance(self.ctx(), "somebody-else")["line"])
        self.assertEqual([], self.reaped_by_a_start_here())

    def test_a_chat_of_this_repository_looking_into_another_with_a_cd(self):
        """Its project is its tree here; its shell went into another repository to read. It is
        still this repository's chat, and its tree here is not swept as nobody's."""
        tree = self.add_worktree("its-tree")
        self.lists(tree)
        rec = self.registered_in(tree)
        self.says(self.own, rec.heartbeat_at + 1)
        self.assertIn(rec.session_id, self.live())
        self.assertEqual([], self.reaped_by_a_start_here())

    def test_a_chat_with_an_agent_still_running_here(self):
        """The chat's shell is home, but an agent of it, not finished, has its shell here: what that
        agent runs, it runs here. It stays live here until Claude Code marks the agent finished."""
        self.lists(self.own)
        self.says(self.repo, time.time() - 60)
        rec = self.registered_in(self.repo)
        self.agent_of_it(self.repo, rec.heartbeat_at + 0.5, finished=False)
        self.agent_of_it(self.own, rec.heartbeat_at + 0.6, finished=False)
        self.says(self.own, rec.heartbeat_at + 1)
        self.assertIn(rec.session_id, self.live())
        self.assertEqual([], self.reaped_by_a_start_here())

    def test_a_chat_that_has_just_stepped_in(self):
        """`cd <here> && make test` from its own repository: the hook places the call here and
        registers the chat before Claude Code writes a line with its shell here. The record, written
        after the newest line, is the newer word on where the chat is."""
        self.lists(self.own)
        self.says(self.own, time.time() - 60)
        rec = self.registered_in(self.repo)
        self.assertIn(rec.session_id, self.live())
        self.assertEqual([], self.reaped_by_a_start_here())

    def test_a_chat_quiet_for_hours_here(self):
        self.lists(self.repo)
        rec = self.registered_in(self.repo)
        hours_ago = time.time() - 10 * 3600
        sessions.amend(self.ctx(), rec.session_id, heartbeat_at=hours_ago - 1)
        self.says(self.repo, hours_ago)
        self.assertIn(rec.session_id, self.live())


class TestWhereNothingSaysTheChatIsJudgedAsBefore(ElsewhereCase):
    """Criterion 8: only a positive word from Claude Code's records takes a chat out."""

    def test_no_registry_entry_and_no_transcript(self):
        self.transcript.unlink()
        rec = self.registered_in(self.repo)
        self.assertIn(rec.session_id, self.live())

    def test_a_project_elsewhere_and_no_transcript(self):
        """The project alone never takes a chat out: one started in its own repository can work
        here with its shell, and a `claude -p` run without a transcript says nothing of where."""
        self.transcript.unlink()
        self.lists(self.own)
        rec = self.registered_in(self.repo)
        self.assertIn(rec.session_id, self.live())

    def test_a_shell_outside_every_repository_is_where_it_last_worked(self):
        """A scratchpad, the home folder: the plugin places such a call in the last tree the chat
        worked in (`hookio.placed`), and so is the chat."""
        self.lists(self.own)
        self.says(self.repo, time.time() - 60)
        rec = self.registered_in(self.repo)
        scratchpad = self.tmp / "scratchpad"
        scratchpad.mkdir()
        self.says(scratchpad, rec.heartbeat_at + 1)
        self.assertIn(rec.session_id, self.live())

    def test_only_the_end_of_a_transcript_is_read(self):
        """Criterion 9. The one line saying the chat went home is more than a megabyte from the
        end, behind lines that carry no directory: read from the end, nothing says where it is."""
        self.lists(self.own)
        rec = self.registered_in(self.repo)
        self.says(self.own, rec.heartbeat_at + 1)
        filler = "x" * (64 * 1024)
        with self.transcript.open("a", encoding="utf-8") as handle:
            for n in range(40):
                handle.write(json.dumps({
                    "type": "queue-operation", "operation": "enqueue",
                    "timestamp": stamped(rec.heartbeat_at + 2 + n), "sessionId": self.chat,
                    "content": filler}, separators=(",", ":")) + "\n")
        self.assertIn(rec.session_id, self.live(), "the whole transcript was read")


class TestAChatThatComesBackHasWhatItHad(ElsewhereCase):
    """Criterion 10. Away, a chat is reaped here like a dead one, and the reap takes its card and
    its record. Acting here again it gets back what the reap took, as a resumed chat does at its
    start: what it wrote here before it left is still its own work, and its card still its."""

    def away_and_back(self) -> tuple[sessions.SessionRecord, sessions.SessionRecord, object]:
        self.lists(self.own)
        self.says(self.repo, time.time() - 60)
        ctx, chat = self.ctx(), sid(self.repo, self.chat)
        first = sessions.own_record(ctx, chat, str(self.transcript))
        card = self.claim_a_task(self.chat, "work.py")
        self.write("work.py", "print('written here before the chat left')\n")
        self.says(self.own, sessions.get(ctx, chat).heartbeat_at + 1)
        self.reaped_by_a_start_here()
        back = sessions.own_record(ctx, chat, str(self.transcript))
        return first, back, card

    def test_what_it_wrote_before_it_left_is_still_its_work(self):
        first, back, _ = self.away_and_back()
        self.assertEqual(first.baseline_commit, back.baseline_commit)

    def test_its_card_is_still_its(self):
        _, back, card = self.away_and_back()
        owners = {task.id: task.owner for task in plan.load_all(self.ctx(), plan.DOING)}
        self.assertEqual(back.session_id, owners.get(card.id))


if __name__ == "__main__":
    unittest.main()
