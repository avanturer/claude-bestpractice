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
