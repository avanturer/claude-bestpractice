"""The plugin forces its Orchestrator output style on the main session of every project (card 0232).

Measured 07.12 on one card, A/B: without the style the main session wrote all the code itself (0
agents); with it 3 of 3 sessions handed the code to the implementer or the planner. Claude Code
finds `plugin/output-styles/` with no manifest entry and applies a style marked
`force-for-plugin: true`; `keep-coding-instructions: true` keeps its own coding guidance beside it.
The body names the agents it hands work to, so a rename of one of them shows here.
"""

from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from helpers import REPO_ROOT
from test_codex_gates_answer_as_codex_reads import CodexCase

from vibecode_bestway import hookio

STYLE = REPO_ROOT / "plugin" / "output-styles" / "orchestrator.md"
CODEX_HOOKS = REPO_ROOT / "plugin" / "hooks" / "codex.json"
# Codex counts a hook's text at four bytes a token (`approx_token_count`, rust-v0.177.4).
CODEX_BYTES_PER_TOKEN = 4


def split(text: str) -> tuple[dict[str, str], str]:
    """The frontmatter's top-level keys and the body after it."""
    if not text.startswith("---\n"):
        return {}, text
    head, _, body = text[4:].partition("\n---\n")
    meta = {}
    for line in head.splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.startswith(" "):
            meta[key.strip()] = value.strip()
    return meta, body


class TestTheOrchestratorStyle(unittest.TestCase):
    def setUp(self):
        self.assertTrue(STYLE.is_file(), f"{STYLE} is missing")
        self.meta, self.body = split(STYLE.read_text(encoding="utf-8"))

    def test_its_frontmatter_forces_it_and_keeps_the_coding_instructions(self):
        self.assertEqual(self.meta.get("name"), "Orchestrator")
        self.assertEqual(self.meta.get("force-for-plugin"), "true")
        self.assertEqual(self.meta.get("keep-coding-instructions"), "true")
        self.assertTrue(self.meta.get("description"))

    def test_its_body_names_every_agent_it_hands_work_to(self):
        for agent in ("vibecode-bestway:planner", "vibecode-bestway:implementer",
                      "vibecode-bestway:independent-reviewer",
                      "vibecode-bestway:web-researcher"):
            self.assertIn(agent, self.body)

    def test_every_plugin_agent_it_names_exists(self):
        for name in ("planner", "implementer", "independent-reviewer", "web-researcher"):
            self.assertTrue((REPO_ROOT / "plugin" / "agents" / f"{name}.md").is_file(), name)



class TestACodexMainSessionStartsAsTheOrchestrator(CodexCase):
    """Card 0282: Codex has no output styles, so session-start under Codex leads its context with
    the style's body, the plugin's own words outside the fence, at every source: a compaction
    drops the developer context it was given at the start."""

    SOURCES = ("startup", "resume", "clear", "compact", "fork")

    def style_body(self) -> str:
        return split(STYLE.read_text(encoding="utf-8"))[1].strip()

    def context(self, proc) -> str:
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_both_hosts_deliver_the_outcome_policy_to_the_lead(self):
        codex = self.context(self.codex("session-start", "SessionStart.json", source="compact"))
        for host, instructions in (("Claude Code", self.style_body()),
                                   ("Codex", codex.partition(hookio.PROVENANCE)[0])):
            with self.subTest(host=host):
                policy = " ".join(instructions.lower().replace("`", "").split())
                with self.subTest(route="direct"):
                    self.assertIn("choose the owner before deep reads", policy)
                    self.assertIn("one active outcome", policy)
                    self.assertIn("a backlog alone", policy)
                    self.assertIn("web only", policy)
                    self.assertIn("stable revision", policy)
                    self.assertRegex(policy, r"dedicated chat[^.]*implement [^.]*yourself[^.]*isolated tree")
                    self.assertIn("keep fixes with the same owner", policy)
                with self.subTest(route="isolated"):
                    self.assertRegex(policy, r"other outcomes[^.]*delegate[^.]*vibecode-bestway:implementer")
                    self.assertRegex(policy, r"preserve unrelated work[^.]*delegate")
                    self.assertRegex(policy, r"separate owner by user or project request[^.]*delegate")
                with self.subTest(route="handoff"):
                    self.assertRegex(
                        policy, r"outside blind reviews, pass scope, revision, sources, evidence and decisions"
                    )
                    self.assertRegex(policy, r"brief [^.]*exact base")
                    self.assertIn("owner verifies the base before edits", policy)
                    self.assertIn("await commit and concise evidence", policy)
                    self.assertIn("integrate without copying patches or repeating local work", policy)
                    self.assertRegex(policy, r"evidence[^.]*locations[^.]*checks[^.]*failures[^.]*limits")
                    self.assertRegex(policy, r"logs local[^.]*\. [^.]*owners?[^.]*excerpts")
                with self.subTest(route="batch"):
                    self.assertIn("batch independent reads per decision", policy)
                    self.assertIn("continue independent work", policy)
                    self.assertIn("keep combined output brief", policy)
                    self.assertRegex(policy, r"each call's status[^.]*errors[^.]*pending ids")
                    self.assertRegex(policy, r"inspect originals[^.]*gaps[^.]*truncation")
                    self.assertRegex(policy, r"missing[^.]*partial evidence unverified even on exit 0")
                with self.subTest(route="status"):
                    self.assertRegex(policy, r"notifications[^.]*checks[^.]*without polling")
                with self.subTest(route="solo"):
                    self.assertIn("skip agents on explicit solo requests", policy)
                    self.assertIn("keep mandatory checks and gates", policy)
                with self.subTest(route="review"):
                    self.assertRegex(
                        policy, r"behaviour changes[^.]*fresh [^.]*vibecode-bestway:independent-reviewer"
                    )
                    self.assertIn("even for your own code", policy)
                    self.assertRegex(policy, r"criteria[^.]*tree[^.]*base and head")
                    self.assertRegex(policy, r"omit [^.]*patch[^.]*owner report")
                    self.assertRegex(policy, r"fresh[^.]*delta[^.]*callers[^.]*tests[^.]*findings")
                    self.assertRegex(policy, r"review all[^.]*required[^.]*unverified")
                self.assertIn("one vibecode-bestway:implementer owns a result across modules", policy)
                self.assertIn("split only independently deliverable and verifiable results "
                              "without write conflicts or shared exclusive resources", policy)
                self.assertIn("planner only for explicitly requested independent planning or a "
                              "project-required separate spec or independent acceptance tests", policy)
                self.assertIn("early alerts on blockers or decision changes", policy)

    def test_codex_local_exploration_and_waits_survive_resume_and_compaction(self):
        for source in ("startup", "resume", "compact"):
            said = self.context(self.codex("session-start", "SessionStart.json", source=source))
            lead = " ".join(said.partition(hookio.PROVENANCE)[0].lower().replace("`", "").split())
            with self.subTest(source=source):
                self.assertIn("explorer for bulk local reads", lead)
                self.assertIn("symbols first", lead)
                self.assertIn("one-second polls", lead)
                self.assertIn("avoid 1 ms", lead)
                self.assertIn("yield early only for independent work or a due check", lead)
                self.assertIn("finish pending edits before dependent reads or checks", lead)
                self.assertIn("long documents", lead)
                self.assertIn("cell_id", lead)
                self.assertIn("session_id", lead)
                self.assertIn("honor cancellation", lead)

    def test_every_start_of_a_main_session_leads_with_the_style_before_the_board(self):
        style = self.style_body()
        for source in self.SOURCES:
            with self.subTest(source=source):
                said = self.context(self.codex("session-start", "SessionStart.json", source=source))
                self.assertIn(style, said)
                fenced = said.find(hookio.PROVENANCE)
                self.assertGreater(fenced, 0, said)
                self.assertLess(said.find(style), fenced, "the style is not before the board")
                self.assertIn("OTHER LIVE SESSIONS", said[fenced:])
                self.assertNotIn("force-for-plugin", said)

    def test_outside_git_only_the_codex_lead_gets_the_same_guidance_without_repository_state(self):
        start = self.context(self.codex("session-start", "SessionStart.json", source="startup"))
        guidance = start.split(hookio.PROVENANCE, 1)[0].strip()
        self.repo = self.tmp / "outside"
        self.repo.mkdir()
        for source in ("startup", "resume", "compact"):
            with self.subTest(source=source):
                proc = self.codex("session-start", "SessionStart.json", source=source)
                self.assertTrue(proc.stdout, f"Codex got no instructions on {source}: {proc.stderr}")
                self.assertEqual(guidance, self.context(proc).strip())
                child = self.codex("session-start", "SessionStart.json", source=source,
                                   agent_id="a1", agent_type="implementer")
                claude = self.gate("session-start", {"hook_event_name": "SessionStart",
                                                     "session_id": "s1", "source": source})
                for silent in (child, claude):
                    self.assertEqual(0, silent.returncode, silent.stderr)
                    self.assertNotIn("additionalContext", silent.stdout)
                self.assertEqual([], list(self.repo.iterdir()))
        with patch.dict(os.environ, PATH=str(self.repo)):
            proc = self.codex("session-start", "SessionStart.json", source="startup")
            self.assertTrue(proc.stdout, f"Codex got no instructions without git: {proc.stderr}")
            self.assertEqual(guidance, self.context(proc).strip())
            self.assertEqual([], list(self.repo.iterdir()))

    def test_the_orchestrator_gets_the_api_to_resume_an_idle_owner_after_compaction(self):
        said = self.context(self.codex("session-start", "SessionStart.json", source="compact"))
        lead = said.split(hookio.PROVENANCE, 1)[0]
        for name in ("send_message", "followup_task", "wait_agent"):
            self.assertIn(name, lead)

    def test_a_subagents_start_carries_no_style(self):
        proc = self.codex("session-start", "SessionStart.json",
                          agent_id="019b0000-0000-7000-8000-000000000001", agent_type="implementer")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertNotIn(self.style_body()[:200], proc.stdout)

    def test_a_claude_code_start_carries_no_style(self):
        """Claude Code applies the style itself; the start it is given is unchanged."""
        proc = self.gate("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                           "source": "startup"})
        said = self.context(proc)
        self.assertNotIn(self.style_body()[:200], said)
        self.assertTrue(said.startswith(hookio.PROVENANCE), said[:200])

    def test_the_most_a_start_can_say_never_spills_to_a_file(self):
        """Codex replaces a text over the handler's `additionalContextLimit` with a head, a tail and
        a path. The fence cuts the board to what the lead leaves of MAX_ADDITIONAL_CONTEXT_CHARS;
        written in Russian, two bytes a character, that is the most bytes the start can carry."""
        hooks = json.loads(CODEX_HOOKS.read_text(encoding="utf-8"))["hooks"]["SessionStart"]
        limits = [handler.get("additionalContextLimit") for group in hooks for handler in group["hooks"]
                  if "session-start" in handler["command"]]
        self.assertEqual(1, len(limits), hooks)
        said = self.context(self.codex("session-start", "SessionStart.json", source="compact"))
        lead = said[: said.find(hookio.PROVENANCE)].rstrip("\n")
        room = hookio.MAX_ADDITIONAL_CONTEXT_CHARS - len(lead) - 1
        most = len(lead.encode()) + 1 + len(hookio.fence("ж" * room, room).encode())
        self.assertLessEqual(-(-most // CODEX_BYTES_PER_TOKEN), limits[0] or float("inf"))
        self.assertLessEqual(-(-len(said.encode()) // CODEX_BYTES_PER_TOKEN), limits[0] or float("inf"))


if __name__ == "__main__":
    unittest.main()
