"""Card 0133: what a merge or a cherry-pick brings into a session's tree is not what it wrote.

The Stop gate puts on a card the session holds every file "this session wrote" that no card of
its own names (decision 0144), and "wrote" is read off the diff of the tree against the session's
baseline (`gitctx.changed_files`). That floor rises past work that arrived from a REMOTE branch
only (`gitctx._arrived_from`), so a local `git merge --no-ff` or `git cherry-pick` of an
implementer's branch, the integration decisions 0173 and 0178 prescribe, read as the session's own
writing. On 04.12 the main session of this repository was told seven times, seconds after such a
merge, "card <X> now names what this session wrote and no card of its own did: <files>", and the
merged files went onto whichever card it held first: card 0129 got card 0130's
tools/check_undefined_globals.py and its tests.

What a merge or a cherry-pick brings belongs to the card whose branch carried it, or to none. What
the session writes itself, before or after the merge, is still put on its card, as before.

Every scenario runs the real hooks over a scratch repository: `session-start`, the session's git
command through `pre-tool` as Claude Code sends it and then run, and the Stop gate.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from unittest import mock

from helpers import add_origin, git, sid

from claude_bestpractice import plan

from test_bookkeeping_never_interrupts_a_turn import BookkeepingCase
from test_gates import JUNIT_PASS, GateCase

# What the implementer's branch carries. Its card names only the first, as card 0130 named only
# startup.py while its branch carried a tool and two tests besides.
CARRIED_BY_ITS_CARD = "src/feature_b.py"
CARRIED_BEYOND_ITS_CARD = ["tools/b_tool.py", "tests/test_b.py"]
MERGED = [CARRIED_BY_ITS_CARD, *CARRIED_BEYOND_ITS_CARD]

# What another branch, which no card names, carries in two commits.
PICKED = ["tools/c_tool.py", "tests/test_c.py"]

# The file the card the session holds first names.
ITS_OWN = "notes/a.md"

SAYS_WROTE = "now names what this session wrote"


class MergeCase(GateCase):
    """A clone with a trunk, a release branch the session works on, an implementer's branch
    `fix/b` and a branch `fix/c`, both cut from the trunk and not merged."""

    def setUp(self) -> None:
        super().setUp()
        self.write("app.py", "VERSION = 1\n")
        self.write(ITS_OWN, "notes\n")
        self.commit("a project to work on")
        add_origin(self.repo, self.tmp)

        git(["switch", "-q", "-c", "fix/b"], self.repo)
        for rel in MERGED:
            self.write(rel, f"# {rel}, written on fix/b\n")
        self.commit("card B's work")

        git(["switch", "-q", "-c", "fix/c", "main"], self.repo)
        self.write(PICKED[0], "# written on fix/c\n")
        self.commit("fix/c: a tool")
        self.write(PICKED[1], "# written on fix/c\n")
        self.commit("fix/c: its test")

        git(["switch", "-q", "-c", "release/v1", "main"], self.repo)
        self.start()

    # -- the session's moves, as Claude Code makes them -------------------------------------

    def in_the_session(self, *argv: str) -> None:
        """A git command the session runs: through `pre-tool` as a Bash call, then run."""
        command = " ".join(arg if " " not in arg else f'"{arg}"' for arg in argv)
        gated = self.gate("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                       "tool_name": "Bash", "tool_input": {"command": command}})
        self.assertNotEqual("deny", self.hook_decision(gated), self.hook_reason(gated))
        subprocess.run(argv, cwd=str(self.repo), check=True, capture_output=True, text=True,
                       timeout=60)

    def holds(self, title: str, branch: str, *paths: str) -> plan.Task:
        """A card this session holds, claimed from `branch`: an implementer's claim in its own
        tree leaves the card naming the implementer's branch, as card 0130 names
        fix/0130-status-bytes."""
        ctx = self.ctx()
        card = plan.add(ctx, title, paths=list(paths), done_when="stated", branch=branch)
        plan.claim(ctx, card.id, sid(self.repo, "s1"), branch)
        return card

    def finished(self):
        time.sleep(0.02)
        self.write("junit.xml", JUNIT_PASS)
        return self.stop()

    # -- what the board and the session were told -------------------------------------------

    def paths_of(self, card: plan.Task) -> set[str]:
        return set(plan.find(self.ctx(), card.id).paths)

    def cards_naming(self, rel: str, but: tuple[str, ...] = ()) -> list[str]:
        """Every card on the ledger, in any state, that names `rel`, but the ones in `but`."""
        return sorted(card.id for state in plan.STATES for card in plan.load_all(self.ctx(), state)
                      if card.id not in but and any(plan.covers(named, rel) for named in card.paths))

    @staticmethod
    def told_wrote(proc) -> list[str]:
        """The lines that told the founder, as the turn ended, that a card now names what the
        session wrote: the Stop's `systemMessage`, never the session's inbox (card 0167)."""
        return [line for line in BookkeepingCase.shown_to_the_founder(proc).splitlines()
                if SAYS_WROTE in line]


class TestAMergedBranchIsNotFiledUnderTheSessionsCard(MergeCase):
    def test_a_no_ff_merge_puts_nothing_on_the_card_the_session_holds_first(self):
        """The 04.12 case: the session holds card A (first) and card B, whose branch is fix/b, and
        merges fix/b with --no-ff. A gains nothing; no card but B names what fix/b carried."""
        a = self.holds("card A: the release notes", "release/v1", ITS_OWN)
        b = self.holds("card B: the feature", "fix/b", CARRIED_BY_ITS_CARD)
        runs = self.tmp / "runs.txt"
        self.configure(test_command=[sys.executable, "-c", f"open({str(runs)!r}, 'a').write('x')"])

        self.in_the_session("git", "merge", "--no-ff", "-m", "Merge fix/b: card B", "fix/b")
        proc = self.stop()

        # What a merge brought is still verified: only the board changes (non-goal 1).
        self.assertTrue(runs.exists(), proc.stderr)
        self.assertEqual({ITS_OWN}, self.paths_of(a), proc.stderr)
        for rel in MERGED:
            self.assertEqual([], self.cards_naming(rel, but=(b.id,)), rel)

    def test_the_session_is_not_told_it_wrote_what_the_merge_brought(self):
        self.holds("card A: the release notes", "release/v1", ITS_OWN)
        self.holds("card B: the feature", "fix/b", CARRIED_BY_ITS_CARD)

        self.in_the_session("git", "merge", "--no-ff", "-m", "Merge fix/b: card B", "fix/b")
        proc = self.finished()

        said = self.told_wrote(proc)
        for rel in MERGED:
            self.assertFalse([line for line in said if rel in line], said)

    def test_a_fast_forward_puts_nothing_on_the_card_the_session_holds_first(self):
        """`git merge --ff-only fix/b`: the commits are fix/b's, and card B names that branch."""
        a = self.holds("card A: the release notes", "release/v1", ITS_OWN)
        b = self.holds("card B: the feature", "fix/b", CARRIED_BY_ITS_CARD)

        self.in_the_session("git", "merge", "--ff-only", "fix/b")
        proc = self.finished()

        self.assertEqual({ITS_OWN}, self.paths_of(a), proc.stderr)
        for rel in MERGED:
            self.assertEqual([], self.cards_naming(rel, but=(b.id,)), rel)

    def test_with_no_card_held_a_merge_files_no_card(self):
        """Nothing the session wrote, so nothing to put on the board: no card is filed or taken
        for a merged branch's files."""
        self.in_the_session("git", "merge", "--no-ff", "-m", "Merge fix/b", "fix/b")
        proc = self.finished()

        for rel in MERGED:
            self.assertEqual([], self.cards_naming(rel), (rel, proc.stderr))


class TestACherryPickIsNotFiledUnderTheSessionsCard(MergeCase):
    def test_picked_commits_go_on_no_card_when_no_card_names_their_branch(self):
        a = self.holds("card A: the release notes", "release/v1", ITS_OWN)
        picked = git(["rev-list", "--reverse", "main..fix/c"], self.repo).split()
        # A minute after the commits it copies: a pick in their second, onto their parent, writes
        # those very commits, the same shas, and is then a fast-forward onto fix/c rather than a pick.
        later = int(git(["log", "-1", "--format=%ct", picked[-1]], self.repo)) + 60

        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": f"{later} +0000"}):
            self.in_the_session("git", "cherry-pick", f"{picked[0]}^..{picked[-1]}")
        self.assertFalse(set(picked) & set(git(["rev-list", "main..HEAD"], self.repo).split()))
        proc = self.finished()

        self.assertEqual({ITS_OWN}, self.paths_of(a), proc.stderr)
        for rel in PICKED:
            self.assertEqual([], self.cards_naming(rel), rel)
        self.assertFalse([line for line in self.told_wrote(proc) if any(rel in line for rel in PICKED)])


class TestWhatTheSessionWritesItselfIsStillFiled(MergeCase):
    def test_its_own_commit_after_the_merge_is_on_its_card_and_the_merge_is_not(self):
        """The version bump the session commits after merging is its own writing, and goes on
        its card; a backup branch at its own commit does not make that commit somebody else's
        (`gitctx._arrived_from`: local branches are never asked)."""
        a = self.holds("card A: the release notes", "release/v1", ITS_OWN)
        self.holds("card B: the feature", "fix/b", CARRIED_BY_ITS_CARD)

        self.in_the_session("git", "merge", "--no-ff", "-m", "Merge fix/b: card B", "fix/b")
        self.write("app.py", "VERSION = 2\n")
        self.in_the_session("git", "commit", "-qam", "v2: the version bump")
        self.in_the_session("git", "branch", "backup-before-rebase")
        proc = self.finished()

        self.assertEqual({ITS_OWN, "app.py"}, self.paths_of(a), proc.stderr)
        said = [line for line in self.told_wrote(proc) if a.id in line]
        self.assertEqual(1, len(said), said)
        self.assertIn("app.py", said[0])

    def test_a_merged_file_the_session_then_changed_is_on_its_card(self):
        """A merged file the session edits after the merge is its own writing from then on."""
        a = self.holds("card A: the release notes", "release/v1", ITS_OWN)
        self.holds("card B: the feature", "fix/b", CARRIED_BY_ITS_CARD)

        self.in_the_session("git", "merge", "--no-ff", "-m", "Merge fix/b: card B", "fix/b")
        self.write(CARRIED_BEYOND_ITS_CARD[0], "# tools/b_tool.py, fixed by the session\n")
        proc = self.finished()

        self.assertEqual({ITS_OWN, CARRIED_BEYOND_ITS_CARD[0]}, self.paths_of(a), proc.stderr)


if __name__ == "__main__":
    import unittest

    unittest.main()
