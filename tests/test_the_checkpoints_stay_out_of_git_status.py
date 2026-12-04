"""Card 0131, the lead's question: the compaction checkpoints are this clone's alone, so the plugin
keeps them out of `git status` itself.

`store.checkpoint_dir` writes every session's checkpoint into the main checkout, where only that
session reads it back and nothing commits it. No rule of the plugin's covered the folder: in this
repository's own main checkout `git check-ignore` named none for `checkpoints/` (04.12.2026), and in
fuddy they showed as untracked work the moment the founder's own rule over the whole folder went,
one `git add -A` from the founder's history. Attempts and `config.json` are committed state
(decision 0018) and stay visible.
"""

from __future__ import annotations

from helpers import RepoCase, git

from claude_bestpractice import gitpolicy, migrate, store, worktree

REPAIR = "0077-hide-the-checkpoints"

# What `worktree.hide` wrote up to 2.29.5, in its order: a clone upgraded from it has these and no more.
OLD_RULES = (
    "# claude-bestpractice: worktrees this plugin provisions\n/.claude/worktrees/\n"
    "# claude-bestpractice: the task ledger\n/.claude/claude-bestpractice/plan/\n"
    "# claude-bestpractice: the test reports\n/.claude/claude-bestpractice/test-reports/\n"
    "# claude-bestpractice: the whole outputs\n/.claude/claude-bestpractice/out/\n"
)


class TheCheckpointsCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.exclude = self.ctx().common_dir / "info" / "exclude"
        self.checkpoint = store.checkpoint_dir(self.ctx()) / "20261204-154700-b7fb7c74.md"
        self.checkpoint.parent.mkdir(parents=True, exist_ok=True)
        self.checkpoint.write_text("what the session was doing\n", encoding="utf-8")

    def untracked(self) -> str:
        return git(["status", "--porcelain", "--untracked-files=all"], self.repo)


class TestACheckpointIsNotWorkInGitStatus(TheCheckpointsCase):
    def test_a_new_clone_never_shows_one(self):
        worktree.hide(self.ctx())
        self.assertNotIn("checkpoints", self.untracked())

    def test_the_committed_records_stay_visible(self):
        """Hiding the checkpoints hides nothing decision 0018 keeps committed."""
        worktree.hide(self.ctx())
        for kept in ("attempts/0001-a.md", "config.json"):
            with self.subTest(kept=kept):
                self.assertFalse(gitpolicy.git_ignores(self.repo, f"{store.TIER_A_DIRNAME}/{kept}"))
        self.assertEqual("", store.hidden_from_git(self.ctx()))


class TestAnUpgradedCloneIsRepaired(TheCheckpointsCase):
    def setUp(self) -> None:
        super().setUp()
        self.exclude.parent.mkdir(parents=True, exist_ok=True)
        self.exclude.write_text("# the founder's own\n*.log\n" + OLD_RULES, encoding="utf-8")

    def test_before_the_repair_git_shows_the_checkpoint(self):
        self.assertIn("checkpoints", self.untracked(), "precondition: an upgraded clone shows it")

    def test_the_repair_hides_it_and_leaves_every_other_line(self):
        before = self.exclude.read_text(encoding="utf-8")
        said = migrate._REPAIRS[REPAIR][1](self.ctx())
        self.assertIn("checkpoints", said)
        self.assertNotIn("checkpoints", self.untracked())
        after = self.exclude.read_text(encoding="utf-8")
        self.assertTrue(after.startswith(before), "a line the clone had was changed")
        self.assertEqual(1, after.count("/.claude/claude-bestpractice/checkpoints/"))

    def test_it_says_nothing_the_second_time(self):
        migrate._REPAIRS[REPAIR][1](self.ctx())
        self.assertEqual("", migrate._REPAIRS[REPAIR][1](self.ctx()))
