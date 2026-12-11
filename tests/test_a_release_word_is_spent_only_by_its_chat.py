"""Card 0241, the same shape for `+release` and `+migration`: each is spent only by the chat that
said it.

Both were kept for the clone, `approve:release` / `approve:migration` "yes" in Tier B, and
`founder.awaited` answered for whichever chat asked next: a `+release` said in one chat let a
promotion to production through in another that was never told it. Decision 0201.
"""

from __future__ import annotations

import json

from helpers import sid
from test_a_bare_merge_is_spent_only_by_its_chat import ChatsCase

from claude_bestpractice import config


def _reason(proc) -> str:
    try:
        return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return ""


class ReleaseCase(ChatsCase):
    def deploying(self, chat: str):
        return self.tool("Bash", {"command": "fly deploy"}, chat)

    def released(self, proc, what: str) -> None:
        self.assertNotIn("+release", _reason(proc), what)

    def not_released(self, proc, what: str) -> None:
        self.assertEqual("deny", self.decision(proc), f"{what} went through on a word it was not given")
        self.assertIn("+release", _reason(proc), what)

    def writing_a_drop(self, chat: str, table: str = "users"):
        return self.tool("Write", {"file_path": str(self.repo / "migrations" / "0002_change.sql"),
                                   "content": f"DROP TABLE {table};"}, chat)

    @staticmethod
    def over_the_data(proc) -> bool:
        return "destructive DDL" in _reason(proc)


class TestAReleaseIsTheChatsThatHeardIt(ReleaseCase):
    def test_a_release_said_in_one_chat_covers_no_release_in_another(self):
        self.start("chatA")
        self.start("chatB")
        self.said_in("chatA", "checked the preview\n+release")
        self.not_released(self.deploying("chatB"), "chat B's promotion")
        self.released(self.deploying("chatA"), "chat A's promotion, its word untouched")

    def test_the_chats_own_release_still_works_once(self):
        self.start("chatA")
        self.said_in("chatA", "checked the preview\n+release")
        self.released(self.deploying("chatA"), "chat A's promotion")
        self.not_released(self.deploying("chatA"), "a second promotion")

    def test_another_chat_spending_its_release_leaves_this_ones_standing(self):
        self.start("chatA")
        self.start("chatB")
        self.said_in("chatA", "+release")
        self.said_in("chatB", "+release")
        self.released(self.deploying("chatB"), "chat B's promotion")
        self.released(self.deploying("chatA"), "chat A's promotion")


class TestAMigrationIsTheChatsThatHeardIt(ReleaseCase):
    def test_a_migration_said_in_one_chat_covers_no_drop_in_another(self):
        self.start("chatA")
        self.start("chatB")
        self.claim_a_task("chatA", "migrations/0002_change.sql")
        self.said_in("chatA", "nothing reads that table.\n+migration")
        self.claim_a_task("chatB", "migrations/0002_change.sql")
        self.assertTrue(self.over_the_data(self.writing_a_drop("chatB")),
                        "chat B's drop went through on chat A's +migration")

    def test_the_chats_own_migration_still_works_once(self):
        self.start("chatA")
        self.claim_a_task("chatA", "migrations/0002_change.sql")
        self.said_in("chatA", "nothing reads that table.\n+migration")
        self.assertFalse(self.over_the_data(self.writing_a_drop("chatA")), "chat A's own drop")
        self.assertTrue(self.over_the_data(self.writing_a_drop("chatA", "orders")),
                        "a second drop on one word")


class TestTheUpgradeForgetsTheseWordsNoChatSaid(ReleaseCase):
    def test_a_release_and_a_migration_left_with_no_chat_are_gone_after_the_upgrade(self):
        config.record_switches(self.ctx(), {config.APPROVE_RELEASE: config.ANY_CHAT,
                                            config.APPROVE_MIGRATION: config.ANY_CHAT})
        self.start("chatB")
        for key in (config.APPROVE_RELEASE, config.APPROVE_MIGRATION):
            self.assertNotIn(config.ANY_CHAT, (config.asked_for(self.ctx(), key) or "").split(), key)
        self.not_released(self.deploying("chatB"), "chat B's promotion")

    def test_a_release_with_no_chat_on_it_covers_no_promotion(self):
        """Written after the upgrade by a session still running the older version."""
        self.start("chatB")
        config.record_switches(self.ctx(), {config.APPROVE_RELEASE: config.ANY_CHAT})
        self.not_released(self.deploying("chatB"), "chat B's promotion")

    def test_a_chats_word_is_kept_where_an_older_version_never_reads(self):
        """A session still running 2.32.x in this clone reads any value under the old key as the
        clone-wide word, merges on it, and its `clear_switch` spends every chat's."""
        self.start("chatA")
        self.said_in("chatA", "+merge +release +migration")
        for key in (config.APPROVE_MERGE, config.APPROVE_RELEASE, config.APPROVE_MIGRATION):
            self.assertIsNone(config.asked_for(self.ctx(), key), key)
        config.record_switches(self.ctx(), {config.APPROVE_RELEASE: config.ANY_CHAT})
        config.clear_switch(self.ctx(), config.APPROVE_RELEASE)
        self.released(self.deploying("chatA"), "chat A's promotion, after an older version's spend")


class TestTheListAndTheGateAskTheSameChat(ReleaseCase):
    """Final review of 3.0.0: `blockers` judged the migration with no chat, so another chat's
    `+migration` took it off the Stop's list and `merge_waiting_on_the_run` said "Merge it now"
    to a chat whose merge the gate then refused."""

    def test_another_chats_migration_word_leaves_the_drop_on_this_chats_list(self):
        from test_pullrequest import drop_a_table

        from claude_bestpractice import mergecheck, pullrequest

        self.start("chatA")
        self.start("chatB")
        drop_a_table(self)
        self.said_in("chatA", "nothing reads that table.\n+migration")

        def listed(chat: str) -> bool:
            return any(problem.startswith(mergecheck.DESTRUCTIVE) for problem in
                       pullrequest.blockers(self.ctx(), "main", "feat/x", session_id=sid(self.repo, chat)))

        self.assertTrue(listed("chatB"), "chat A's +migration took the drop off chat B's list")
        self.assertFalse(listed("chatA"), "chat A's own +migration")
