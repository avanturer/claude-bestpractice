"""Card 0205: the cd gate refuses only a line that really leaves a shell in the shared checkout.

Two false refusals of `gitpolicy.strands_the_shell`, both seen in one project on 05.12:

- A subagent's `cd <main checkout> && find …`. Claude Code keeps no shell directory for an agent:
  its Bash tool skips the step that records where a command ended when the call carries an
  agent id (2.1.337), and tells every agent "Agent threads always have their cwd reset between
  bash calls". Nothing is stranded, so nothing is refused.
- `git worktree add <main>/.claude/worktrees/s2-fast … && cd <main>/.claude/worktrees/s2-fast`:
  the tree did not exist yet when the gate asked git for the trees, so the step into it was
  named "the shared checkout". A linked worktree never is.
"""

from __future__ import annotations

import unittest

from test_gitpolicy import PolicyCase, _verdict
from helpers import git


class TestTheCdGateRefusesOnlyWhatStrands(PolicyCase):
    def mine(self):
        """The session's own tree where Claude Code makes them, inside the main checkout."""
        home = self.repo / ".claude" / "worktrees"
        home.mkdir(parents=True, exist_ok=True)
        tree = home / "s2-a3b"
        git(["worktree", "add", "-q", "-b", "feat/s2-a3b", str(tree)], self.repo)
        return tree

    def bash(self, cwd, command, agent: str = "") -> tuple[str, str]:
        payload = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                   "tool_input": {"command": command}, "cwd": str(cwd)}
        if agent:
            payload.update(agent_id=agent, agent_type="general-purpose")
        return _verdict(self.run_hook("pre-tool", payload, cwd=cwd))

    def test_a_subagent_s_cd_into_the_checkout_is_not_refused(self):
        """The design chat's shape, refused three times to three review agents."""
        mine = self.mine()
        command = (f"cd {self.repo} && find . -name 'review-5-*' -not -path '*/node_modules/*' "
                   "2>/dev/null | head; ls")
        for line in (command,
                     f"cd {self.repo} && find . -path ./node_modules -prune -o -name 'review-*' "
                     f"-print 2>/dev/null | grep -v node_modules | head -30; ls {self.repo}/research "
                     "2>&1 | head",
                     f"cd {self.repo} && git log --oneline -3 && cat README.md"):
            with self.subTest(line=line):
                decision, reason = self.bash(mine, line, agent="a85f081a60a0e6516")
                self.assertEqual("allow", decision, reason)
        # The session's own shell keeps what it is left in, so the same line from it still is.
        decision, reason = self.bash(mine, command)
        self.assertEqual("deny", decision, reason)
        self.assertIn("this would leave the shell in", reason)

    def test_a_subagent_s_write_after_the_step_is_still_refused(self):
        """Only the stranding rule steps aside: the write lands in the main checkout all the same."""
        mine = self.mine()
        for write in ("git add -A", "touch x", "git commit -am wip", "mkdir d", "npm install",
                      "find . -name '*.pyc' -delete", "ls; git reset --hard"):
            with self.subTest(write=write):
                decision, reason = self.bash(mine, f"cd {self.repo} && {write}", agent="a1")
                self.assertEqual("deny", decision, reason)
                # Said as what it is: the agent's shell is left nowhere.
                self.assertNotIn("this would leave the shell in", reason)

    def test_a_tree_the_line_makes_is_not_the_shared_checkout(self):
        """The fable chat's shape, refused six times with the sibling named the shared checkout."""
        mine = self.mine()
        fast = self.repo / ".claude" / "worktrees" / "s2-fast"
        for command in (
            f"git fetch -q origin && git worktree add -q -b chore/local-checks {fast} origin/main "
            f"&& cd {fast} && git log --oneline -1",
            f"git worktree add --lock --reason 'in use' -B chore/x {fast} && cd {fast}/src",
            f"git -C {self.repo} worktree add -b chore/y .claude/worktrees/s2-fast && cd {fast}",
        ):
            with self.subTest(command=command):
                decision, reason = self.bash(mine, command)
                self.assertEqual("allow", decision, reason)

    def test_what_the_line_makes_elsewhere_does_not_free_the_checkout(self):
        """A tree made in the line is the tree, not the checkout around it or a directory beside it."""
        mine = self.mine()
        home = self.repo / ".claude" / "worktrees"
        for command in (
            f"git worktree add -b chore/z {home}/s2-fast && cd {self.repo}",
            f"git worktree add -b chore/z {home}/s2-fast && cd {home}",
            f"git worktree add -b chore/z {home}/s2-fast && cd {home}/s2-fast-not",
            f"mkdir -p {home}/made && cd {home}/made",
            f"echo git worktree add {home}/s2-fast && cd {home}/s2-fast",
        ):
            with self.subTest(command=command):
                decision, reason = self.bash(mine, command)
                self.assertEqual("deny", decision, reason)


if __name__ == "__main__":
    unittest.main()
