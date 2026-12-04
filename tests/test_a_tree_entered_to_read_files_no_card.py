"""Card 0135: what a tree held before the chat started is not the chat's work.

On 04.12 at 17:58 MSK a you_kassa_mcp chat, started in a folder that is no git repository, ran a
grep and a JSON read with its shell in the dovodchik repository. Its Stop filed card 0035 "work on
main" there in its name, source "the founder's message", naming two untracked files dated 30.11,
and told the chat it had written them. Cards 0032-0034 "work on feat/12-intake" are the same: three
chats entered the feat/12-intake worktree and each was filed for the untracked tests it had held
since 01.12.

The cause: a hook that finds no record of the session in a tree (`sessions.own_record`) registers
it there (`sessions.adopt`) with the branch point for a baseline (`sessions.branch_point`), a plain
commit. `gitctx.changed_files` subtracts the untracked files a baseline recorded (`_untracked_at`,
the baseline's third parent), and that baseline records none, so every untracked file in the tree
reads as the session's, and on a branch every commit since it left the trunk as well. The Stop then
files them (`_put_on_the_board`, `_a_card_taken`) and runs the suite over them.

What the tree held before the chat started is no work of the chat's. What the chat writes there
itself, before or after its record is made or lost, is still its own: on its card, and verified.
Every scenario runs the real hooks as Claude Code sends them, with the transcript the chat has kept
since it started an hour ago in a folder outside every repository.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from helpers import a_transcript, add_origin, git, session_record_for, sid, turn

from claude_bestpractice import inbox, plan, sessions, store
from claude_bestpractice.gitctx import resolve

from test_gates import GateCase

DAY = 86400.0

# What the dovodchik tree held, untracked, since 30.11: a test under .claude/, which the Stop
# judges (a test is never exempt), and a source file of the project.
LEFT_UNDER_CLAUDE = ".claude/claude-bestpractice/amend0002/test_chat_limits.py"
LEFT_IN_THE_PROJECT = "scratch/pay_test_card.py"
LEFT = (LEFT_UNDER_CLAUDE, LEFT_IN_THE_PROJECT)

# What the feat/12-intake worktree held: tests left untracked since 01.12, and a commit of the
# branch's own made before the chat started.
LEFT_IN_THE_SIBLINGS_TREE = ("tests/test_intake_api.py", "tests/intake_stand.py")
COMMITTED_BEFORE = "src/intake.py"

SAYS_WROTE = "now names what this session wrote"


def _dated(path: Path, text: str, at: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.utime(path, (at, at))


class EnteredCase(GateCase):
    """A project on main with an origin, holding untracked files from four days ago, and a chat
    that started an hour ago elsewhere and has not been in it yet."""

    def setUp(self) -> None:
        super().setUp()
        self.runs = self.tmp / "runs.txt"
        self.configure(test_command=[sys.executable, "-c",
                                     f"open({str(self.runs)!r}, 'a').write('x')"])
        self.write("src/app.py", "VERSION = 1\n")
        self.commit("a project to work on")
        add_origin(self.repo, self.tmp)
        self.long_ago = time.time() - 4 * DAY
        for rel in LEFT:
            _dated(self.repo / rel, f"# {rel}, left here days ago\n", self.long_ago)
        self.elsewhere = self.tmp / "you_kassa_mcp"
        self.elsewhere.mkdir()
        self.transcript = a_transcript(
            self.tmp / "chat.jsonl",
            turn("посмотри, какие имена инструментов отдаёт сервер", time.time() - 3600,
                 cwd=str(self.elsewhere)))

    # -- the chat's moves, as Claude Code makes them ------------------------------------------

    def event(self, where: Path, **extra) -> dict:
        return {"session_id": "s1", "cwd": str(where), "transcript_path": str(self.transcript),
                **extra}

    def reads_in(self, where: Path, *argv: str) -> None:
        """A read-only command the chat runs with its shell in `where`: through `pre-tool`, then
        run."""
        command = " ".join(argv)
        gated = self.gate("pre-tool", self.event(where, hook_event_name="PreToolUse",
                                                 tool_name="Bash",
                                                 tool_input={"command": command}))
        self.assertNotEqual("deny", self.hook_decision(gated), self.hook_reason(gated))
        subprocess.run(argv, cwd=str(where), capture_output=True, text=True, timeout=60)

    def stops_in(self, where: Path):
        return self.gate("evidence-gate", self.event(where, hook_event_name="Stop",
                                                     stop_hook_active=False))

    # -- what the ledger, the chat and the suite were left with -------------------------------

    def cards(self, *trees: Path) -> dict[str, list[str]]:
        """Every card on the ledgers these trees read, by id: the paths it names."""
        found: dict[str, list[str]] = {}
        for tree in trees or (self.repo,):
            ctx = resolve(tree)
            for state in plan.STATES:
                for card in plan.load_all(ctx, state):
                    found[card.id] = list(card.paths)
        return found

    def on_a_card(self, rel: str, *trees: Path) -> list[str]:
        return sorted(card for card, paths in self.cards(*trees).items()
                      if any(plan.covers(named, rel) for named in paths))

    def carded(self, where: Path) -> set[str]:
        ctx = resolve(where)
        return {path for card in plan.held_by(ctx, sid(where, "s1")) for path in card.paths}

    def told_wrote(self, where: Path) -> list[str]:
        return [str(note.get("text")) for note in inbox.pending(resolve(where), sid(where, "s1"))
                if SAYS_WROTE in str(note.get("text"))]

    def suite_ran(self) -> bool:
        return self.runs.exists()


class TestARepositoryEnteredOnlyToRead(EnteredCase):
    def test_a_chat_that_only_reads_in_a_repository_it_entered_files_no_card_there(self):
        """The 04.12 17:58 case: the chat cd's into the project, greps and reads a file, ends its
        turn. The ledger there stays as it was, the chat is told nothing, and no suite runs."""
        self.reads_in(self.repo, "grep", "-rn", "VERSION", "src")
        self.reads_in(self.repo, sys.executable, "-c", "print(open('src/app.py').read())")
        proc = self.stops_in(self.repo)

        self.assertEqual({}, self.cards(self.repo), proc.stderr)
        self.assertEqual([], self.told_wrote(self.repo), proc.stderr)
        self.assertFalse(self.suite_ran(), "the Stop ran the project's tests on the chat's "
                                           "account over files it never wrote")

    def test_a_record_an_older_version_adopted_files_nothing_either(self):
        """The record the incident left: made by a hook of the old code when the chat first
        stood in the tree, its baseline the branch point and nothing recorded of what the tree
        held. No session ever starts in that repository, so nothing at a session start reaches
        it: the next Stop judges it as it judges a new one."""
        ctx = self.ctx()
        rec = session_record_for(ctx, sid(self.repo, "s1"))
        rec.baseline_commit = sessions.branch_point(ctx)
        sessions.register(ctx, rec)

        proc = self.stops_in(self.repo)

        self.assertEqual({}, self.cards(self.repo), proc.stderr)
        self.assertEqual([], self.told_wrote(self.repo), proc.stderr)
        self.assertFalse(self.suite_ran(), proc.stderr)


class TestWhatTheChatWritesWhereItEnteredStaysItsOwn(EnteredCase):
    def test_what_it_writes_after_entering_is_on_its_card_and_nothing_older_is(self):
        """It enters, reads, writes a new file and rewrites one of the old ones: those two are on
        its card and verified; the one it left alone is on no card."""
        self.reads_in(self.repo, "grep", "-rn", "VERSION", "src")
        self.write("src/feature.py", "FEATURE = 1\n")
        self.write(LEFT_IN_THE_PROJECT, "# rewritten by this chat\n")
        proc = self.stops_in(self.repo)

        self.assertLessEqual({"src/feature.py", LEFT_IN_THE_PROJECT}, self.carded(self.repo),
                             proc.stderr)
        self.assertEqual([], self.on_a_card(LEFT_UNDER_CLAUDE, self.repo), proc.stderr)
        self.assertTrue(self.suite_ran(), "what the chat wrote went unverified")

    def test_a_chat_whose_record_is_lost_keeps_its_own_commit_and_nothing_older(self):
        """The chat started in this tree and committed on its branch; then its record went (a
        sibling's reap, an `rm`). The Stop still files and verifies its commit, and still leaves
        the files the tree held before the chat started to nobody."""
        git(["switch", "-q", "-c", "feat/own"], self.repo)
        self.gate("session-start", self.event(self.repo, hook_event_name="SessionStart",
                                              source="startup"))
        self.write("src/own.py", "OWN = 1\n")
        self.commit("the chat's own work")
        ctx = self.ctx()
        record = store.tier_b(ctx, sessions.SESSIONS_DIR) / \
            f"{sessions.safe_id(sid(self.repo, 's1'))}.json"
        self.assertTrue(record.exists(), "the fixture expected the session's record here")
        record.unlink()

        proc = self.stops_in(self.repo)

        self.assertIn("src/own.py", self.carded(self.repo), proc.stderr)
        self.assertTrue(self.suite_ran(), "the chat's own commit went unverified")
        for rel in LEFT:
            self.assertEqual([], self.on_a_card(rel, self.repo), rel)


class TestASiblingsTreeEnteredOnlyToRead(EnteredCase):
    def test_a_chat_that_only_reads_in_a_siblings_tree_files_none_of_its_work(self):
        """Cards 0032-0034: the worktree of a branch another chat made, its own commit from four
        days ago and its untracked tests beside it. The chat cd's in, reads, ends its turn: no
        card names any of it, and no suite runs."""
        tree = self.tmp / "intake"
        git(["worktree", "add", "-q", "-b", "feat/intake", str(tree), "main"], self.repo)
        stamp = f"@{int(self.long_ago)} +0000"
        _dated(tree / COMMITTED_BEFORE, "INTAKE = 1\n", self.long_ago)
        subprocess.run(["git", "add", "-A"], cwd=str(tree), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-qm", "intake: the sibling's work"], cwd=str(tree),
                       check=True, capture_output=True,
                       env={**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})
        for rel in LEFT_IN_THE_SIBLINGS_TREE:
            _dated(tree / rel, f"# {rel}, left here days ago\n", self.long_ago)

        self.reads_in(tree, "grep", "-rn", "INTAKE", "src")
        proc = self.stops_in(tree)

        for rel in (COMMITTED_BEFORE, *LEFT_IN_THE_SIBLINGS_TREE):
            self.assertEqual([], self.on_a_card(rel, self.repo, tree), f"{rel}: {proc.stderr}")
        self.assertEqual([], self.told_wrote(tree), proc.stderr)
        self.assertFalse(self.suite_ran(), proc.stderr)


if __name__ == "__main__":
    import unittest

    unittest.main()
