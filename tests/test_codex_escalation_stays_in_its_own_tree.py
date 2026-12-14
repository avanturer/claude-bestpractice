"""Card 0321's escalation vouch approves git only in the tree the session stands in.

`git switch -c` and `git fetch` are approved because they run in the session's own linked worktree
or clone. A line that walks elsewhere first leaves that tree: `pushd` to the main checkout or
another repository, a `popd` to wherever the stack held, or a `cd` into a repository nested inside
the agent's tree, whose own config names its remotes. Each goes to Codex's reviewer.
"""

from __future__ import annotations

import subprocess

from helpers import git
from test_codex_approves_an_agents_plain_git import AnAgentsTreeCase


class TestTheEscalationStaysInTheSessionsOwnTree(AnAgentsTreeCase):
    def setUp(self) -> None:
        super().setUp()
        self.other = self.tmp / "other"
        subprocess.run(["git", "init", "-q", str(self.other)], check=True, capture_output=True)
        self.nested = self.tree / "vendor" / "lib"
        subprocess.run(["git", "init", "-q", str(self.nested)], check=True, capture_output=True)
        git(["remote", "add", "origin", str(self.tmp / "origin.git")], self.nested)

    def test_a_subdirectory_of_the_tree_is_still_the_tree(self):
        self.assert_approved("cd src && git fetch origin", self.tree)
        self.assert_approved("cd src && git switch -c fix/first-street", self.tree)

    def test_a_repository_nested_in_the_tree_stays_with_the_reviewer(self):
        self.assert_approved("git fetch origin", self.tree)
        self.assert_not_approved(
            "cd vendor/lib && git switch -c fix/first-street", "cd vendor/lib && git fetch",
            "cd vendor/lib && git fetch origin", where=self.tree)

    def test_a_pushd_elsewhere_or_a_popd_stays_with_the_reviewer(self):
        self.assert_approved("git switch -c fix/first-street", self.tree)
        self.assert_not_approved(
            f"pushd {self.repo} && git switch -c fix/first-street",
            f"pushd {self.other} && git fetch", f"pushd {self.other}; git fetch origin",
            "popd && git fetch", "popd && git switch -c fix/first-street",
            "pushd +1 && git fetch origin", where=self.tree)
