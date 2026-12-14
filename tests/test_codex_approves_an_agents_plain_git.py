"""Card 0321: Codex's approvals reviewer is not asked about three plain git commands an agent types.

Measured on 257 escalations Codex sent its `auto_review` reviewer in the founder's Real City chats
(14.12.2026): the PermissionRequest answer (`answer_the_request` in `plugin/bin/pre-tool`, which asks
`vouch.for_bash` with Codex's push added) approved none of them. Three shapes, read as git reads them,
approve 52: `git branch --show-current`, alone or beside the `git add` and `git diff --cached --check`
an agent stages with; `git switch -c|--create NEW [START]` in the linked worktree the session stands in;
and a plain `git fetch [remote]` of a remote this clone names. Each test approves its shape and then pins what
stays with the reviewer beside it: another tree, a forcing or discarding flag, a refspec, an address,
a line with anything else on it. PowerShell guard statements (`$b = git ...`, `if (...) {throw ...}`),
`$env:`, cherry-pick and merge stay the reviewer's (decided against for risk, about 2% more).

Claude Code answers these lines as it did: its PreToolUse vouch is unchanged, and the approval is the
Codex escalation's alone (decision 0206: nothing added for one host changes the other).
"""

from __future__ import annotations

import json
import subprocess
import sys

from helpers import BIN, git
from test_codex_gates_answer_as_codex_reads import CodexCase
from test_codex_permission_request import _CAPTURED, codex_refusal, decided

AGENT = "a1f00d"


class AnAgentsTreeCase(CodexCase):
    """A clone with a remote named origin, its main checkout on a branch of its own, and an agent's
    linked worktree under `.claude/worktrees/`, as Codex's agents stood in the measured chats."""

    def setUp(self) -> None:
        super().setUp()
        remote = self.tmp / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True, capture_output=True)
        git(["remote", "add", "origin", str(remote)], self.repo)
        git(["push", "-q", "origin", "main"], self.repo)
        git(["switch", "-q", "-c", "feature"], self.repo)
        self.sha = git(["rev-parse", "--short", "HEAD"], self.repo)
        self.tree = self.repo / ".claude" / "worktrees" / f"agent-{AGENT}"
        git(["worktree", "add", "-q", "-b", f"worktree-agent-{AGENT}", str(self.tree)], self.repo)
        (self.tree / "src").mkdir(exist_ok=True)
        (self.tree / "src" / "app.py").write_text("print('the first street')\n", encoding="utf-8")

    def codex_says(self, command: str, where=None, windows: bool = False) -> str:
        """Codex's reading of the PermissionRequest answer for `command` run in `where` (the main
        checkout by default): "allow", "deny", or "" for the call left to its reviewer. `windows`: the
        request as it came from Windows, where the line is PowerShell's."""
        where = where or self.repo
        payload = dict(_CAPTURED, cwd=str(where), tool_input={"command": command, "description": "why"})
        if not windows:
            payload["transcript_path"] = str(self.tmp / "rollout.jsonl")
        proc = subprocess.run([sys.executable, str(BIN / "pre-tool"), "--host=codex"],
                              input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(where), timeout=180, check=False)
        self.assertEqual("", codex_refusal(proc), proc.stdout + proc.stderr)
        return decided(proc)[0]

    def assert_approved(self, command: str, where=None, windows: bool = False) -> None:
        self.assertEqual("allow", self.codex_says(command, where, windows), command)

    def assert_not_approved(self, *commands: str, where=None, windows: bool = False) -> None:
        for command in commands:
            self.assertNotEqual("allow", self.codex_says(command, where, windows),
                                f"{command} in {where or self.repo}")

    def claude_code_says(self, command: str, where) -> str | None:
        """What Claude Code's PreToolUse decided for the same line in `where`, under the full profile."""
        proc = self.gate("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                      "tool_name": "Bash", "cwd": str(where),
                                      "tool_input": {"command": command}})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return self.hook_decision(proc)


class TestTheCurrentBranchIsReadWithoutTheReviewer(AnAgentsTreeCase):
    def test_git_branch_show_current_is_approved_as_a_read(self):
        self.assert_approved("git branch --show-current", self.tree)
        self.assert_approved("git branch --show-current")
        # The measured shape: stage, check the staged diff, say which branch it went on.
        self.assert_approved("git add src/app.py && git diff --cached --check && git branch --show-current",
                             self.tree)
        self.assert_approved("git add src/app.py\ngit diff --cached --check\ngit branch --show-current",
                             self.tree, windows=True)

    def test_a_git_branch_that_writes_stays_with_the_reviewer(self):
        self.assert_approved("git branch --show-current", self.tree)
        self.assert_not_approved(
            "git branch -D feature", "git branch -m renamed", "git branch -f feature HEAD",
            "git branch fix/new", "git branch --set-upstream-to=origin/main",
            "git branch --show-current -D feature", where=self.tree)

    def test_a_line_with_anything_unvouched_beside_it_stays_with_the_reviewer(self):
        self.assert_approved("git branch --show-current", self.tree)
        self.assert_not_approved(
            "git branch --show-current && git merge --no-edit feature",
            f"git branch --show-current; git cherry-pick {self.sha}", where=self.tree)
        # PowerShell's guard statements are not read through (out of this card's scope).
        self.assert_not_approved(
            "$b=git branch --show-current\nWrite-Output $b\n"
            f"if ($b -ne 'worktree-agent-{AGENT}') {{throw 'wrong branch'}}",
            "$env:GH_NO_UPDATE_NOTIFIER='1'; git branch --show-current",
            where=self.tree, windows=True)


class TestANewBranchInTheAgentsOwnTreeIsMadeWithoutTheReviewer(AnAgentsTreeCase):
    def test_git_switch_c_in_a_linked_worktree_is_approved(self):
        self.assert_approved("git switch -c fix/first-street", self.tree)
        self.assert_approved("git switch -c fix/first-street origin/main", self.tree)
        self.assert_approved(f"git switch --create docs/first-street {self.sha}", self.tree)
        self.assert_approved(f"git switch -c test/first-street {self.sha}", self.tree, windows=True)

    def test_a_new_branch_in_the_main_checkout_stays_with_the_reviewer(self):
        self.assert_approved("git switch -c fix/first-street origin/main", self.tree)
        self.assert_not_approved("git switch -c fix/first-street",
                                 "git switch -c fix/first-street origin/main",
                                 f"cd .claude/worktrees/agent-{AGENT} && git switch -c fix/first-street")
        self.assert_not_approved(f"cd {self.repo} && git switch -c fix/first-street",
                                 f"git -C {self.repo} switch -c fix/first-street", where=self.tree)

    def test_a_switch_that_forces_discards_or_takes_an_existing_branch_stays_with_the_reviewer(self):
        self.assert_approved("git switch -c fix/first-street origin/main", self.tree)
        # Uncommitted work in the tree: a switch that may drop it, or that overwrites a branch.
        (self.tree / "src" / "app.py").write_text("print('half of a change')\n", encoding="utf-8")
        self.assert_not_approved(
            "git switch -C fix/first-street", "git switch --force-create fix/first-street origin/main",
            "git switch -c fix/first-street --discard-changes", "git switch -c fix/first-street origin/main --force",
            "git switch -f -c fix/first-street", "git switch --merge -c fix/first-street origin/main",
            "git switch feature", "git switch --detach origin/main",
            "git switch -c fix/first-street origin/main extra",
            where=self.tree)

    def test_a_new_branch_with_anything_unvouched_beside_it_stays_with_the_reviewer(self):
        self.assert_approved("git switch -c fix/first-street origin/main", self.tree)
        self.assert_not_approved(
            f"git switch -c fix/first-street origin/main && git cherry-pick {self.sha}",
            "git switch -c fix/first-street && git merge --no-edit origin/main", where=self.tree)
        self.assert_not_approved(
            "git fetch origin\ngit switch -c fix/first-street origin/main\n$b=git branch --show-current\n"
            "if ($b -ne 'fix/first-street') {throw 'wrong branch'}", where=self.tree, windows=True)


class TestAPlainFetchIsMadeWithoutTheReviewer(AnAgentsTreeCase):
    def test_git_fetch_of_a_remote_this_clone_names_is_approved(self):
        self.assert_approved("git fetch origin")
        self.assert_approved("git fetch")
        self.assert_approved("git fetch origin", self.tree)
        self.assert_approved("git fetch origin", windows=True)

    def test_a_fetch_with_a_refspec_a_flag_or_an_address_stays_with_the_reviewer(self):
        self.assert_approved("git fetch origin")
        self.assert_not_approved(
            "git fetch origin main", "git fetch origin +main:main", "git fetch origin main:feature",
            "git fetch origin 'refs/heads/*:refs/heads/*'",
            "git fetch --force origin", "git fetch -f origin", "git fetch --prune origin", "git fetch -p origin",
            "git fetch --upload-pack='touch fetched' origin",
            "git fetch https://example.com/elsewhere.git", "git fetch elsewhere")

    def test_a_fetch_with_anything_unvouched_beside_it_stays_with_the_reviewer(self):
        self.assert_approved("git fetch origin")
        self.assert_not_approved("git fetch origin && git merge --no-edit origin/main",
                                 "git fetch origin; git push origin main")
        self.assert_not_approved("$env:GIT_TERMINAL_PROMPT='0'; git fetch origin", windows=True)


class TestTheApprovalIsCodexsAlone(AnAgentsTreeCase):
    def test_claude_code_answers_each_shape_as_before(self):
        lines = (("git branch --show-current", self.tree),
                 ("git switch -c fix/first-street origin/main", self.tree),
                 ("git fetch origin", self.repo))
        for command, where in lines:
            self.assertEqual("allow", self.codex_says(command, where), command)
        for command, where in lines:
            self.assertNotEqual("allow", self.claude_code_says(command, where), command)


class TestUnderLiteAsUnderFull(AnAgentsTreeCase):
    def test_under_lite_each_shape_is_approved(self):
        """Lite is the default profile (decision 0204); Codex's escalation is vouched under it too."""
        (self.ctx().common_dir / "vibecode-bestway" / "profile.json").unlink()
        self.assert_approved("git add src/app.py && git branch --show-current", self.tree)
        self.assert_approved("git switch -c fix/first-street origin/main", self.tree)
        self.assert_approved("git fetch origin")


if __name__ == "__main__":
    import unittest

    unittest.main()
