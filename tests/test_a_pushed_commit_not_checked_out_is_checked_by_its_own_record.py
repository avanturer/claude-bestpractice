"""Card 0245: the pre-push hook ran its check on the tree checked out where `git push` ran, and
read the pushed refs only to spot deletes. Pushing a commit that is not HEAD (`git push origin
orch-320-int:orch-320` from a tree at another commit, 11.12 21:38 мск) refused a correct commit
over the other tree's failure, and a green HEAD would have let an unchecked commit through.

A pushed commit that is not HEAD goes only when a green run of the push's check is on record for
its tree; otherwise the push is refused, naming how to check it. The hook never checks it out.
"""

from __future__ import annotations

import subprocess

from helpers import git
from test_a_run_before_the_push_spares_its_rerun import PushCheckCase


class TestAPushedCommitThatIsNotHead(PushCheckCase):
    def setUp(self) -> None:
        super().setUp()
        self.makefile("check:\n" + self.counts("check"))
        git(["checkout", "-q", "-b", "other"], self.repo)
        self.write("other.txt", "only on other\n")
        self.commit("a commit only other holds")

    def push_other_from_main(self) -> subprocess.CompletedProcess:
        git(["checkout", "-q", "main"], self.repo)
        return subprocess.run(["git", "push", "origin", "other:other"], capture_output=True,
                              text=True, cwd=str(self.repo), timeout=180)

    def test_with_no_green_of_its_tree_it_is_refused_and_told_how_to_check_it(self):
        """A green HEAD says nothing about the commit pushed: refused, nothing run on this tree."""
        git(["checkout", "-q", "main"], self.repo)
        self.assertEqual(0, self.cli("run").returncode, "precondition: HEAD is green")
        pushed = self.push_other_from_main()
        self.assertNotEqual(0, pushed.returncode, "an unchecked commit went out on HEAD's green")
        self.assertIn("claude-bp-ci run", pushed.stderr, "the refusal names no command that checks it")
        self.assertEqual(["check"], self.counted(), "the check ran on a tree the push does not carry")

    def test_with_a_green_of_its_tree_it_goes_without_running_the_check_here(self):
        """The 21:38 refusal: the commit passed where it was checked out, and goes from here."""
        self.assertEqual(0, self.cli("run").returncode, "precondition: other's tree is green")
        self.write("main-only.txt", "this tree is not the one pushed\n")
        git(["add", "main-only.txt"], self.repo)
        pushed = self.push_other_from_main()
        self.assertEqual(0, pushed.returncode, pushed.stdout + pushed.stderr)
        self.assertEqual(["check"], self.counted(), "the check ran on a tree the push does not carry")


class TestAPushedRefAtHeadsTree(PushCheckCase):
    """A ref counts as at HEAD by its tree, not its object: what the check runs on is the tree."""

    def setUp(self) -> None:
        super().setUp()
        self.makefile("check:\n" + self.counts("check"))

    def test_an_annotated_tag_at_head_is_pushed_on_this_trees_check(self):
        git(["tag", "-a", "v1", "-m", "v1"], self.repo)
        pushed = subprocess.run(["git", "push", "origin", "v1"], capture_output=True, text=True,
                                cwd=str(self.repo), timeout=180)
        self.assertEqual(0, pushed.returncode, pushed.stdout + pushed.stderr)
        self.assertEqual(["check"], self.counted())

    def test_a_commit_with_heads_tree_is_pushed_on_this_trees_check(self):
        git(["branch", "other"], self.repo)
        git(["checkout", "-q", "other"], self.repo)
        git(["commit", "-q", "--allow-empty", "-m", "same tree"], self.repo)
        git(["checkout", "-q", "main"], self.repo)
        pushed = subprocess.run(["git", "push", "origin", "other:other"], capture_output=True,
                                text=True, cwd=str(self.repo), timeout=180)
        self.assertEqual(0, pushed.returncode, pushed.stdout + pushed.stderr)
        self.assertEqual(["check"], self.counted())


class TestASupersededGreenStillCounts(PushCheckCase):
    def test_a_commit_green_before_the_branch_moved_on_goes(self):
        """The branch's latest green is of a later commit; the pushed one's own green is on record."""
        self.makefile("check:\n" + self.counts("check"))
        for name in ("a", "b"):
            self.write(f"{name}.txt", name)
            self.commit(name)
            self.assertEqual(0, self.cli("run").returncode)
        pushed = subprocess.run(["git", "push", "origin", "HEAD~1:refs/heads/main"],
                                capture_output=True, text=True, cwd=str(self.repo), timeout=180)
        self.assertEqual(0, pushed.returncode, pushed.stdout + pushed.stderr)
        self.assertEqual(["check", "check"], self.counted(), "the check ran again")
