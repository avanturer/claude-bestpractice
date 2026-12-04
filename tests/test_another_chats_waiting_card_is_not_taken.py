"""A waiting card another chat filed is not handed to this chat's write (card 0151).

Live on 05.12 at 00:46 MSK, in a founder's repository: a planner agent held no card and wrote a new
test, `tests/test_facts_reach_the_customer_in_the_code_card.py`. Card 0023 waited in `next`: filed
on 30.11 by another chat, on branch `feat/12-intake`, naming `tests` and `docs` among its files.
`plan.claim_for` asked `plan.covering` for a waiting card naming the path, a folder names every file
beneath it, and 0023 was claimed for the planner. Its owner and branch moved to the planner's tree,
the chat's later writes went into its `also_wrote`, both reviewers the chat started were briefed
"This agent works under card 0023", and 0036, the package's own card, stayed ownerless. Cards 0024
to 0028, filed by the same planning chat, name `tests` and `docs` too: with 0023 out of the way
the next of them would have been taken the same way.

What stays is in `test_the_chats_own_waiting_card_is_still_taken.py` and #368's
`test_a_write_goes_on_the_card_that_covers_it.py`.
"""

from __future__ import annotations

import os
import subprocess
import sys

from helpers import BIN, RepoCase, git, session_record_for, sid

from claude_bestpractice import gitctx, plan, sessions

THIS_PROCESS = os.getpid()
# What the founder had last said to the chat whose agent wrote, word for word.
FOUNDER_SAYS = "а то что ты пока субагентов не вызываешь это норм плагин не говорит разве так делать?"
NEW_TEST = "tests/test_facts_reach_the_customer_in_the_code_card.py"


class AnotherChatsCard(RepoCase):
    """Chat S, whose agent writes, and chat O, which filed a card for later and left it waiting."""

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_old.py", "def test_old():\n    pass\n")
        self.write("docs/guide.md", "guide\n")
        self.write("src/web/app.py", "app = 1\n")
        self.commit("history")
        self.hook("session-start", self.repo, "S", hook_event_name="SessionStart")

    def hook(self, gate, cwd, session, **event):
        return self.run_hook(gate, {"session_id": session, **event}, cwd=cwd)

    def cli(self, cwd, session, *args):
        env = {**os.environ, "CLAUDE_CODE_SESSION_ID": session}
        return subprocess.run([sys.executable, str(BIN / "claude-bp-plan"), *args],
                              capture_output=True, text=True, cwd=str(cwd), env=env, timeout=120)

    def intake_tree(self):
        """The tree chat O planned from, on the branch the incident's card carried."""
        tree = self.tmp / "intake"
        git(["worktree", "add", "-q", "-b", "feat/12-intake", str(tree)], self.repo)
        return tree

    def filed(self, session, where, title, paths) -> plan.Task:
        """A planned card `session` files from `where` with `claude-bp-plan add`, waiting in `next`."""
        added = self.cli(where, session, "add", title, "--paths", ",".join(paths),
                         "--done-when", "what the card says is done")
        self.assertEqual(0, added.returncode, added.stderr)
        card = plan.find(self.ctx(), added.stdout.split()[0])
        self.assertIsNotNone(card)
        self.assertEqual((plan.NEXT, ""), (card.state, card.owner))
        return card

    def filed_by_another_chat(self, where, *paths: str) -> plan.Task:
        """Chat O files a planned card from `where` and leaves it waiting in `next`."""
        self.hook("session-start", where, "O", hook_event_name="SessionStart")
        return self.filed("O", where, "Intake API and outgoing events", paths)

    def filed_by_this_chat(self, where, *paths: str) -> plan.Task:
        """Chat S files the package's card from `where`: its planner's tree, or the main checkout."""
        return self.filed("S", where, "A3c facts as a card", paths)

    def set_down_by(self, session, where, card: plan.Task) -> plan.Task:
        """`session` claims the card from `where` and pauses it: it waits in `paused`, nobody's."""
        claimed = self.cli(where, session, "claim", card.id)
        self.assertEqual(0, claimed.returncode, claimed.stderr)
        paused = self.cli(where, session, "pause", card.id, "--blocker", "the founder's go-ahead")
        self.assertEqual(0, paused.returncode, paused.stderr)
        card = plan.find(self.ctx(), card.id)
        self.assertEqual((plan.PAUSED, ""), (card.state, card.owner))
        return card

    def agents_tree(self, name: str = "agent-planner"):
        """A tree an agent of chat S works in, S's own process in both trees (as #368 pins it), and
        the founder's words S was given."""
        tree = self.add_worktree(name)
        for where in (self.repo, tree):
            ctx = gitctx.resolve(where)
            identity = sid(where, "S")
            record = sessions.get(ctx, identity) or session_record_for(ctx, identity, THIS_PROCESS)
            record.pid, record.pid_trust = THIS_PROCESS, sessions.PID_TRUST_OWNER
            sessions.register(ctx, record)
        self.hook("prompt-capture", self.repo, "S", hook_event_name="UserPromptSubmit", prompt=FOUNDER_SAYS)
        return tree

    def agent_writes(self, tree, rel):
        return self.hook("pre-tool", tree, "S", hook_event_name="PreToolUse", tool_name="Write",
                         tool_input={"file_path": str(tree / rel), "content": "x = 1\n"},
                         agent_id="a6d5ae18d9e4e5dce", agent_type="bestpractice:planner")

    def assert_claimed(self, card: plan.Task, proc) -> None:
        """The write went, on this card, and the card is in `doing`."""
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        self.assertIn(f"card {card.id}", proc.stdout)
        self.assertEqual(plan.DOING, plan.find(self.ctx(), card.id).state)

    def assert_left_as_it_was(self, before: plan.Task, proc) -> None:
        """The write went, and the other chat's card is as it was filed: in its state, nobody's,
        on its branch, its files unchanged and none noted on it."""
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        self.assertNotIn(f"card {before.id}", proc.stdout)
        after = plan.find(self.ctx(), before.id)
        self.assertEqual((before.state, "", before.branch, before.paths, []),
                         (after.state, after.owner, after.branch, after.paths, after.also_wrote))


class TestAWaitingCardOfAnotherChatIsNotTaken(AnotherChatsCard):
    def test_a_card_naming_the_tests_folder_is_not_claimed_for_a_new_test(self):
        """The incident as it was: filed on another branch, naming `tests` and `docs`."""
        card = self.filed_by_another_chat(self.intake_tree(), "src/web", "src/web/app.py", "tests",
                                          "README.md", "docs")
        self.assertEqual("feat/12-intake", card.branch)
        self.assert_left_as_it_was(card, self.agent_writes(self.agents_tree(), NEW_TEST))

    def test_a_card_filed_in_the_main_checkout_is_not_claimed_either(self):
        """Not a matter of branch: chat S has a record in the main checkout too, on its branch."""
        card = self.filed_by_another_chat(self.repo, "tests", "docs")
        self.assert_left_as_it_was(card, self.agent_writes(self.agents_tree(), NEW_TEST))

    def test_a_card_naming_the_file_itself_is_not_claimed(self):
        """0023 named `src/dovodchik/store.py` too, which the package's implementer wrote next. Not a
        matter of folders: this card names the one file and no folder at all."""
        card = self.filed_by_another_chat(self.intake_tree(), "src/web/app.py")
        self.assert_left_as_it_was(card, self.agent_writes(self.agents_tree(), "src/web/app.py"))

    def test_a_card_another_chat_paused_is_not_claimed(self):
        intake = self.intake_tree()
        card = self.set_down_by("O", intake, self.filed_by_another_chat(intake, "docs", "tests"))
        self.assert_left_as_it_was(card, self.agent_writes(self.agents_tree(), "docs/facts.md"))

    def test_a_card_the_chat_filed_and_another_chat_paused_is_not_taken_from_it(self):
        """Who set a paused card down is whose it is, not who filed it (assumption 3)."""
        tree = self.agents_tree()
        intake = self.intake_tree()
        self.hook("session-start", intake, "O", hook_event_name="SessionStart")
        card = self.set_down_by("O", intake, self.filed_by_this_chat(self.repo, "docs", "tests"))
        self.assert_left_as_it_was(card, self.agent_writes(tree, "docs/facts.md"))

    def test_a_card_with_no_record_of_who_filed_it_is_not_claimed_by_any_chat(self):
        """The you_kassa_mcp cards 0024 and 0026 to 0028: filed before any filer was recorded,
        naming `tests` (assumption 1). Neither chat's write takes it."""
        card = plan.add(self.ctx(), "PostgreSQL as the working database", branch="feat/live-ready",
                        paths=["src/web", "tests", "docs"], done_when="stated")
        self.assertEqual("", card.opened_by)
        self.assert_left_as_it_was(card, self.agent_writes(self.agents_tree(), NEW_TEST))
        intake = self.intake_tree()
        self.hook("session-start", intake, "O", hook_event_name="SessionStart")
        self.hook("prompt-capture", intake, "O", hook_event_name="UserPromptSubmit",
                  prompt="add the intake tests")
        proc = self.hook("pre-tool", intake, "O", hook_event_name="PreToolUse", tool_name="Write",
                         tool_input={"file_path": str(intake / "tests/test_intake_api.py"), "content": ""})
        self.assert_left_as_it_was(card, proc)


class TestTheWriteGoesOnACardOfTheChatsOwn(AnotherChatsCard):
    def test_the_write_is_on_a_card_the_chat_holds_that_names_the_file(self):
        other = self.filed_by_another_chat(self.intake_tree(), "src/web", "tests", "docs")
        tree = self.agents_tree()
        proc = self.agent_writes(tree, NEW_TEST)
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        held = plan.held_by(self.ctx(), sid(tree, "S"))
        self.assertNotIn(other.id, [card.id for card in held])
        self.assertTrue(held, "the write is on no card of the chat's")
        self.assertIn(f"card {held[0].id}", proc.stdout)
        self.assertTrue(any(NEW_TEST in card.paths or NEW_TEST in card.also_wrote for card in held))

    def test_the_chats_own_card_naming_the_file_takes_it_over_another_chats_lower_card(self):
        """Both cover the write: another chat's card numbered first, naming `tests`, and the card the
        chat's planner filed naming the test itself, as 0023 and 0036 did. The write is on 0036."""
        other = self.filed_by_another_chat(self.intake_tree(), "src/web", "tests", "docs")
        planner = self.agents_tree()
        own = self.filed_by_this_chat(planner, "src/agent/cards.py", NEW_TEST)
        self.assertLess(other.id, own.id)
        proc = self.agent_writes(planner, NEW_TEST)
        self.assert_left_as_it_was(other, proc)
        self.assert_claimed(own, proc)

    def test_an_agent_the_chat_starts_next_is_not_briefed_under_the_other_card(self):
        """Both reviewers the chat started after the write were told "works under card 0023"."""
        other = self.filed_by_another_chat(self.intake_tree(), "src/web", "tests", "docs")
        self.agent_writes(self.agents_tree(), NEW_TEST)
        brief = self.hook("subagent-brief", self.repo, "S", hook_event_name="SubagentStart",
                          agent_id="a1", agent_type="bestpractice:independent-reviewer").stdout
        self.assertNotIn(f"works under card {other.id}", brief)
        self.assertNotIn(f"holds card {other.id}", brief)
