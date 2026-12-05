"""WorktreeCreate asked from a folder that holds repositories but is none (card 0210).

A chat started in a multi-repo workspace spawned an isolated agent and was told only "not
inside a git repository". It found its way out by itself, a `cd` into the repository and the
same spawn again; the refusal now says that much, naming the repositories it could `cd` into.
Still a refusal: which repository the work is for is not this hook's to guess (decision 0104).
"""

from __future__ import annotations

import subprocess

from helpers import RepoCase


def _a_repository(path):
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)


class TestATreeAskedOutsideARepository(RepoCase):
    def ask(self, where):
        return self.run_hook(
            "worktree-create", {"session_id": "s1", "hook_event_name": "WorktreeCreate",
                                "name": "agent-x", "cwd": str(where)},
            env={"HOME": str(self.tmp), "PATH": "/usr/bin:/bin:/usr/local/bin"}, cwd=where)

    def test_it_names_the_repositories_up_to_two_levels_down_and_says_cd(self):
        workspace = self.tmp / "workspace"
        _a_repository(workspace / "dovodchik")
        _a_repository(workspace / "prep" / "live-run")
        _a_repository(workspace / "dovodchik" / "vendored")  # inside a repository: not walked
        _a_repository(workspace / "a" / "b" / "too-deep")
        _a_repository(workspace / ".cache" / "hidden")
        _a_repository(workspace / "node_modules" / "pkg")

        proc = self.ask(workspace)

        self.assertEqual((2, ""), (proc.returncode, proc.stdout), proc.stderr)
        self.assertIn("no worktree was made", proc.stderr)
        self.assertIn("dovodchik, prep/live-run", proc.stderr)
        self.assertIn("cd into", proc.stderr)
        for unlisted in ("vendored", "too-deep", "hidden", "pkg"):
            self.assertNotIn(unlisted, proc.stderr)
        self.assertFalse(any((workspace / "dovodchik" / ".claude").glob("worktrees/*")),
                         "a tree was made in a repository nobody named")

    def test_with_no_repository_below_it_says_to_cd_into_the_repository(self):
        nowhere = self.tmp / "empty"
        nowhere.mkdir()

        proc = self.ask(nowhere)

        self.assertEqual((2, ""), (proc.returncode, proc.stdout), proc.stderr)
        self.assertIn("no worktree was made", proc.stderr)
        self.assertIn("cd into the repository", proc.stderr)
