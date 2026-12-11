"""Card 0241: a founder's bare `+merge` is spent only by the chat that said it.

fuddy, 07.12.2026: `gh pr merge 1361 --admin` went through in a chat the founder had said no
`+merge` to. The word was another chat's (ed1c79d9), said 10.5 hours earlier, 06.12 16:51 мск,
after its own pull requests had merged. With nothing open, `founder.heard` recorded it as the one
merge decision 0010 allows, `approve:merge` in Tier B with no chat and no time, and
`pullrequest.acceptance` answered ONCE for whichever chat merged next; `bind` moved it onto
that merge. #1357 and #1358 before it were most likely the same word. Decision 0023 kept a word
that names pull requests to its chat; the one merge a word allows with none named was the clone's.
"""

from __future__ import annotations

import os

from helpers import git, session_record_for, sid
from test_pullrequest import PRCase

from claude_bestpractice import config, founder, hookio, migrate, pullrequest, store

# The founder's first message in the incident's chat: it asks to be asked for the word, and is
# read as the word (decision 0047, unchanged by this card).
ASKED_FOR = "update the plugin. For the merge ask me for +merge."


class ChatsCase(PRCase):
    """Two chats of one clone: `chatA`, which the founder speaks to, and `chatB`."""

    # A CLI that has exited: no process has this pid.
    EXITED = 999_999_990

    def setUp(self) -> None:
        super().setUp()
        self.write("src/app.py", "x = 1\n")
        self.commit("add the app module")

    def said_in(self, chat: str, prompt: str = "+merge", cwd=None) -> None:
        """The founder's message to `chat`, through the hook that reads their messages."""
        self.run_hook("prompt-capture", {"session_id": chat, "hook_event_name": "UserPromptSubmit",
                                         "prompt": prompt}, cwd=cwd or self.repo)

    def merge(self, number: int, chat: str):
        """The incident's command, run the way the harness runs it: request, then response."""
        return self.ran("Bash", {"command": f"gh pr merge {number} --admin --squash --delete-branch"},
                        chat)

    def allowed(self, proc, what: str) -> None:
        self.assertNotEqual("deny", self.decision(proc), f"{what}: {self.reason(proc)}")

    def refused(self, proc, what: str) -> None:
        self.assertEqual("deny", self.decision(proc), f"{what} merged on a word it was not given")

    def finished_work(self) -> None:
        """Chat s1's work with a test the Stop gate's own pytest runs and passes, and its pull
        request #48, which the finish hands off."""
        self.write("tests/test_ok.py", "def test_ok():\n    assert True\n")
        self.commit("a test")
        self.claim_a_task("s1", "src/app.py", "tests/test_ok.py")
        self.write("src/app.py", "x = 2\n")
        self.commit("the work")
        self.open_a_pr()

    def finish(self):
        return self.gate("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                           "stop_hook_active": False})

    def harness(self, chat: str) -> str:
        return hookio.harness_of(sid(self.repo, chat), str(self.repo))

    def runs_as(self, tree, pid: int, chat: str) -> None:
        """Which process `chat` runs as in `tree`, as SessionStart would stamp it."""
        from claude_bestpractice import sessions
        from claude_bestpractice.gitctx import resolve

        ctx = resolve(tree)
        identity = sid(tree, chat)
        record = sessions.get(ctx, identity) or session_record_for(ctx, identity, pid)
        record.pid, record.pid_trust = pid, sessions.PID_TRUST_OWNER
        sessions.register(ctx, record)

    def said_then_resumed(self, chat: str = "chatA") -> None:
        """`chat` hears the word in a tree of its own, its CLI exits, and the same conversation is
        resumed (`--resume`, or `/resume` of it) as a new process in the main checkout (#241)."""
        tree = self.tmp / "tree"
        git(["worktree", "add", "-q", "-b", "feat/w", str(tree)], self.repo)
        self.run_hook("session-start", {"session_id": chat, "hook_event_name": "SessionStart",
                                        "source": "startup"}, cwd=tree)
        self.said_in(chat, cwd=tree)
        self.runs_as(tree, self.EXITED, chat)
        self.run_hook("session-start", {"session_id": chat, "hook_event_name": "SessionStart",
                                        "source": "resume"}, cwd=self.repo)
        self.runs_as(self.repo, os.getpid(), chat)


class TestAnotherChatCannotSpendIt(ChatsCase):
    def test_the_incident_two_admin_merges_in_a_chat_the_word_was_never_said_to(self):
        """The repro of 07.12, as it ran: chat B, never spoken to, merges two of its own."""
        self.assertIn(config.APPROVE_MERGE, config.approvals_in(ASKED_FOR), "precondition: 0047")
        self.start("chatA")
        self.start("chatB")
        self.said_in("chatA", ASKED_FOR)
        self.open_pr(1361, "fix/a", "chatB")
        self.open_pr(1362, "fix/b", "chatB")
        self.refused(self.merge(1361, "chatB"), "#1361 in chat B")
        self.refused(self.merge(1362, "chatB"), "#1362 in chat B")

    def test_a_pull_request_nobody_here_opened_is_not_another_chats_to_merge(self):
        self.start("chatA")
        self.start("chatB")
        self.said_in("chatA")
        self.refused(self.merge(501, "chatB"), "#501, from the website, in chat B")

    def test_the_chat_that_said_it_does_not_spend_it_on_another_chats_pull_request(self):
        """#192 for the one merge: a sibling told to leave its pull request alone has it merged
        by a word said to somebody else. A word naming pull requests never reached a sibling's
        (decision 0023); the one merge reached every one of them."""
        self.start("chatA")
        self.start("chatB")
        self.open_pr(71, "feat/b", "chatB")
        self.said_in("chatA")
        self.refused(self.merge(71, "chatA"), "chat B's #71 in chat A")


class TestTheChatThatSaidItKeepsIt(ChatsCase):
    def test_another_chat_spending_its_own_word_leaves_this_ones_standing(self):
        self.start("chatA")
        self.start("chatB")
        self.said_in("chatA")
        self.said_in("chatB")
        self.open_pr(71, "feat/b", "chatB")
        self.allowed(self.merge(71, "chatB"), "chat B's #71 on chat B's word")
        self.open_pr(61, "feat/a", "chatA")
        self.allowed(self.merge(61, "chatA"), "chat A's #61 on chat A's word")

    def test_a_resumed_chat_still_holds_its_word_after_another_chat_spent_theirs(self):
        self.said_then_resumed("chatA")
        self.start("chatB")
        self.said_in("chatB")
        self.open_pr(71, "feat/b", "chatB")
        self.allowed(self.merge(71, "chatB"), "chat B's #71 on chat B's word")
        self.open_pr(61, "feat/a", "chatA")
        self.allowed(self.merge(61, "chatA"), "resumed chat A's #61 on the word said before")


class TestTheUpgradeForgetsAWordNoChatSaid(ChatsCase):
    def test_a_word_an_older_version_left_with_no_chat_is_gone_after_the_upgrade(self):
        """The state the incident left: the one merge, kept for the clone. The upgrade's
        session start runs the repairs (`migrate._REPAIRS`)."""
        config.record_switches(self.ctx(), {config.APPROVE_MERGE: "yes"})
        self.start("chatB")
        left = (config.asked_for(self.ctx(), config.APPROVE_MERGE) or "").split()
        self.assertNotIn("yes", left, "the clone-wide word outlived the upgrade")
        self.open_pr(1361, "fix/a", "chatB")
        self.refused(self.merge(1361, "chatB"), "#1361 in chat B")

    def test_a_word_with_no_chat_on_it_covers_no_merge(self):
        """Written after the upgrade by a session still running the older version in the same
        clone: no chat is named, so no chat may spend it."""
        self.start("chatB")
        config.record_switches(self.ctx(), {config.APPROVE_MERGE: "yes"})
        self.open_pr(1361, "fix/a", "chatB")
        self.refused(self.merge(1361, "chatB"), "#1361 in chat B")

    def test_the_upgrade_takes_merged_pull_requests_off_the_pool(self):
        """A merged one can never merge again, and a refusal listing it says the word still
        names it (#293). A closed one stays: it carries to the pull request its branch opens
        into another base (`pullrequest._carried`, #279)."""
        for number, head in ((61, "feat/a"), (62, "feat/b"), (63, "feat/c")):
            self.open_pr(number, head, "chatA")
        ctx = self.ctx()
        entries = {row["branch"]: pullrequest._entry(row) for row in pullrequest.outstanding(ctx)}
        pullrequest.settle(ctx, "feat/a", pullrequest.MERGED)
        pullrequest.settle(ctx, "feat/c", pullrequest.CLOSED)
        config.record_switches(ctx, {config.MERGE_POOL: " ".join(
            [entries["feat/a"], entries["feat/b"], entries["feat/c"], "#61", "#77", "o/other#5"])})

        migrate.repair(self.ctx())

        pool = set((config.asked_for(self.ctx(), config.MERGE_POOL) or "").split())
        self.assertEqual({entries["feat/b"], entries["feat/c"], "#77", "o/other#5"}, pool)


class TestEachSpendIsWrittenDown(ChatsCase):
    def spent(self) -> list[dict]:
        rows = store.read_jsonl(store.tier_b(self.ctx(), founder.WORDS))
        return [row for row in rows if isinstance(row, dict) and row.get("spent")]

    def test_the_one_merge_is_logged_with_its_chat_and_pull_request(self):
        self.start("chatA")
        self.said_in("chatA")
        self.open_pr(61, "feat/a", "chatA")
        self.allowed(self.merge(61, "chatA"), "precondition: #61 on chat A's word")
        self.assertIn((config.APPROVE_MERGE, self.harness("chatA"), 61),
                      [(row.get("spent"), row.get("harness"), row.get("number"))
                       for row in self.spent()])

    def test_a_merge_of_a_pull_request_the_word_named_is_logged_too(self):
        self.start("chatA")
        self.open_pr(62, "feat/b", "chatA")
        self.said_in("chatA")
        self.allowed(self.merge(62, "chatA"), "precondition: #62, named by chat A's word")
        self.assertIn((config.APPROVE_MERGE, self.harness("chatA"), 62),
                      [(row.get("spent"), row.get("harness"), row.get("number"))
                       for row in self.spent()])


class TestAFinishIsNotToldToMergeOnAnotherChatsWord(ChatsCase):
    """The Stop gate asks the same question of the word (`merge_waiting_on_the_run`): told
    "the founder's `+merge` that covers it stands. Merge it now", the session merges and is
    refused, or merges where the gate is not asked."""

    def test_a_word_said_in_another_chat_is_not_said_to_cover_it(self):
        self.start()
        self.finished_work()
        self.start("chatA")
        self.said_in("chatA")
        self.assertNotIn(f"gh pr merge {self.PR_NUMBER}", self.finish().stderr)
