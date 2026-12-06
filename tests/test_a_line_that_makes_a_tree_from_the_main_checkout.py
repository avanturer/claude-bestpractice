"""Card 0228: the line that makes a tree and copies the ignored `.env` files into it, run from the main
checkout, is judged and not failed closed.

Seen in fuddy on 06.12 at 16:44 (Moscow), plugin 2.30.5: right after `ExitWorktree` the chat ran the line
below and `pre-tool` answered "gate failed (FileNotFoundError: ... .claude/worktrees/prefs-worktree).
Failing closed." The store kept only the deepest frame, `gitctx.py:45`: a git call made with the tree the
line was about to make as its working directory. Neither 2.31.0 nor 2.30.5 does it again on a fixture
holding that line, fuddy's switches, its ignore rules and the tree the chat had just left, so the trigger
was state no fixture here holds. These keep the line judged as it is today.
"""

from __future__ import annotations

from helpers import RepoCase, add_origin, git

SESSION = "ed1c79d9-2adb-43bd-aab5-4e9f0a7f3fc6"

# fuddy's switches that rule a write from the main checkout, as its committed config had them on 06.12.
FUDDY = {"require_worktree": True, "protect_trunk": True, "leases_enabled": True,
         "scope_drift_block": True, "require_task": True, "block_unfinished_work": True,
         "autonomy": "vibecode"}


def the_line(card: str) -> str:
    """The chat's line, its card number aside."""
    return (f"claude-bp-plan claim {card} && git fetch -q origin main && "
            "git worktree add .claude/worktrees/prefs-worktree -b docs/prefs-worktree origin/main && "
            "cp .env .claude/worktrees/prefs-worktree/ && cp mobile/.env .claude/worktrees/prefs-worktree/mobile/")


class TestALineThatMakesATreeFromTheMainCheckout(RepoCase):
    relax_git_policy = False

    def setUp(self) -> None:
        super().setUp()
        self.configure(**FUDDY)
        self.write(".gitignore", ".env\n.env.*\n.claude/worktrees/\n")
        self.commit("fuddy's switches and ignore rules")
        add_origin(self.repo, self.tmp)
        self.write(".env", "DATABASE_URL=postgres://localhost/fuddy\n")
        self.write("mobile/.env", "API_URL=http://localhost:8000\n")
        from claude_bestpractice import plan

        self.card = plan.add(self.ctx(), "preferences.md: drop ../fuddy-<topic>",
                             paths=[".claude/rules/preferences.md"], done_when="pull request open").id

    def judged(self, cwd=None):
        return self.run_hook("pre-tool", {
            "session_id": SESSION, "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "permission_mode": "auto",
            "tool_input": {"command": the_line(self.card), "description": "Claim card and create new worktree"},
        }, cwd=cwd)

    def assert_judged(self, proc) -> None:
        said = proc.stdout + proc.stderr
        self.assertNotIn("gate failed", said)
        self.assertNotIn("Failing closed", said)
        self.assertEqual(proc.returncode, 0, said[-2000:])
        self.assertNotEqual(self.hook_decision(proc), "deny", self.hook_reason(proc))
        self.assertFalse((self.repo / ".claude" / "worktrees" / "prefs-worktree").exists())

    def test_the_line_from_a_session_that_started_in_the_main_checkout(self) -> None:
        self.run_hook("session-start", {"session_id": SESSION, "hook_event_name": "SessionStart",
                                        "source": "startup"})
        self.assert_judged(self.judged())

    def test_the_line_right_after_the_chat_left_the_tree_it_worked_in(self) -> None:
        left = self.repo / ".claude" / "worktrees" / "claude-md-worktree"
        git(["worktree", "add", "-q", str(left), "-b", "docs/claude-md-worktree"], self.repo)
        self.run_hook("session-start", {"session_id": SESSION, "hook_event_name": "SessionStart",
                                        "source": "resume"}, cwd=left)
        self.run_hook("pre-tool", {"session_id": SESSION, "hook_event_name": "PreToolUse",
                                   "tool_name": "ExitWorktree", "tool_input": {"action": "keep"}}, cwd=left)
        self.assert_judged(self.judged())
