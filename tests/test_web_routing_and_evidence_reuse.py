"""Research routing belongs in delivered instructions, even without a loaded skill."""

import json

from test_codex_agents_work_in_their_own_trees import AgentCase
from test_the_main_session_runs_the_orchestrator_style import STYLE, split

from vibecode_bestway import hookio


def guidance(text: str) -> str:
    return " ".join(text.partition(hookio.PROVENANCE)[0].lower().replace("`", "").split())


class TestResearchRouting(AgentCase):
    def assert_reuse(self, policy: str) -> None:
        self.assertIn("reuse verified findings", policy)
        self.assertRegex(policy, r"matching scope and revision")
        self.assertRegex(policy, r"recheck only [^.]*gaps[^.]*changes[^.]*stale[^.]*disputed")
        self.assertIn("independent review and required reruns", policy)

    def test_leads_route_even_one_web_lookup_and_reuse_current_evidence(self) -> None:
        leads = {"style": split(STYLE.read_text(encoding="utf-8"))[1]}
        for source in ("startup", "resume", "compact"):
            proc = self.codex("session-start", "SessionStart.json", source=source)
            self.assertEqual(0, proc.returncode, proc.stderr)
            leads[source] = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        for source, text in leads.items():
            with self.subTest(source=source):
                policy = guidance(text)
                self.assertIn("delegate every web lookup to vibecode-bestway:web-researcher", policy)
                self.assertIn("follow-ups to the same researcher", policy)
                self.assertRegex(policy, r"browse directly only [^.]*solo[^.]*unavailable delegation[^.]*firsthand")
                self.assertIn("targeted lookups locally", policy)
                self.assert_reuse(policy)

    def test_workers_reuse_findings_and_never_ask_the_web_reader_to_delegate_again(self) -> None:
        for i, role in enumerate(("implementer", "planner", "independent-reviewer", "explorer", "web-researcher")):
            claude = "Explore" if role == "explorer" else "vibecode-bestway:" + role
            proc = self.run_hook("subagent-brief", {"session_id": "s1", "agent_id": f"a{i}",
                                 "hook_event_name": "SubagentStart", "agent_type": claude})
            self.assertEqual(0, proc.returncode, proc.stderr)
            context = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
            codex = self.started(role, agent=f"01a26fb1-9aa6-7751-8e83-5155afd0740{i}")
            for host, text in (("Claude", context), ("Codex", codex)):
                with self.subTest(role=role, host=host):
                    policy = guidance(text)
                    self.assertIn("readers do not delegate", policy)
                    self.assertIn("web researchers handle web lookups themselves", policy)
                    self.assertIn("others route all web questions through the lead", policy)
                    self.assert_reuse(policy)
