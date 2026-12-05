"""An attempt git tracks in a linked tree is that tree's commit, ignored or not (card 0175).

Repair 0046 moved every attempt out of a linked tree whose rules ignore the folder, tracked
ones included: on a founder's clone twenty trees showed ` D .claude/claude-bestpractice/attempts/…`
for files a merged pull request had committed, and the sweep kept every one of those trees as
dirty. Repair 0081 puts them back from the tree's index and drops the copy 0046 left in the main
checkout where it is the same file.
"""

from __future__ import annotations

from helpers import RepoCase, git

from claude_bestpractice import migrate

_DIR = ".claude/claude-bestpractice/attempts"
_BODY = "---\ntitle: an older dead end\noutcome: failed\n---\n\nreconnect storms\n"


class TrackedAttemptCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        folder = self.repo / _DIR
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "0001-attempt.md").write_text(_BODY, encoding="utf-8")
        git(["add", "-f", f"{_DIR}/0001-attempt.md"], self.repo)
        git(["commit", "-q", "-m", "an attempt, committed"], self.repo)
        exclude = self.repo / ".git" / "info" / "exclude"
        exclude.write_text(exclude.read_text() + f"\n{_DIR}/\n", encoding="utf-8")
        self.tree = self.add_worktree("topic")

    def ctx(self):
        from claude_bestpractice.gitctx import resolve

        return resolve(self.repo)

    def status(self, root) -> str:
        return git(["status", "--porcelain", "--", _DIR], root)

    def as_0046_left_it(self) -> None:
        """What revision 1 of repair 0046 did: the tree's copy moved under the tree's name,
        since the main checkout holds a file of the same name."""
        (self.tree / _DIR / "0001-attempt.md").replace(self.repo / _DIR / "0001-attempt-topic.md")


class TestRepair0046LeavesATrackedAttempt(TrackedAttemptCase):
    def test_a_tracked_attempt_in_an_ignoring_tree_stays(self):
        self.assertEqual("", migrate._carry_attempts_out_of_trees(self.ctx()))
        self.assertEqual("", self.status(self.tree))
        self.assertEqual(["0001-attempt.md"],
                         sorted(p.name for p in (self.repo / _DIR).glob("*.md")))

    def test_an_untracked_one_beside_it_is_still_carried(self):
        (self.tree / _DIR / "0002-another.md").write_text(_BODY, encoding="utf-8")
        self.assertIn("1 attempt(s) moved", migrate._carry_attempts_out_of_trees(self.ctx()))
        self.assertTrue((self.tree / _DIR / "0001-attempt.md").exists())
        self.assertTrue((self.repo / _DIR / "0002-another.md").exists())


class TestRepair0081PutsBackWhat0046Took(TrackedAttemptCase):
    def test_the_tracked_attempt_is_restored_and_the_same_copy_goes(self):
        self.as_0046_left_it()
        self.assertIn("D", self.status(self.tree))
        said = migrate._put_back_attempts_0046_took(self.ctx())
        self.assertIn("1 committed attempt(s)", said)
        self.assertEqual("", self.status(self.tree))
        self.assertEqual(_BODY, (self.tree / _DIR / "0001-attempt.md").read_text(encoding="utf-8"))
        self.assertFalse((self.repo / _DIR / "0001-attempt-topic.md").exists())
        self.assertTrue((self.repo / _DIR / "0001-attempt.md").exists())
        self.assertEqual("", migrate._put_back_attempts_0046_took(self.ctx()))

    def test_a_copy_that_differs_from_the_commit_stays(self):
        self.as_0046_left_it()
        changed = self.repo / _DIR / "0001-attempt-topic.md"
        changed.write_text(_BODY + "a line written since\n", encoding="utf-8")
        migrate._put_back_attempts_0046_took(self.ctx())
        self.assertEqual("", self.status(self.tree))
        self.assertTrue(changed.exists())

    def test_a_deletion_the_tree_staged_is_left(self):
        git(["rm", "-q", "--", f"{_DIR}/0001-attempt.md"], self.tree)
        self.assertEqual("", migrate._put_back_attempts_0046_took(self.ctx()))
        self.assertFalse((self.tree / _DIR / "0001-attempt.md").exists())

    def test_a_deleted_attempt_in_the_main_checkout_is_not_its_business(self):
        (self.repo / _DIR / "0001-attempt.md").unlink()
        self.assertEqual("", migrate._put_back_attempts_0046_took(self.ctx()))
        self.assertFalse((self.repo / _DIR / "0001-attempt.md").exists())

    def test_it_is_registered_as_a_repair(self):
        self.assertIs(migrate._put_back_attempts_0046_took,
                      migrate._REPAIRS["0081-put-back-attempts-0046-took"][1])
