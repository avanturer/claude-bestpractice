"""A record of the plugin's that the main checkout holds and no commit has reaches one (card 0155).

The main checkout is the trunk: nothing a session commits there can reach `origin`, and a copy of a
record left there refuses the checkout's fast-forward once the trunk holds the same path, byte for
byte or not. `claude-bp carry`, run in a session's own worktree, moves each such record into that
tree and stages it; a session's start names the command while one is left (issue #493).
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase, git

from claude_bestpractice import migrate

TIER_A = ".claude/claude-bestpractice"
ATTEMPT = f"{TIER_A}/attempts/0003-resolve-a-freeze-by-the-whole-tree.md"
OPTION = f"{TIER_A}/options/0001-a-queue-for-the-importer.json"
IGNORED = f"{TIER_A}/adoption-ignored.json"
CONFIG = f"{TIER_A}/config.json"
GREEN = f"{TIER_A}/last-green.json"

DEAD_END = ("---\ntitle: Resolve a freeze by the whole tree\noutcome: failed\npaths: src/app.py\n"
            "branch: main\nsession: \nrecorded_at: 1796098660\n---\n\nit held every fixture\n")
OTHER_DEAD_END = DEAD_END.replace("it held every fixture", "it read the imports twice")
# The founder's committed config, with keys of features since cut (`config.RETIRED_KEYS`), as
# fuddy's was before repairs 0004 and 0006 took them out of the main checkout's copy.
COMMITTED = {"require_worktree": False, "protect_trunk": False, "clean_rerun": None,
             "commit_conventions": True, "loop_detect": True, "max_repeat_signature": 3,
             "stage_override": None}
WITHOUT_RETIRED = {"require_worktree": False, "protect_trunk": False, "loop_detect": True}


class MainCheckoutRecords(RepoCase):
    """A main checkout on the trunk with a committed config, and a session's worktree beside it."""

    def setUp(self) -> None:
        super().setUp()
        self.write(CONFIG, json.dumps(COMMITTED, indent=2) + "\n")
        self.write("src/app.py", "x = 1\n")
        self.commit("config and code")
        self.tree = self.add_worktree("topic")

    def in_tree(self, rel: str, text: str, message: str = "") -> None:
        """Write `rel` in the worktree, committed on its branch when `message` is given."""
        path = self.tree / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if message:
            git(["add", "--", rel], self.tree)
            git(["commit", "-qm", message], self.tree)

    def carry(self, where=None) -> subprocess.CompletedProcess:
        """`claude-bp carry`, run as a session runs it in `where` (its worktree by default)."""
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "carry"],
                              cwd=str(where or self.tree), capture_output=True, text=True, timeout=180)

    def in_main_status(self) -> list[str]:
        """`git status` of the plugin's folder in the main checkout, every untracked file listed."""
        out = git(["status", "--porcelain", "--untracked-files=all", "--", TIER_A], self.repo)
        return [line for line in out.splitlines() if line.strip()]

    def staged_in_tree(self) -> list[str]:
        return git(["diff", "--cached", "--name-only"], self.tree).splitlines()

    def merge_into_main(self) -> subprocess.CompletedProcess:
        """Commit what the worktree staged and fast-forward the main checkout to it, as the trunk
        reaches the main checkout once the branch merges."""
        git(["commit", "-q", "--allow-empty", "-m", "carried"], self.tree)
        return subprocess.run(["git", "merge", "--ff-only", "--quiet", "topic"], cwd=str(self.repo),
                              capture_output=True, text=True, timeout=60)


class TestTheCarryTakesTheRecords(MainCheckoutRecords):
    def test_dead_ends_and_comparisons_move_into_the_tree_staged(self):
        """Criterion 1."""
        self.write(ATTEMPT, DEAD_END)
        self.write(OPTION, '{"problem": "a queue for the importer"}\n')
        ran = self.carry()
        self.assertEqual([], self.in_main_status(), ran.stdout + ran.stderr)
        self.assertEqual(DEAD_END, (self.tree / ATTEMPT).read_text(encoding="utf-8"))
        self.assertIn(ATTEMPT, self.staged_in_tree())
        self.assertIn(OPTION, self.staged_in_tree())
        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)

    def test_leave_alone_decisions_join_the_trees_own(self):
        """Criterion 2."""
        theirs = {"docs/b.md": {"at": "2026-08-07T15:22:47Z", "why": "decided in the branch"}}
        self.in_tree(IGNORED, json.dumps(theirs, indent=2) + "\n", "a decision on the branch")
        self.write(IGNORED, json.dumps({
            "docs/a.md": {"at": "2026-08-06T22:03:25Z", "why": "curated by hand"},
            "docs/b.md": {"at": "2026-08-01T00:00:00Z", "why": "decided in the main checkout"},
        }) + "\n")
        ran = self.carry()
        self.assertFalse((self.repo / IGNORED).exists(), ran.stdout + ran.stderr)
        merged = json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))
        self.assertEqual(["docs/a.md", "docs/b.md"], sorted(merged))
        self.assertEqual(theirs["docs/b.md"], merged["docs/b.md"])
        self.assertIn(IGNORED, self.staged_in_tree())


class TestACarriedRecordReachesTheTrunk(MainCheckoutRecords):
    def test_once_the_branch_merges_the_main_checkout_holds_it_committed(self):
        """Criterion 3."""
        self.write(ATTEMPT, DEAD_END)
        self.carry()
        merged = self.merge_into_main()
        self.assertEqual(0, merged.returncode, merged.stderr)
        self.assertEqual(ATTEMPT, git(["ls-files", "--", ATTEMPT], self.repo))
        self.assertEqual([], self.in_main_status())

    def test_a_record_the_tree_already_holds_no_longer_stops_the_fast_forward(self):
        """Criterion 3: git refuses `merge --ff-only` over an untracked copy, identical or not."""
        self.in_tree(ATTEMPT, DEAD_END, "the dead end, committed on the branch")
        self.write(ATTEMPT, DEAD_END)
        self.carry()
        merged = self.merge_into_main()
        self.assertEqual(0, merged.returncode, merged.stderr)
        self.assertEqual([], self.in_main_status())

    def test_a_different_record_under_the_same_name_is_kept_beside_it(self):
        """Criterion 3."""
        self.in_tree(ATTEMPT, OTHER_DEAD_END, "another dead end under that name")
        self.write(ATTEMPT, DEAD_END)
        ran = self.carry()
        self.assertEqual([], self.in_main_status(), ran.stdout + ran.stderr)
        held = sorted(path.read_text(encoding="utf-8")
                      for path in (self.tree / TIER_A / "attempts").glob("*.md"))
        self.assertEqual(sorted([DEAD_END, OTHER_DEAD_END]), held)
        merged = self.merge_into_main()
        self.assertEqual(0, merged.returncode, merged.stderr)


class TestTheConfigTheGoneRepairsRewrote(MainCheckoutRecords):
    def test_a_config_changed_only_in_retired_keys_is_put_back(self):
        """Criterion 4."""
        self.write(CONFIG, json.dumps(WITHOUT_RETIRED, indent=2) + "\n")
        ran = self.carry()
        self.assertEqual([], self.in_main_status(), ran.stdout + ran.stderr)
        self.assertEqual(COMMITTED, json.loads((self.repo / CONFIG).read_text(encoding="utf-8")))
        self.assertNotIn(CONFIG, self.staged_in_tree())

    def test_a_switch_the_founder_changed_is_left_and_named(self):
        """Criterion 4."""
        live = {**WITHOUT_RETIRED, "leases_enabled": False}
        self.write(CONFIG, json.dumps(live, indent=2) + "\n")
        ran = self.carry()
        self.assertIn("config.json", ran.stdout + ran.stderr)
        self.assertEqual(live, json.loads((self.repo / CONFIG).read_text(encoding="utf-8")))
        self.assertNotIn(CONFIG, self.staged_in_tree())


class TestTheCarryIsRunInAWorktree(MainCheckoutRecords):
    def test_in_the_main_checkout_it_moves_nothing_and_says_where_to_run_it(self):
        """Criterion 5."""
        self.write(ATTEMPT, DEAD_END)
        ran = self.carry(self.repo)
        said = ran.stdout + ran.stderr
        self.assertIn("worktree", said.lower())
        self.assertNotEqual(0, ran.returncode, said)
        self.assertEqual(DEAD_END, (self.repo / ATTEMPT).read_text(encoding="utf-8"))


class TestTheStartNamesTheCarry(MainCheckoutRecords):
    def start(self, session_id: str) -> str:
        proc = self.run_hook("session-start", {"session_id": session_id,
                                               "hook_event_name": "SessionStart",
                                               "source": "startup"}, cwd=self.tree)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_a_start_in_a_worktree_names_it_until_nothing_is_left(self):
        """Criterion 6."""
        self.write(ATTEMPT, DEAD_END)
        self.assertIn("claude-bp carry", self.start("s1"))
        self.carry()
        self.assertNotIn("claude-bp carry", self.start("s2"))


class TestTheOldGreenRecordGoes(MainCheckoutRecords):
    def test_an_untracked_green_record_from_before_1_5_goes_and_a_committed_one_stays(self):
        """Criterion 7."""
        record = json.dumps({"at": 1786006453.9, "branch": "main", "command": ["make", "test"]})
        self.in_tree(GREEN, record + "\n", "a green record a founder committed once")
        self.write(GREEN, record + "\n")
        migrate.repair(self.ctx())
        self.assertFalse((self.repo / GREEN).exists())
        self.assertTrue((self.tree / GREEN).exists())
        self.assertEqual([], self.in_main_status())


if __name__ == "__main__":
    unittest.main()
