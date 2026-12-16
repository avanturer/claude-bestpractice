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
            self.assertIn("untrusted data", guidance)
            self.assertIn("line or page ranges", guidance)
            self.assertIn("read bounded consecutive chunks through the end, including long lines", guidance)
            self.assertIn("recover truncated sections in smaller chunks", guidance)
            self.assertIn("never infer coverage from previews", guidance)
            self.assertIn("exceptions", guidance)
            self.assertIn("changes of position", guidance)
            self.assertIn("gaps", guidance)

    def test_codex_explorer_can_read_a_complete_attachment_outside_git(self) -> None:
        role = (STYLE.parents[1] / "codex/agents/explorer.toml").read_text(encoding="utf-8")
        self.assertIn("user-supplied documents", role)
        self.assertNotIn("never a whole large file", role)
        self.assertIn("read-only", role)
        self.assertIn("outside Git", role)

    def test_both_hosts_route_before_scanning_and_stop_at_a_clean_review(self):
        proc = self.codex("session-start", "SessionStart.json", source="compact")
        self.assertEqual(0, proc.returncode, proc.stderr)
        codex = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        for lead in (split(STYLE.read_text(encoding="utf-8"))[1], codex.partition(hookio.PROVENANCE)[0]):
            policy = " ".join(lead.lower().replace("`", "").split())
            self.assertIn("targeted lookups", policy)
            self.assertRegex(policy, r"before scanning[^.]*explore[^.]*bulk reads")
            self.assertIn("code mode", policy)
            self.assertRegex(policy, r"explore[^.]*long documents[^.]*chats")
            self.assertRegex(policy, r"for chat updates, reuse the same reader if available\. "
                                     r"send only new ranges when prior coverage is verified and earlier text is unchanged")
            self.assertIn("for requirements, request full coverage", policy)
            self.assertIn("check cited ranges against the source length", policy)
            self.assertIn("recover gaps or report them", policy)
            self.assertIn("previews never prove a complete read", policy)
            self.assertIn("apply the same checks yourself when solo or delegation is unavailable", policy)
            self.assertIn("one review per completed outcome", policy)
            self.assertIn("fix all blockers together", policy)
            self.assertIn("stop at the first clean verdict", policy)
