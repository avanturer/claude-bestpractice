"""Card 0216, issue #529: a cd the gate cannot follow does not leave the line in the checkout.

With the shell in the main checkout, `cd $CLAUDE_JOB_DIR/tmp; cat > show.py <<'X' … X`
(`CLAUDE_JOB_DIR` outside every repository, set by the harness, not by the line) was judged a
write to `<main checkout>/show.py`: the `cd` named a place only the shell knows, so it was read
as no `cd` at all, and the require_worktree gate refused the write and made a worktree and a
branch for it. A path holding a variable the line did not set is no place this gate can name
(#244), and a relative path after a `cd` to such a place is no more one.
"""

from __future__ import annotations

import subprocess
import unittest

from test_gitpolicy import PolicyCase, _verdict, write_targets


class TestACdTheGateCannotFollow(PolicyCase):
    def bash(self, command: str) -> tuple[str, str]:
        return _verdict(self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(self.repo),
        }, cwd=self.repo))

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
                self.assertEqual([], write_targets(command, self.repo))

    def test_a_write_into_the_checkout_after_it_is_still_caught(self):
        for command in (
            f"cd $UNSET; echo hi > {self.repo}/a.py",
            f"cd $UNSET; cd {self.repo}; echo hi > a.py",
        ):
            with self.subTest(command=command):
                self.assertEqual([str(self.repo / "a.py")], write_targets(command, self.repo))
                decision, reason = self.bash(command)
                self.assertEqual("deny", decision, reason)
                self.assertIn("main checkout", reason)

    def test_a_write_before_it_is_still_where_the_shell_stands(self):
        self.assertEqual([str(self.repo / "a.py")],
                         write_targets("echo hi > a.py; cd $UNSET; echo x > b.py", self.repo))


if __name__ == "__main__":
    unittest.main()
