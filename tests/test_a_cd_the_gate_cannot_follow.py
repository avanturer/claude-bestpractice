"""Card 0216, issue #529: a cd the gate cannot follow does not leave the line in the checkout.

With the shell in the main checkout, `cd $CLAUDE_JOB_DIR/tmp; cat > show.py <<'X' … X`
(`CLAUDE_JOB_DIR` outside every repository, set by the harness, not by the line) was judged a
write to `<main checkout>/show.py`: the `cd` named a place only the shell knows, so it was read
as no `cd` at all, and the require_worktree gate refused the write and made a worktree and a
branch for it. A path holding a variable set nowhere the gate can see is no place it can name
(#244), and a relative path after a `cd` to such a place is no more one. A `cd` operand's
variable the line did not set is read from the hook's own environment first, which carries
`CLAUDE_PROJECT_DIR` and may carry `CLAUDE_JOB_DIR`: `cd $CLAUDE_PROJECT_DIR && echo hi > a.py`
is still a write to the checkout.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from unittest import mock

from test_gitpolicy import PolicyCase, _verdict, write_targets


def _environment(**set_to: str) -> dict[str, str]:
    """The test's environment without the harness's own two directories, then `set_to`."""
    kept = {name: value for name, value in os.environ.items()
            if name not in ("CLAUDE_JOB_DIR", "CLAUDE_PROJECT_DIR")}
    return {**kept, **set_to}


class TestACdTheGateCannotFollow(PolicyCase):
    def bash(self, command: str, **environment: str) -> tuple[str, str]:
        return _verdict(self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(self.repo),
        }, cwd=self.repo, env=_environment(**environment)))

    def targets(self, command: str, **environment: str) -> list[str]:
        with mock.patch.dict(os.environ, _environment(**environment), clear=True):
            return write_targets(command, self.repo)

    def branches(self) -> list[str]:
        return subprocess.run(["git", "branch", "--format=%(refname:short)"], cwd=self.repo,
                              capture_output=True, text=True, check=True).stdout.split()

    def test_the_529_command_passes_and_makes_no_tree(self):
        before = self.branches()
        decision, reason = self.bash(
            "cd $CLAUDE_JOB_DIR/tmp; cat > show.py <<'X'\nprint('hi')\nX")
        self.assertEqual("allow", decision, reason)
        self.assertIsNone(self.provisioned(), "a worktree was made for a write outside the repo")
        self.assertEqual(before, self.branches())

    def test_a_relative_write_after_such_a_cd_names_no_place(self):
        for command in (
            "cd $CLAUDE_JOB_DIR/tmp; cat > show.py <<'X'\nx\nX",
            "cd ${UNSET}/tmp && echo hi > out.txt",
            "cd $UNSET\nsed -i 's/a/b/' x.py",
            "cd -; rm -rf build",
        ):
            with self.subTest(command=command):
                self.assertEqual([], self.targets(command))

    def test_a_write_into_the_checkout_after_it_is_still_caught(self):
        for command in (
            f"cd $UNSET; echo hi > {self.repo}/a.py",
            f"cd $UNSET; cd {self.repo}; echo hi > a.py",
        ):
            with self.subTest(command=command):
                self.assertEqual([str(self.repo / "a.py")], self.targets(command))
                decision, reason = self.bash(command)
                self.assertEqual("deny", decision, reason)
                self.assertIn("main checkout", reason)

    def test_a_write_before_it_is_still_where_the_shell_stands(self):
        self.assertEqual([str(self.repo / "a.py")],
                         self.targets("echo hi > a.py; cd $UNSET; echo x > b.py"))

    def test_a_cd_to_the_project_dir_the_hook_is_given_is_still_the_checkout(self):
        """The review of ac4fd3c: refused on origin/main, let through by clearing every cd."""
        command = "cd $CLAUDE_PROJECT_DIR && echo hi > a.py"
        project = str(self.repo)
        self.assertEqual([str(self.repo / "a.py")],
                         self.targets(command, CLAUDE_PROJECT_DIR=project))
        decision, reason = self.bash(command, CLAUDE_PROJECT_DIR=project)
        self.assertEqual("deny", decision, reason)
        self.assertIn("main checkout", reason)

    def test_the_529_command_lands_in_the_job_dir_the_hook_is_given(self):
        with tempfile.TemporaryDirectory() as outside:
            job = os.path.realpath(outside)
            command = "cd $CLAUDE_JOB_DIR/tmp; cat > show.py <<'X'\nprint('hi')\nX"
            self.assertEqual([os.path.join(job, "tmp", "show.py")],
                             self.targets(command, CLAUDE_JOB_DIR=job))
            before = self.branches()
            decision, reason = self.bash(command, CLAUDE_JOB_DIR=job)
            self.assertEqual("allow", decision, reason)
            self.assertIsNone(self.provisioned())
            self.assertEqual(before, self.branches())

    def test_a_directory_only_a_command_substitution_names_stays_unknown(self):
        """The gate runs nothing on the line: `$(pwd)` is the shell's to fill in."""
        self.assertEqual([], self.targets("D=$(pwd); cd $D; echo > a.py"))


if __name__ == "__main__":
    unittest.main()
