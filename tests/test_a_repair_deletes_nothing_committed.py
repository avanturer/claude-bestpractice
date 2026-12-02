"""No repair deletes a file the founder committed (#468 review).

Repair 0073 and one in card 0101 that never shipped removed committed files: every tree was left
with a ` D` no card claims, and the Stop gate refused the turn. Repair 0072 rewrote the committed
`config.json` to drop a retired key and left it ` M`: a retired key is `config.RETIRED_KEYS`. A repository where the files of `WRITTEN`, what the repairs
that delete in a tree take away, are committed, in the main checkout and a linked tree, runs
every repair of `migrate._REPAIRS` and is left clean. A repair that deletes in a tree goes
through `migrate.drop_untracked`; a file it deletes is added to `WRITTEN` with it. A repair
that rewrites a committed file (0027's scrub) is not this test's.

The ledger is not in the fixture: taking it out of git's index (repair 0015, decision 0018) is
the one staged change a repair makes on purpose, and says so to commit.
"""

from __future__ import annotations

import json

from helpers import RepoCase, git

from claude_bestpractice import migrate, store
from claude_bestpractice.gitctx import resolve

A = store.TIER_A_DIRNAME
# What earlier versions wrote into a tree, by the repair that takes it away.
WRITTEN = {
    f"{A}/reviews/20261130-1200.md": "# review\n",                   # 0073
    # A repair in card 0101, never shipped, moved a committed record out of the rules; none does.
    ".claude/rules/decisions/0001-a-decision.md": "# A decision\n",
    f"{A}/stage/reached-3.json": "{}\n",                             # 0064
    f"{A}/review-dismissed.json": "{}\n",                            # 0065
    f"{A}/checkpoints/20261130-1200.md": "# checkpoint\n",           # 0025
    f"{A}/attempts/0001-tried.md": "# tried\n",                      # 0046
    # 0026: a red record of a run that never reached the code (0041 and 0044 drop it the same way).
    # 0064, 0065, 0066, 0072: a key of a cut feature in the founder's committed config.
    f"{A}/config.json": json.dumps({"artifact_globs": ["junit.xml"], "stage_override": "traction",
                                    "route_search": False, "scope_drift_block": False,
                                    "max_tool_calls": 2000}),
    f"{A}/failing-suite.json": json.dumps({"command": ["python3", "-m", "pytest"],
                                           "tail": "No module named pytest", "executed": 0}),
}


class TestEveryRepairLeavesACommittedTreeClean(RepoCase):
    def test_no_tree_is_left_dirty(self):
        for rel, text in WRITTEN.items():
            self.write(rel, text)
        self.commit("everything the plugin ever wrote, committed")
        linked = self.add_worktree("feature")
        for tree in (self.repo, linked):
            migrate.repair(resolve(tree))
        ran = set(migrate._REPAIRS) - set(migrate.pending(self.ctx()))
        self.assertLessEqual({"0026-forget-a-red-suite-that-never-ran",
                              "0064-take-out-what-the-cut-features-left",
                              "0065-clear-what-the-stop-refusals-left",
                              "0073-let-go-of-the-commit-review"}, ran)
        for tree in (self.repo, linked):
            self.assertEqual("", git(["status", "--porcelain"], tree).strip(), tree)
            for rel in WRITTEN:
                self.assertTrue((tree / rel).is_file(), rel)


class TestDropUntracked(RepoCase):
    def test_what_git_tracks_stays_and_the_rest_goes_with_its_folders(self):
        kept = self.write(f"{A}/reviews/kept.md", "x\n")
        self.commit("one report committed")
        loose = self.write(f"{A}/reviews/deep/loose.md", "y\n")
        self.assertEqual(1, migrate.drop_untracked(self.repo, [self.repo / A / "reviews"]))
        self.assertTrue(kept.is_file())
        self.assertFalse(loose.parent.exists())
        self.assertEqual("", git(["status", "--porcelain"], self.repo).strip())

    def test_a_folder_nothing_tracks_goes_whole(self):
        self.write(f"{A}/stage/reached-1.json", "{}\n")
        self.assertEqual(1, migrate.drop_untracked(self.repo, [self.repo / A / "stage"]))
        self.assertFalse((self.repo / A / "stage").exists())

    def test_a_red_record_nothing_tracks_still_goes(self):
        record = self.write(f"{A}/failing-suite.json", WRITTEN[f"{A}/failing-suite.json"])
        self.assertIn("never reached the code", migrate._forget_a_red_suite_that_never_ran(self.ctx()))
        self.assertFalse(record.exists())

    def test_nothing_goes_where_git_cannot_list(self):
        loose = self.tmp / "not-a-repo" / "a.md"
        loose.parent.mkdir()
        loose.write_text("z\n")
        self.assertEqual(0, migrate.drop_untracked(loose.parent, [loose]))
        self.assertTrue(loose.is_file())
