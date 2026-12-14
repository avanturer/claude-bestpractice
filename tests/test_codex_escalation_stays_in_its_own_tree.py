"""Card 0321's escalation vouch approves git only in the directory the request runs in.

`git switch -c` and `git fetch` are approved because they run in the session's own linked worktree
or clone. Where a line changes directory first, only the shell knows where the git runs: a `cd` that
fails (`cd A B`) leaves it where it was, a symlink's `..` is undone logically, a `popd` lands on a
stack the line does not show, PowerShell's `-StackName` names no directory at all, and a repository
nested in the agent's tree names its own remotes. So any `cd`, `pushd` or `popd` before the git
sends the line to Codex's reviewer, and a directory that is not there ends the vouch without
failing the gate.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

from helpers import BIN, git
from test_codex_approves_an_agents_plain_git import AnAgentsTreeCase
from test_codex_permission_request import _CAPTURED


class TestTheEscalationRunsWhereTheRequestRuns(AnAgentsTreeCase):
    def setUp(self) -> None:
        super().setUp()
        self.other = self.tmp / "other"
        subprocess.run(["git", "init", "-q", str(self.other)], check=True, capture_output=True)
        self.nested = self.tree / "vendor" / "lib"
        subprocess.run(["git", "init", "-q", str(self.nested)], check=True, capture_output=True)
        git(["remote", "add", "origin", str(self.tmp / "origin.git")], self.nested)
        (self.tree / "a" / "b" / "c" / "d").mkdir(parents=True)
        os.symlink(self.tree / "a" / "b" / "c" / "d", self.tree / "l")

    def test_a_line_that_changes_directory_first_stays_with_the_reviewer(self):
        self.assert_approved("git fetch origin", self.tree)
        self.assert_not_approved(
            "cd src && git fetch origin", "cd src && git switch -c fix/first-street",
            "cd vendor/lib && git switch -c fix/first-street", "cd vendor/lib && git fetch",
            "cd vendor/lib && git fetch origin", where=self.tree)

    def test_a_cd_that_fails_or_reads_a_symlink_logically_stays_with_the_reviewer(self):
        self.assert_approved("git switch -c fix/first-street", self.tree)
        self.assert_not_approved(
            "cd vendor/lib; cd ../.. extra; git fetch",
            f"cd {self.repo}; cd {self.tree} extra; git switch -c fix/first-street",
            "cd l/../../../.. && git switch -c fix/first-street", where=self.tree)
        self.assert_not_approved(
            f"Set-Location {self.repo}; Push-Location -StackName {self.tree}; git switch -c fix/first-street",
            where=self.tree, windows=True)

    def test_a_pushd_elsewhere_or_a_popd_stays_with_the_reviewer(self):
        self.assert_approved("git switch -c fix/first-street", self.tree)
        self.assert_not_approved(
            f"pushd {self.repo} && git switch -c fix/first-street",
            f"pushd {self.other} && git fetch", f"pushd {self.other}; git fetch origin",
            "popd && git fetch", "popd && git switch -c fix/first-street",
            "pushd +1 && git fetch origin", where=self.tree)

    def test_a_directory_that_is_not_there_is_not_approved_and_the_gate_still_answers(self):
        for command in ("cd nothere; git fetch", "cd nothere && git switch -c fix/first-street"):
            payload = dict(_CAPTURED, cwd=str(self.tree), transcript_path=str(self.tmp / "rollout.jsonl"),
                           tool_input={"command": command, "description": "why"})
            proc = subprocess.run([sys.executable, str(BIN / "pre-tool"), "--host=codex"],
                                  input=json.dumps(payload), capture_output=True, text=True,
                                  cwd=str(self.tree), timeout=180, check=False)
            self.assertEqual(0, proc.returncode, proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            self.assertNotEqual("allow", self.codex_says(command, self.tree), command)
