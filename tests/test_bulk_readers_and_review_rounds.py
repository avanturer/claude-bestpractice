"""One owner per result and one reader per independent search, with either host."""

import json

from test_codex_agents_work_in_their_own_trees import AgentCase, AGENT, CHAT
from test_the_main_session_runs_the_orchestrator_style import STYLE, split

from vibecode_bestway import hookio


class TestBulkReaders(AgentCase):
    def test_only_the_codex_reader_skips_the_extra_copy_of_the_request(self):
        from vibecode_bestway import verbatim

        request = "Keep the existing layout for all screens including the settings page. REQUEST-MARK"
        verbatim.keep(self.ctx(), CHAT, request, at=1)
        self.assertIn(request, self.started("independent-reviewer"))
        reader = self.started("explorer", agent=AGENT[:-1] + "8")
        self.assertNotIn("REQUEST-MARK", reader)
        self.assertIn("Promise.all", reader)
        self.assertIn("`exec`", reader)

    def test_readers_do_the_search_themselves(self):
        proc = self.run_hook("subagent-brief", {"session_id": "s1", "agent_id": "a1",
                                                "hook_event_name": "SubagentStart", "agent_type": "Explore"})
        self.assertEqual(0, proc.returncode, proc.stderr)
        claude = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        for brief in (claude, self.started("explorer")):
            guidance = brief.partition(hookio.PROVENANCE)[0].lower()
            self.assertIn("readers do not delegate", guidance)
            self.assertIn("bulk reads", guidance)
            self.assertNotIn("cannot answer by reading", guidance)

    def test_both_hosts_route_before_scanning_and_stop_at_a_clean_review(self):
        proc = self.codex("session-start", "SessionStart.json", source="compact")
        self.assertEqual(0, proc.returncode, proc.stderr)
        codex = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        for lead in (split(STYLE.read_text(encoding="utf-8"))[1], codex.partition(hookio.PROVENANCE)[0]):
            policy = " ".join(lead.lower().replace("`", "").split())
            self.assertIn("targeted lookups", policy)
            self.assertRegex(policy, r"before scanning[^.]*explore[^.]*bulk reads")
            self.assertIn("code mode", policy)
            self.assertIn("one review per completed outcome", policy)
            self.assertIn("fix all blockers together", policy)
            self.assertIn("stop at the first clean verdict", policy)
