"""Card 0167: bookkeeping about which card holds a file never interrupts a turn.

Issue #494 (avanturer/dovodchik, 05.12 02:34 MSK): the files a chat's work changed in its tree on
feat/32-cards were put on card 0023, the one card it held, which named another branch and other
work, while card 0036, waiting in `next`, named two of them by their own path; and each time the
chat was told so in a message that arrived as another session's, a turn of its own, three times in
forty minutes. This repository's main session, holding sixteen cards, had every such file put on
the first of them, card 0150, and was told so four times while it integrated.

The cause. The Stop gate (`evidence-gate`, `_put_on_the_board`) puts what the session wrote that
no card of its own names on `held[0]`, the first card `plan.held_by` gives, whatever branch it was
claimed for and whatever card names the file; `plan.note_written`, at each write, does the same to
the card's list of files in flight. The line saying so goes to the session's OWN inbox
(`inbox.post(ctx, rec.session_id, ...)`), which `pre-tool` drains into the session's own messaging
socket at its next tool call: Claude Code shows it as a cross-session message, a turn.

What the founder sees afterwards: no such message; one line at the end of the turn on their own
screen (the Stop's `systemMessage`); a file a waiting card names left to that card; a file no card
names put on the card held for this tree's branch, and on none where that is not exactly one.
"""

from __future__ import annotations

import json
import time

from helpers import RepoCase, add_origin, git, sid

from claude_bestpractice import inbox, migrate, plan

from test_gates import GateCase

SAYS_WROTE = "now names what this session wrote"

# The branch the session's tree is on, as the dovodchik chat's s2 tree was.
HERE = "feat/32-cards"
# Branches other trees of the chat claimed cards for: its agents' trees.
ELSEWHERE = "worktree-agent-a6d5ae18d9e4e5dce"
ELSEWHERE_TOO = "worktree-agent-a052596786917e126"

# What card 0036 named by their own paths, and what no card named.
NAMED_BY_THE_WAITING_CARD = ("src/dovodchik/agent/cards.py", "src/dovodchik/agent/turn.py")
NAMED_BY_NO_CARD = "scenarios/crowd_coverage.json"

# The previous version's line, as it sits in an inbox not yet drained.
AN_OLD_LINE = ('claude-bestpractice: card 0023 "Intake" now names what this session wrote and no '
               'card of its own did: src/dovodchik/agent/cards.py.')


class BookkeepingCase(GateCase):
    """A clone with an origin whose trunk is main, the session's tree on `HERE`, started."""

    def setUp(self) -> None:
        super().setUp()
        self.write("app.py", "VERSION = 1\n")
        self.commit("a project to work on")
        add_origin(self.repo, self.tmp)
        git(["switch", "-q", "-c", HERE], self.repo)
        self.start()

    def holds(self, title: str, branch: str, *paths: str) -> plan.Task:
        """A card this session holds, claimed for `branch`."""
        ctx = self.ctx()
        card = plan.add(ctx, title, paths=list(paths), done_when="stated", branch=branch)
        taken, error = plan.claim(ctx, card.id, sid(self.repo, "s1"), branch)
        self.assertIsNotNone(taken, error)
        return card

    def waiting(self, title: str, branch: str, *paths: str) -> plan.Task:
        """A card in `next` nobody holds, as a planner files one for an implementer."""
        return plan.add(self.ctx(), title, paths=list(paths), done_when="stated", branch=branch)

    def finished(self):
        time.sleep(0.02)
        return self.stop()

    def paths_of(self, card: plan.Task) -> list[str]:
        return list(plan.find(self.ctx(), card.id).paths)

    def held_ids(self) -> list[str]:
        return sorted(card.id for card in plan.held_by(self.ctx(), sid(self.repo, "s1")))

    def cards_naming(self, rel: str, but: tuple[str, ...] = ()) -> list[str]:
        """Every card on the ledger, in any state, that names `rel`, but the ones in `but`."""
        return sorted(card.id for state in plan.STATES for card in plan.load_all(self.ctx(), state)
                      if card.id not in but and any(plan.covers(named, rel) for named in card.paths))

    def queued(self) -> list[str]:
        """The lines queued for this session's next tool call that say a card names its files."""
        return [str(note.get("text")) for note in inbox.pending(self.ctx(), sid(self.repo, "s1"))
                if SAYS_WROTE in str(note.get("text"))]

    @staticmethod
    def shown_to_the_founder(proc) -> str:
        """The Stop's `systemMessage`: the harness shows it to the founder and not to the model."""
        try:
            payload = json.loads(proc.stdout or "{}")
        except ValueError:
            return ""
        return str(payload.get("systemMessage") or "") if isinstance(payload, dict) else ""


class TestTheLineIsNoMessage(BookkeepingCase):
    def test_the_stop_queues_no_message_for_its_own_session(self):
        """Criterion 1: what the Stop put on a card reaches no inbox, so no turn is spent on it."""
        card = self.holds("the release notes", HERE, "notes/a.md")
        self.write("src/b.py", "x = 1\n")

        proc = self.finished()

        self.assertIn("src/b.py", self.paths_of(card), proc.stderr)
        self.assertEqual([], self.queued(), proc.stderr)

    def test_the_founder_is_shown_the_line_when_the_turn_ends(self):
        """Criterion 2: the one line decision 0144 keeps is the Stop's own, to the founder only."""
        card = self.holds("the release notes", HERE, "notes/a.md")
        self.write("src/b.py", "x = 1\n")

        proc = self.finished()

        shown = self.shown_to_the_founder(proc)
        self.assertIn(card.id, shown, (proc.stdout, proc.stderr))
        self.assertIn("src/b.py", shown, (proc.stdout, proc.stderr))
        self.assertNotIn(SAYS_WROTE, proc.stderr)


class TestALineTheOldVersionQueued(RepoCase):
    def test_it_is_not_delivered_after_the_upgrade(self):
        """Criterion 3: the upgrade's repair drops it, and keeps every other queued note."""
        ctx = self.ctx()
        inbox.post(ctx, "s1-tree", AN_OLD_LINE, sender="claude-bestpractice")
        inbox.post(ctx, "s1-tree", "the suite is RED on src/dovodchik/web/app.py", sender="s2-tree")

        migrate.repair(ctx)

        left = [str(note.get("text")) for note in inbox.pending(ctx, "s1-tree")]
        self.assertFalse([text for text in left if SAYS_WROTE in text], left)
        self.assertIn("the suite is RED on src/dovodchik/web/app.py", left)


class TestAFileAWaitingCardNames(BookkeepingCase):
    def test_it_is_put_on_no_other_card(self):
        """Criterion 4: card 0036 waits in `next` naming cards.py; the card held for this branch
        does not take it, and nothing is said."""
        held = self.holds("Intake", HERE, "src/dovodchik/web")
        waiting = self.waiting("A3c cards", ELSEWHERE, *NAMED_BY_THE_WAITING_CARD)
        for rel in NAMED_BY_THE_WAITING_CARD:
            self.write(rel, "# edited after the merge\n")

        proc = self.finished()

        self.assertEqual(["src/dovodchik/web"], self.paths_of(held), proc.stderr)
        for rel in NAMED_BY_THE_WAITING_CARD:
            self.assertEqual([], self.cards_naming(rel, but=(waiting.id,)), rel)
        self.assertEqual([], self.queued(), proc.stderr)


class TestSeveralHeldCards(BookkeepingCase):
    def test_a_file_goes_on_the_card_held_for_this_branch_not_the_first(self):
        """Criterion 5: the card an agent's tree claimed comes first; this tree's card takes it."""
        first = self.holds("an agent's card", ELSEWHERE, "notes/a.md")
        this = self.holds("this tree's card", HERE, "notes/b.md")
        self.write("src/c.py", "x = 1\n")

        proc = self.finished()

        self.assertIn("src/c.py", self.paths_of(this), proc.stderr)
        self.assertNotIn("src/c.py", self.paths_of(first), proc.stderr)

    def test_with_no_card_held_for_this_branch_the_file_goes_on_none(self):
        """Criterion 6: this repository's integrating session, every card on an agent's branch."""
        first = self.holds("an agent's card", ELSEWHERE, "notes/a.md")
        second = self.holds("another agent's card", ELSEWHERE_TOO, "notes/b.md")
        self.write("src/c.py", "x = 1\n")

        proc = self.finished()

        self.assertEqual([], self.cards_naming("src/c.py"), proc.stderr)
        self.assertEqual(sorted([first.id, second.id]), self.held_ids(), proc.stderr)
        self.assertEqual([], self.queued(), proc.stderr)

    def test_the_one_card_held_for_another_branch_takes_nothing_written_here(self):
        """Criterion 6: the dovodchik chat held only 0023, claimed in its agent's tree; what its
        s2 tree wrote that no card names goes on no card, and none is filed or taken for it."""
        intake = self.holds("Intake", ELSEWHERE, "src/dovodchik/web")
        self.write(NAMED_BY_NO_CARD, "{}\n")

        proc = self.finished()

        self.assertEqual(["src/dovodchik/web"], self.paths_of(intake), proc.stderr)
        self.assertEqual([], self.cards_naming(NAMED_BY_NO_CARD), proc.stderr)
        self.assertEqual([intake.id], self.held_ids(), proc.stderr)

    def test_with_two_cards_held_for_this_branch_the_file_goes_on_none(self):
        """Criterion 6: two cards answer, so neither is guessed."""
        first = self.holds("card A", HERE, "notes/a.md")
        second = self.holds("card B", HERE, "notes/b.md")
        self.write("src/c.py", "x = 1\n")

        proc = self.finished()

        self.assertNotIn("src/c.py", self.paths_of(first), proc.stderr)
        self.assertNotIn("src/c.py", self.paths_of(second), proc.stderr)


class TestTheFilesInFlightAtEachWrite(RepoCase):
    """`plan.note_written`, which `pre-tool` calls at each write, by the same rule."""

    SESSION = "s1-tree"

    def setUp(self) -> None:
        super().setUp()
        add_origin(self.repo, self.tmp)
        git(["switch", "-q", "-c", HERE], self.repo)

    def holds(self, title: str, branch: str, *paths: str) -> plan.Task:
        ctx = self.ctx()
        card = plan.add(ctx, title, paths=list(paths), done_when="stated", branch=branch)
        taken, error = plan.claim(ctx, card.id, self.SESSION, branch)
        self.assertIsNotNone(taken, error)
        return card

    def in_flight(self, card: plan.Task) -> list[str]:
        return list(plan.find(self.ctx(), card.id).also_wrote)

    def test_a_write_is_noted_on_the_card_held_for_this_branch(self):
        """Criterion 5, at the write."""
        first = self.holds("an agent's card", ELSEWHERE, "notes/a.md")
        this = self.holds("this tree's card", HERE, "notes/b.md")

        plan.note_written(self.ctx(), self.SESSION, ["src/c.py"])

        self.assertIn("src/c.py", self.in_flight(this))
        self.assertNotIn("src/c.py", self.in_flight(first))

    def test_a_write_with_no_card_held_for_this_branch_is_noted_on_none(self):
        """Criterion 6, at the write."""
        first = self.holds("an agent's card", ELSEWHERE, "notes/a.md")
        second = self.holds("another agent's card", ELSEWHERE_TOO, "notes/b.md")

        plan.note_written(self.ctx(), self.SESSION, ["src/c.py"])

        self.assertNotIn("src/c.py", self.in_flight(first))
        self.assertNotIn("src/c.py", self.in_flight(second))

    def test_a_write_a_waiting_card_names_is_noted_on_no_card(self):
        """Criterion 4, at the write."""
        this = self.holds("this tree's card", HERE, "notes/b.md")
        plan.add(self.ctx(), "A3c cards", paths=list(NAMED_BY_THE_WAITING_CARD), done_when="stated",
                 branch=ELSEWHERE)

        plan.note_written(self.ctx(), self.SESSION, [NAMED_BY_THE_WAITING_CARD[0]])

        self.assertNotIn(NAMED_BY_THE_WAITING_CARD[0], self.in_flight(this))


if __name__ == "__main__":
    import unittest

    unittest.main()
