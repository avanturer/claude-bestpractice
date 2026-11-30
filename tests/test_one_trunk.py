"""Card 0040: the trunk is the branch git names, asked in one place.

Seven functions answered "which branch is the trunk" from four name lists, and disagreed: in a
repository whose trunk is `develop`, `trunk_ref` said there was none while `default_branch`
said `develop`, and `branch_point` handed a re-adopted record HEAD as its baseline. And
`git merge alice/main` passed as the trunk because its last word was `main`.

The trunk is asked of git: `refs/remotes/origin/HEAD`, then `init.defaultBranch` where it is
configured (never git's built-in name for a new repository), then the current branch's local upstream, and only then the one of
`main`/`master` that exists. A named ref is the trunk when git resolves it to the trunk.
"""

from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

from helpers import RepoCase, add_origin, git

from claude_bestpractice import delivery, freeze, gitctx, gitpolicy, options, sessions, worktree


class _Trunks(RepoCase):
    relax_git_policy = True

    def on_a_branch(self, name: str = "feat/x") -> str:
        """Leave the trunk for a branch with a commit of its own; the trunk's tip."""
        tip = git(["rev-parse", "HEAD"], self.repo)
        git(["switch", "-qc", name], self.repo)
        self.write("feature.py", "x = 1\n")
        self.commit("feat: a commit only this branch has")
        return tip

    def readers(self) -> dict[str, str]:
        """What every reader of the trunk says, side by side."""
        ctx = self.ctx()
        found = gitctx.trunk(ctx)
        return {"name": found.name, "ref": found.ref, "freeze": freeze._trunk(ctx),
                "worktree": worktree._trunk_of(self.repo).ref,
                "on_trunk": str(gitpolicy.on_trunk(ctx))}


class TestTheTrunkIsTheOneGitNames(_Trunks):
    def test_a_clone_whose_remote_head_is_develop(self):
        git(["branch", "-m", "main", "develop"], self.repo)
        origin = add_origin_named(self.repo, self.tmp, "develop")
        self.assertTrue(origin.exists())
        tip = self.on_a_branch()
        said = self.readers()
        self.assertEqual({"name": "develop", "ref": "origin/develop", "freeze": "origin/develop",
                          "worktree": "origin/develop", "on_trunk": "False"}, said)
        self.assertEqual(tip, sessions.branch_point(self.ctx()))
        self.assertEqual(tip, gitctx.fork_point(self.ctx()))

    def test_develop_with_no_remote_head_is_what_init_default_branch_names(self):
        """The repository the audit measured: no `origin/HEAD`, the trunk `develop`. Every
        reader agrees, and a record adopted on a branch is measured from where it left."""
        git(["branch", "-m", "main", "develop"], self.repo)
        git(["config", "init.defaultBranch", "develop"], self.repo)
        tip = self.on_a_branch()
        self.assertEqual({"name": "develop", "ref": "develop", "freeze": "develop",
                          "worktree": "develop", "on_trunk": "False"}, self.readers())
        ctx = self.ctx()
        self.assertEqual(tip, sessions.branch_point(ctx))
        self.assertNotEqual(ctx.head, sessions.adopt(ctx, "s-adopted").baseline_commit)

    def test_develop_with_a_remote_but_no_remote_head_has_no_trunk_by_name(self):
        """A remote set up by a push has no `origin/HEAD` until its first fetch, and nothing
        local says `develop` is its default: no reader guesses, and all of them agree."""
        git(["branch", "-m", "main", "develop"], self.repo)
        add_origin_named(self.repo, self.tmp, "develop")
        git(["update-ref", "-d", "refs/remotes/origin/HEAD"], self.repo)
        self.assertEqual({"name": "", "ref": "", "freeze": "", "worktree": "",
                          "on_trunk": "False"}, self.readers())

    def test_a_clone_whose_remote_head_is_main(self):
        add_origin(self.repo, self.tmp)
        tip = self.on_a_branch()
        self.assertEqual({"name": "main", "ref": "origin/main", "freeze": "origin/main",
                          "worktree": "origin/main", "on_trunk": "False"}, self.readers())
        self.assertEqual(tip, sessions.branch_point(self.ctx()))

    def test_the_remote_head_wins_over_a_local_main(self):
        git(["branch", "-m", "main", "trunk-of-ours"], self.repo)
        add_origin_named(self.repo, self.tmp, "trunk-of-ours")
        git(["branch", "main"], self.repo)
        self.assertEqual("trunk-of-ours", gitctx.trunk(self.ctx()).name)

    def test_a_repository_with_no_remote_is_on_its_trunk(self):
        self.assertEqual({"name": "main", "ref": "main", "freeze": "",
                          "worktree": "main", "on_trunk": "True"}, self.readers())

    def test_no_remote_and_a_branch_that_tracks_a_local_one(self):
        """`git switch -c feat --track develop`: git records where the branch comes from."""
        git(["branch", "-m", "main", "develop"], self.repo)
        git(["switch", "-q", "-c", "feat/x", "--track", "develop"], self.repo)
        self.assertEqual("develop", gitctx.trunk(self.ctx()).name)

    def test_two_candidate_names_and_no_answer_from_git_is_no_trunk(self):
        git(["branch", "-m", "main", "work"], self.repo)
        git(["config", "init.defaultBranch", "nothing-by-this-name"], self.repo)
        git(["branch", "main"], self.repo)
        git(["branch", "master"], self.repo)
        self.assertEqual("", gitctx.trunk(self.ctx()).name)

    def test_gits_built_in_name_for_a_new_repository_is_not_this_ones_trunk(self):
        """`git var GIT_DEFAULT_BRANCH` answers git's own default where nothing is configured,
        `master` today and `main` from git 3.0: a fact about the binary. Read as the trunk it
        picked one of two held names, the case the last resort refuses to guess."""
        import os
        from unittest import mock

        nothing_configured = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
        with mock.patch.dict(os.environ, nothing_configured):
            self.assertIn(git(["var", "GIT_DEFAULT_BRANCH"], self.repo), ("main", "master"),
                          "precondition: git answers its built-in name with nothing configured")
            git(["branch", "-m", "main", "work"], self.repo)
            git(["branch", "main"], self.repo)
            git(["branch", "master"], self.repo)
            self.assertEqual("", gitctx.trunk(self.ctx()).name)

    def test_one_function_answers(self):
        """The others are gone, not kept beside it."""
        self.assertFalse(hasattr(gitctx, "trunk_ref"))
        self.assertFalse(hasattr(gitctx, "TRUNK_REFS"))
        self.assertFalse(hasattr(gitpolicy, "default_branch"))
        self.assertFalse(hasattr(gitpolicy, "TRUNK_NAMES"))
        self.assertFalse(hasattr(options, "_branch_point"))
        self.assertFalse(hasattr(delivery, "_trunk_ref"))


class TestTakingTheTrunkInIsComparedExactly(_Trunks):
    """`git merge alice/main` is somebody's work arriving, not the trunk."""

    def setUp(self) -> None:
        super().setUp()
        add_origin(self.repo, self.tmp)
        for remote in ("alice", "upstream"):
            other = self.tmp / f"{remote}.git"
            git(["init", "-q", "--bare", "-b", "main", str(other)], self.tmp)
            git(["remote", "add", remote, str(other)], self.repo)
            git(["push", "-q", remote, "main"], self.repo)
            git(["fetch", "-q", remote], self.repo)
        self.on_a_branch()

    def said(self, command: str) -> str:
        return gitpolicy.changes_the_repository(self.ctx(), command)

    def test_another_remotes_main_is_not_the_trunk(self):
        for command, verb in (("git merge alice/main", "merge"),
                              ("git rebase upstream/main", "rebase"),
                              ("git merge --no-ff develop", "merge"),
                              ("git rebase origin/master", "rebase"),
                              ("git merge feat/main", "merge")):
            with self.subTest(command=command):
                self.assertEqual(verb, self.said(command))

    def test_the_trunk_under_any_name_git_resolves_to_it(self):
        for command in ("git merge origin/main", "git merge main", "git rebase main",
                        "git merge origin", "git rebase refs/remotes/origin/main",
                        "git merge --no-ff origin/HEAD", "git rebase -q heads/main"):
            with self.subTest(command=command):
                self.assertEqual("", self.said(command))

    def test_a_pull_naming_a_branch_is_a_merge_of_it(self):
        for command, verb in (("git pull origin feat/x", "pull"),
                              ("git pull --rebase origin feat/x", "pull"),
                              ("git pull alice main", "pull"),
                              ("git pull -s ours origin feat/y", "pull"),
                              ("git pull origin main", ""),
                              ("git pull --depth 3 origin main", ""),
                              ("git pull origin refs/heads/main:main", ""),
                              ("git pull", ""), ("git pull origin", ""),
                              ("git pull --rebase", "")):
            with self.subTest(command=command):
                self.assertEqual(verb, self.said(command))


class TestThePullGrammarIsGits(unittest.TestCase):
    def test_the_options_that_take_a_value_are_the_ones_git_pull_lists(self):
        """Read off `git pull -h`: an option shown with a separate `<value>` takes the next
        word, so the repository and the branch are found where git finds them."""
        shown = subprocess.run(["git", "pull", "-h"], capture_output=True, text=True).stdout
        takes = set()
        for line in shown.splitlines():
            found = re.match(r"\s+(?:(-\w), )?(?:(--)(?:\[no-\])?([\w-]+))?(?: |$)(<[^>]+>)?",
                             line)
            if not found or not found.group(4):
                continue
            short, dashes, long_name = found.group(1), found.group(2), found.group(3)
            if short:
                takes.add(short)
            if dashes and long_name:
                takes.add(f"--{long_name}")
        self.assertTrue(takes, "git pull -h listed no option with a value")
        # Every option this git lists is known; an older git lists fewer, a newer one more, so the
        # plugin's list is the union of the gits it was held to (git 2.53 locally, CI's newer).
        self.assertLessEqual(takes, set(gitpolicy.PULL_TAKES_A_VALUE),
                             "git pull takes a value for options the plugin reads as flags")


def add_origin_named(repo: Path, parent: Path, branch: str) -> Path:
    """A bare origin whose default branch is `branch`, as a clone of it would have it."""
    origin = parent / "origin.git"
    git(["init", "-q", "--bare", "-b", branch, str(origin)], parent)
    git(["remote", "add", "origin", str(origin)], repo)
    git(["push", "-q", "-u", "origin", branch], repo)
    git(["fetch", "-q", "origin"], repo)
    return origin


if __name__ == "__main__":
    unittest.main()
