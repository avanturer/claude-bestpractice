"""An implementer never pushes; the session that started it integrates and pushes once (card 0121).

Seen before this rule: the pre-push hook this plugin installs runs the project's whole check on
every push, implementers pushed after every round, 44 push-only scripts took 663 minutes, and
four pushing at once queued 13-28 minutes each. Briefs said "do not push" until 30.11 and
"push" from 01.12: a rule written only in briefs did not hold, so the gate holds it.

Each input below is a PreToolUse payload as Claude Code sends it from inside a subagent, where
`agent_id` and `agent_type` are set; the main session's carries neither.
"""

from __future__ import annotations

import json

from helpers import RepoCase, add_origin, git

REFUSAL = "vibecode-bestway: an implementer does not push."
BRANCH = "feat/login-by-code"


class PushCase(RepoCase):
    tree_kept = True

    def setUp(self) -> None:
        super().setUp()
        if self.restored("on-a-branch"):
            return
        add_origin(self.repo, self.tmp)
        git(["checkout", "-q", "-b", BRANCH], self.repo)
        self.write("src/app.py", "x = 1\n")
        self.commit("add the app module")
        self.keep("on-a-branch")

    def pre_tool(self, command: str, agent_type: str | None = None):
        event = {
            "session_id": "S",
            "transcript_path": str(self.tmp / "S.jsonl"),
            "cwd": str(self.repo),
            "permission_mode": "default",
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": command, "description": "Push the branch"},
            "tool_use_id": "toolu_01PushProbe",
        }
        if agent_type is not None:
            event.update(agent_id="a1b2c3d4e5f6a7b8c", agent_type=agent_type)
        proc = self.run_hook("pre-tool", event)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return proc

    def decision(self, proc) -> str:
        said = json.loads(proc.stdout or "{}")
        return said.get("hookSpecificOutput", {}).get("permissionDecision") or ""


class TestAnImplementersPushIsRefused(PushCase):
    def test_a_push_of_its_branch_is_refused_with_the_way_on(self):
        proc = self.pre_tool(f"git push -u origin {BRANCH}", "vibecode-bestway:implementer")
        self.assertEqual("deny", self.decision(proc), proc.stdout)
        reason = self.hook_reason(proc)
        self.assertIn(REFUSAL, reason)
        self.assertIn("report the branch and its head commit", reason)
        self.assertIn("merges it into its own branch and pushes once", reason)

    def test_every_spelling_of_a_push_is_one(self):
        for command in ("git push", f"cd {self.repo} && git push origin HEAD",
                        f"git -C {self.repo} push --force-with-lease origin {BRANCH}",
                        "git add -A && git commit -qm wip && git push"):
            with self.subTest(command=command):
                self.assertIn(REFUSAL, self.hook_reason(self.pre_tool(command, "vibecode-bestway:implementer")))

    def test_the_role_is_read_after_its_plugin(self):
        self.assertIn(REFUSAL, self.hook_reason(self.pre_tool("git push", "implementer")))


class TestOthersPushAsBefore(PushCase):
    def test_the_main_session_is_not_refused_by_this_rule(self):
        proc = self.pre_tool(f"git push -u origin {BRANCH}")
        self.assertNotIn(REFUSAL, self.hook_reason(proc))
        self.assertNotEqual("deny", self.decision(proc), proc.stdout)

    def test_another_agent_is_not_refused_by_this_rule(self):
        for kind in ("vibecode-bestway:planner", "vibecode-bestway:independent-reviewer", "general-purpose",
                     "Explore", "vibecode-bestway:implementer-helper", "my-implementer"):
            with self.subTest(kind=kind):
                proc = self.pre_tool(f"git push -u origin {BRANCH}", kind)
                self.assertNotIn(REFUSAL, self.hook_reason(proc))


class TestAnImplementersOtherGitIsNotRefused(PushCase):
    def test_what_is_no_push_goes_through(self):
        for command in ("git status --short", "git commit -qm 'the login screen'",
                        "git log --oneline --grep push", "echo push",
                        "git rev-parse HEAD && git branch --show-current"):
            with self.subTest(command=command):
                proc = self.pre_tool(command, "vibecode-bestway:implementer")
                self.assertNotIn(REFUSAL, self.hook_reason(proc))
