"""Card 0241, what stays: the chat the founder said `+merge` to keeps every merge it had.

Decision 0010: accepted once, the session opens, verifies and merges by itself, and it can take
an hour, so the word has no expiry in minutes. Decision 0023: a `--resume` is the same chat.
Decision 0047: the word is read where the founder writes it, a request to be asked for it
included. Green on the trunk before the change, and after it.
"""

from __future__ import annotations

from test_a_bare_merge_is_spent_only_by_its_chat import ASKED_FOR, ChatsCase

from claude_bestpractice import config


class TestTheChatsOwnWordStillMerges(ChatsCase):
    def test_the_word_said_with_nothing_open_merges_the_pull_request_the_chat_opens_next(self):
        self.start("chatA")
        self.start("chatB")
        self.said_in("chatA")
        self.open_pr(61, "feat/a", "chatA")
        self.allowed(self.merge(61, "chatA"), "chat A's #61 on chat A's word")
        self.open_pr(62, "feat/b", "chatA")
        self.refused(self.merge(62, "chatA"), "a second pull request")

    def test_a_resumed_chat_still_holds_its_word(self):
        self.said_then_resumed("chatA")
        self.open_pr(61, "feat/a", "chatA")
        self.allowed(self.merge(61, "chatA"), "resumed chat A's #61 on the word said before")

    def test_the_word_still_merges_one_pull_request_nobody_here_opened(self):
        """Decision 0023's cost accepted: one opened on the website is merged on the word said
        while the chat has none of its own open."""
        self.start("chatA")
        self.said_in("chatA")
        self.allowed(self.merge(501, "chatA"), "#501, from the website, in chat A")
        self.refused(self.merge(502, "chatA"), "a second pull request")

    def test_asking_to_be_asked_for_the_word_is_still_the_word(self):
        for said in (ASKED_FOR, "попроси у меня +merge"):
            with self.subTest(said=said):
                self.assertIn(config.APPROVE_MERGE, config.approvals_in(said))

    def test_a_finish_is_still_told_to_merge_on_its_own_chats_word(self):
        self.start()
        self.said_in("s1")
        self.finished_work()
        self.assertIn(f"gh pr merge {self.PR_NUMBER}", self.finish().stderr)
