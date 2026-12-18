"""`vbw diff-id` prints the id a reviewer's verdict names (card 0137).

A reviewer named a commit sha instead of the diff id, and the merge gate refused its verdict. No
command printed the id: the session rebuilt it from `git diff -U0 ... | git patch-id --stable` by
reading mergecheck.py. The command reads it where the gate does, so the two cannot drift.
"""

from __future__ import annotations

import subprocess
import sys

from helpers import BIN, git, make_repo
from test_a_review_counts_by_the_diff_it_names import BIG, ReviewCase

from vibecode_bestway import mergecheck


class TestTheDiffIdIsPrinted(ReviewCase):
    def said(self) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "vbw"), "diff-id"], cwd=self.repo,
                              capture_output=True, text=True, timeout=60)

    def test_it_prints_the_id_the_reviewers_brief_hands_it(self):
        self.ready({"src/big.py": BIG})
        brief = self.brief("a1")
        said = self.said()
        self.assertEqual(0, said.returncode, said.stderr)
        self.assertIn(f"The current diff of this tree: `{said.stdout.strip()}`", brief)

    def test_a_verdict_naming_what_it_printed_is_recorded(self):
        self.ready({"src/big.py": BIG})
        self.brief("a1")
        named = self.said().stdout.strip()
        self.assertTrue(mergecheck.heard_a_review(self.ctx(), "a1", f"VERDICT: 0 blocking on {named}"))

    def test_a_new_commit_prints_its_new_id(self):
        self.ready({"src/big.py": BIG})
        before = self.said().stdout.strip()
        self.change("src/big.py", BIG + "late = 1\n")
        after = self.said().stdout.strip()
        self.assertNotEqual(before, after)
        self.assertEqual(self.diff_id(), after)

    def test_missing_base_is_not_an_empty_diff(self):
        self.repo = make_repo(self.tmp, name="local-only")
        git(["branch", "-m", "local-base"], self.repo)
        git(["config", "init.defaultBranch", "main"], self.repo)
        git(["switch", "-qc", "feature"], self.repo)
        self.write("feature.py", "changed = True\n")
        self.commit("local work")
        said = self.said()
        self.assertEqual(1, said.returncode)
        self.assertEqual("", said.stdout)
        self.assertIn("base", said.stderr)
        self.assertNotIn("changes nothing", said.stderr)
        git(["branch", "--set-upstream-to=local-base"], self.repo)
        verified = self.said()
        self.assertEqual(0, verified.returncode, verified.stderr)
        self.assertRegex(verified.stdout.strip(), r"^[0-9a-f]{8}$")

    def test_unrelated_histories_are_not_an_empty_diff(self):
        self.repo = make_repo(self.tmp, name="unrelated")
        git(["switch", "--orphan", "feature"], self.repo)
        git(["commit", "--allow-empty", "-m", "unrelated history"], self.repo)
        said = self.said()
        self.assertEqual((1, ""), (said.returncode, said.stdout))
        self.assertIn("shared history", said.stderr)

    def test_unreadable_patch_id_is_not_an_empty_diff(self):
        self.ready({"src/big.py": BIG})
        git(["config", "patchid.stable", "invalid"], self.repo)
        said = self.said()
        self.assertEqual((1, ""), (said.returncode, said.stdout))
        self.assertIn("could not compute", said.stderr)

    def test_a_tree_with_no_diff_prints_no_id(self):
        self.start()
        said = self.said()
        self.assertEqual(1, said.returncode)
        self.assertEqual("", said.stdout)
        self.assertIn("no diff", said.stderr)
