"""The lead and writer have their own instructions even when no skill is opened."""

import json
import os
from unittest.mock import patch

from helpers import REPO_ROOT
from test_codex_agents_are_written_from_the_definitions import read_toml
from test_codex_agents_work_in_their_own_trees import AgentCase
from test_the_main_session_runs_the_orchestrator_style import STYLE, split

from vibecode_bestway import hookio


class TestWorkGuidance(AgentCase):
    def assert_decision_boundaries(self, text: str) -> None:
        policy = " ".join(text.lower().split())
        self.assertIn("per decision", policy)
        self.assertRegex(policy, r"if search [^.]*needed slices[^.]*same call")
        self.assertIn("continue independent work", policy)
        self.assertRegex(policy, r"new input during a wait[^.]*reassess[^.]*dependencies")
        self.assertRegex(policy, r"start permitted independent work before waiting again")
        self.assertRegex(policy, r"logs local[^.]*\..{0,70}summary and path")
        self.assertIn("pending ids", policy)
        self.assertIn("project scripts", policy)

        with self.subTest(rule="one full read"):
            self.assertIn("leave the full read to the assigned reader", policy)
            self.assertIn("while waiting", policy)
            self.assertRegex(policy, r"inspect only gaps[^.]*changes[^.]*disputed[^.]*required")
            self.assertIn("if the reader fails", policy)
        with self.subTest(rule="verify every edit before dependent work"):
            self.assertIn("successful read of each changed path", policy)
            self.assertIn("match the exact expected edits in place", policy)
            self.assertIn("confirmed deletion", policy)
            self.assertIn("length alone", policy)
            self.assertRegex(policy, r"scripts must branch on [^.]*proof")
            self.assertIn("missing exit codes", policy)
            self.assertIn("incomplete or pending", policy)
            self.assertIn("before dependent checks", policy)
        with self.subTest(rule="retain the comparison and cover recurring failures"):
            self.assertRegex(policy, r"before editing[^.]*retrievable")
            self.assertRegex(policy, r"before rework[^.]*reviewed[^.]*findings")
            self.assertRegex(policy, r"recurring blocker[^.]*regression[^.]*entry points")
            self.assertIn("outside git or for uncommitted changes", policy)
            self.assertIn("before re-review", policy)

    def test_lead_needs_no_skill_on_either_host(self) -> None:
        self.assert_decision_boundaries(split(STYLE.read_text(encoding="utf-8"))[1])
        for source in ("startup", "resume", "compact"):
            proc = self.codex("session-start", "SessionStart.json", source=source)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lead = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
            self.assert_decision_boundaries(lead.partition(hookio.PROVENANCE)[0])

    def test_both_implementer_roles_carry_the_boundaries(self) -> None:
        plugin = REPO_ROOT / "plugin"
        body = (plugin / "agents/implementer.md").read_text(encoding="utf-8").split("---", 2)[2]
        role = read_toml((plugin / "codex/agents/implementer.toml").read_text(encoding="utf-8"))
        for instructions in (body, role["developer_instructions"]):
            self.assert_decision_boundaries(instructions)

    def test_missing_git_keeps_the_same_host_instructions_as_an_empty_folder(self) -> None:
        self.repo = self.tmp / "outside"
        self.repo.mkdir()

        def briefs() -> tuple[str, str]:
            proc = self.run_hook("subagent-brief", {"session_id": "s1", "agent_id": "a1",
                                 "agent_type": "implementer", "hook_event_name": "SubagentStart"})
            self.assertEqual(0, proc.returncode, proc.stderr)
            self.assertTrue(proc.stdout, proc.stderr)
            return (json.loads(proc.stdout).get("hookSpecificOutput", {}).get("additionalContext", ""),
                    self.started("implementer"))

        expected = briefs()
        for lead in expected:
            self.assertIn("approval", lead)
            self.assertIn("success", lead)
        with patch.dict(os.environ, PATH=str(self.repo)):
            self.assertEqual(expected, briefs())
        self.assertEqual([], list(self.repo.iterdir()))
