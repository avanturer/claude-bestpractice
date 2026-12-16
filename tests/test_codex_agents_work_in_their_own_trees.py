"""Card 0286: agents under Codex. Codex makes no tree for an agent (it has no WorktreeCreate) and holds
no agent to its TOML's `sandbox_mode` (measured on 0.177.4), so the plugin does both: SubagentStart
makes the tree of a role whose definition says `isolation: worktree` and tells the agent where it is,
pre-tool refuses that agent a write outside it and refuses a read-only role every write, and
SubagentStop records a reviewer's verdict and puts away a tree its agent left nothing in.

An agent's events carry the chat's `session_id` and the agent's own `agent_id`, and stand in the
chat's directory unless the agent passed its tree as `workdir`.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from helpers import BIN, add_origin, gate_module, git
from test_codex_gates_answer_as_codex_reads import FIXTURES, CodexCase, codex_refusal

from vibecode_bestway import hookio, mergecheck, sessions, store

AGENT = "01a26fb1-9aa6-7751-8e83-5155afd07407"
CHAT = "01a26fb1-7d5b-7713-b0d4-fe300ee974c4"


class AgentCase(CodexCase):
    def as_codex(self, gate: str, fixture: str, **changed) -> subprocess.CompletedProcess:
        """`gate` run as Codex runs it, on the real payload `fixture` with `changed` over it."""
        payload = json.loads((FIXTURES / fixture).read_text(encoding="utf-8"))
        payload.update(cwd=str(self.repo), transcript_path=str(self.tmp / "agent-rollout.jsonl"))
        payload.update(changed)
        return subprocess.run([sys.executable, str(BIN / gate), "--host=codex"],
                              input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180, check=False)

    def started(self, role: str, agent: str = AGENT) -> str:
        """The agent `role` started from this repository: what its brief says."""
        proc = self.as_codex("subagent-brief", "SubagentStart.json", agent_id=agent, agent_type=role)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout or "{}").get("hookSpecificOutput", {}).get("additionalContext", "")

    def its_call(self, role: str, command: str, agent: str = AGENT, **changed) -> subprocess.CompletedProcess:
        return self.as_codex("pre-tool", "PreToolUse.subagent.Bash.json", agent_id=agent,
                             agent_type=role, tool_input={"command": command}, **changed)

    def its_patch(self, role: str, *body: str, agent: str = AGENT) -> subprocess.CompletedProcess:
        text = "\n".join(("*** Begin Patch", *body, "*** End Patch"))
        return self.as_codex("pre-tool", "PreToolUse.apply_patch.json", agent_id=agent,
                             agent_type=role, tool_input={"command": text})

    def ended(self, role: str, reply: str = "Done.", agent: str = AGENT) -> subprocess.CompletedProcess:
        proc = self.as_codex("subagent-brief", "SubagentStop.json", agent_id=agent, agent_type=role,
                             last_assistant_message=reply)
        self.assertEqual("", codex_refusal("SubagentStop", proc), proc.stdout + proc.stderr)
        return proc

    def trees(self) -> list[Path]:
        listed = git(["worktree", "list", "--porcelain"], self.repo)
        return [Path(line.split(" ", 1)[1]).resolve() for line in listed.splitlines()
                if line.startswith("worktree ")][1:]


class TestAnAgentsBase(AgentCase):
    def setUp(self) -> None:
        super().setUp()
        self.base = git(["rev-parse", "HEAD"], self.repo)
        self.newer = git(["commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "remote work"], self.repo)
        git(["update-ref", "refs/remotes/origin/main", self.newer], self.repo)

    def check_children(self, expected: str, revision: str = "HEAD") -> None:
        for host in ("Codex", "Claude Code"):
            with self.subTest(host=host):
                before = set(self.trees())
                if host == "Codex":
                    self.started("implementer")
                else:
                    made = self.run_hook(
                        "worktree-create",
                        {"session_id": "s1", "hook_event_name": "WorktreeCreate", "name": "agent-a1"},
                    )
                    self.assertEqual(0, made.returncode, made.stderr)
                (child,) = set(self.trees()) - before
                self.assertEqual(expected, git(["rev-parse", revision], child))
                if revision == "HEAD^":
                    self.assertEqual("pending", (child / "notes").read_text(encoding="utf-8"))

    def test_a_main_checkout_still_refreshes(self):
        self.check_children(self.newer)

    def test_full_keeps_the_linked_branch(self):
        parent = self.tmp / "parent"
        git(["worktree", "add", "-b", "pinned", str(parent), self.base], self.repo)
        self.repo = parent
        self.check_children(self.base)

    def detached_lite(self) -> None:
        store.write_json(store.tier_b(self.ctx(), "profile.json"), {"profile": "lite"})
        parent = self.tmp / "parent"
        git(["worktree", "add", "--detach", str(parent), self.base], self.repo)
        self.repo = parent

    def test_lite_keeps_the_detached_commit(self):
        self.detached_lite()
        self.check_children(self.base)

    def test_lite_carries_edits_on_the_detached_commit(self):
        self.detached_lite()
        self.write("notes", "pending")
        self.check_children(self.base, "HEAD^")


class TestAnImplementerWorksInATreeOfItsOwn(AgentCase):
    def test_its_start_makes_a_tree_and_its_brief_names_it(self):
        brief = self.started("implementer")
        self.assertEqual(1, len(self.trees()), brief)
        tree = self.trees()[0]
        self.assertIn(str(tree), brief)
        self.assertIn("workdir", brief)

    def test_a_second_start_of_the_same_agent_gets_the_same_tree(self):
        self.started("implementer")
        self.started("implementer")
        self.assertEqual(1, len(self.trees()))

    def test_a_role_without_isolation_gets_no_tree(self):
        self.started("independent-reviewer")
        self.assertEqual([], self.trees())

    def test_a_write_outside_its_tree_is_refused_naming_the_tree(self):
        self.started("implementer")
        tree = self.trees()[0]
        self.assert_refused(self.its_call("implementer", "echo x > notes.txt"), str(tree))
        self.assert_refused(self.its_patch("implementer", f"*** Add File: {self.repo / 'src' / 'a.py'}",
                                           "+x = 1"), str(tree))

    def test_a_write_in_its_tree_goes_through(self):
        self.started("implementer")
        tree = self.trees()[0]
        self.assert_let_through(self.its_call("implementer", f"echo x > {tree / 'notes.txt'}"))
        self.assert_let_through(self.its_call("implementer", "echo x > notes.txt", cwd=str(tree)))
        self.assert_let_through(self.its_patch("implementer", f"*** Add File: {tree / 'src' / 'a.py'}",
                                               "+x = 1"))

    def test_an_implementer_whose_tree_was_not_made_is_refused_every_write(self):
        """Card 0290: SubagentStart timed out or could not make the tree, so the agent stands in the
        chat's tree; it is refused every write there, told its tree could not be made, and reads."""
        for proc in (self.its_call("implementer", "echo x > notes.txt"),
                     self.its_patch("implementer", f"*** Add File: {self.repo / 'src' / 'a.py'}", "+x = 1"),
                     self.its_call("implementer", "git commit -am work")):
            self.assert_refused(proc, "could not be made")
        self.assert_let_through(self.its_call("implementer", "git log --oneline -5"))

    def test_a_commit_run_outside_its_tree_is_refused(self):
        self.started("implementer")
        self.assert_refused(self.its_call("implementer", "git commit -am work"), str(self.trees()[0]))

    def test_it_is_refused_a_push(self):
        self.started("implementer")
        proc = self.its_call("implementer", "git push origin HEAD", cwd=str(self.trees()[0]))
        self.assert_refused(proc, "an implementer does not push")

    def test_a_cli_it_runs_is_told_the_agents_own_session(self):
        """Its card and its claims are its own, in its own tree: `vbw-plan` there runs as
        the agent, not as the chat that started it."""
        self.started("implementer")
        proc = self.its_call("implementer", f"{BIN / 'vbw-plan'} list", cwd=str(self.trees()[0]))
        self.assertEqual("", codex_refusal("PreToolUse", proc), proc.stdout + proc.stderr)
        said = json.loads(proc.stdout)["hookSpecificOutput"]["updatedInput"]["command"]
        self.assertIn(AGENT, said)
        self.assertNotIn("01a26fb1-7d5b-7713-b0d4-fe300ee974c4", said)


class TestAReadOnlyRoleWritesNothing(AgentCase):
    def test_a_reviewer_is_refused_any_write(self):
        for proc in (self.its_call("independent-reviewer", "echo x > notes.txt"),
                     self.its_call("independent-reviewer", f"echo x > {self.tmp / 'scratch.txt'}"),
                     self.its_patch("independent-reviewer", "*** Add File: notes.txt", "+x"),
                     self.its_call("independent-reviewer", "git commit -am work")):
            self.assert_refused(proc, "independent-reviewer")

    def test_the_explorer_and_the_web_researcher_are_refused_a_write(self):
        for role in ("explorer", "web-researcher"):
            self.assert_refused(self.its_call(role, "echo x > notes.txt"), role)

    def test_a_reviewer_reads_freely(self):
        self.assert_let_through(self.its_call("independent-reviewer", "git log --oneline -5"))

    def test_an_agent_of_no_role_the_plugin_defines_is_not_held(self):
        self.assert_let_through(self.its_call("tester", "echo x > notes.txt"))


class TestAnAgentsEnd(AgentCase):
    def test_a_reviewers_verdict_is_recorded_for_the_diff_it_read(self):
        git(["checkout", "-q", "-b", "feat/x"], self.repo)
        self.write("src/app.py", "x = 1\n")
        self.commit("the work")
        brief = self.started("independent-reviewer", agent="r1")
        named = mergecheck.patch_of(self.ctx(), mergecheck._record_here(self.ctx()), "HEAD")[:8]
        self.assertIn(named, brief)
        self.ended("independent-reviewer", f"1. src/app.py:1 is wrong.\nVERDICT: 1 blocking on {named}",
                   agent="r1")
        held = store.read_json(mergecheck._reviews_file(self.ctx(), "feat/x"), default={})
        verdicts = list(mergecheck._kept(held, mergecheck.VERDICTS).values())
        self.assertEqual([1], [row["blocking"] for row in verdicts])

    def test_a_tree_its_agent_left_nothing_in_is_put_away(self):
        add_origin(self.repo, self.tmp)
        self.started("implementer")
        self.assertEqual(1, len(self.trees()))
        self.ended("implementer")
        self.assertEqual([], self.trees())

    def test_a_tree_holding_work_stays(self):
        add_origin(self.repo, self.tmp)
        self.started("implementer")
        tree = self.trees()[0]
        (tree / "work.py").write_text("y = 2\n")
        self.ended("implementer")
        self.assertEqual([tree], self.trees())

    def the_chats_call(self, command: str) -> subprocess.CompletedProcess:
        """A call of the chat that started the agent, in its own directory."""
        return self.as_codex("pre-tool", "PreToolUse.Bash.json", session_id=CHAT,
                             tool_input={"command": command})

    def test_a_finished_agent_leaves_the_board_and_the_chat_may_remove_its_merged_tree(self):
        """Card 0293: Codex sends SessionEnd for the chat alone, so an agent's end is its
        SubagentStop. Left live, it stood on the board, and the chat was refused the removal of
        the tree whose work it had just merged."""
        add_origin(self.repo, self.tmp)
        self.started("implementer")
        tree = self.trees()[0]
        self.assert_let_through(self.its_patch("implementer", f"*** Add File: {tree / 'work.py'}",
                                               "+y = 2"))
        (tree / "work.py").write_text("y = 2\n")
        git(["add", "work.py"], tree)
        git(["commit", "-q", "-m", "the work"], tree)
        self.ended("implementer")
        self.assertEqual([tree], self.trees())
        git(["merge", "-q", "--no-edit", git(["branch", "--show-current"], tree).strip()], self.repo)
        self.assertEqual([], [r.session_id for r in sessions.live_sessions(self.ctx())
                              if hookio.composed_from(r.session_id, AGENT)])
        self.assert_let_through(self.the_chats_call(f"git worktree remove {tree}"))

    def test_a_finished_agent_holds_no_lease(self):
        """A worker of no tree leases in the chat's own checkout: at its end the file is free."""
        self.assert_let_through(self.its_patch("tester", "*** Add File: notes.txt", "+x"))
        self.assertTrue(sessions.leases_held_by(self.ctx(), hookio.compose_session_id(AGENT, str(self.repo))))
        self.ended("tester")
        self.assertEqual([], sessions.leases_held_by(self.ctx(),
                                                     hookio.compose_session_id(AGENT, str(self.repo))))
        self.assert_let_through(self.as_codex("pre-tool", "PreToolUse.apply_patch.json", session_id=CHAT,
                                              tool_input={"command": "*** Begin Patch\n*** Update File: notes.txt\n@@\n-x\n+y\n*** End Patch"}))


class TestAPluginRoleStartsWithoutTheChatsHistory(AgentCase):
    """Card 0320: Codex's `spawn_agent` copies the chat's whole history into the agent unless
    `fork_turns` is "none". In one chat 9 spawns of 9 left it out: two independent reviewers started
    at 101k and 178k tokens, no longer independent, and agents worked on the chat's tree paths."""

    ROLES = ("planner", "implementer", "independent-reviewer", "web-researcher", "explorer")

    def spawn(self, agent_type: str, **fork) -> subprocess.CompletedProcess:
        return self.as_codex("pre-tool", "PreToolUse.collaborationspawn_agent.json",
                             tool_input={"task_name": "work", "agent_type": agent_type,
                                         "message": "the task", **fork})

    def test_a_plugin_role_spawned_without_fork_turns_is_refused_with_the_fix(self):
        for role in self.ROLES:
            with self.subTest(role):
                self.assert_refused(self.spawn(role), 'fork_turns: "none"')

    def test_one_spawned_with_the_whole_history_is_refused(self):
        self.assert_refused(self.spawn("independent-reviewer", fork_turns="all"), 'fork_turns: "none"')

    def test_one_spawned_without_the_history_is_let_through(self):
        for role in self.ROLES:
            with self.subTest(role):
                self.assert_let_through(self.spawn(role, fork_turns="none"))

    def test_an_agent_type_not_the_plugins_keeps_the_history_it_asks_for(self):
        self.assert_let_through(self.spawn("tester"))
        self.assert_let_through(self.spawn("tester", fork_turns="all"))


class TestACodexAgentIsBriefedInCodexTerms(AgentCase):
    """Card 0320: the brief's opening reached Codex agents in Claude Code's terms (`vibecode-bestway:`
    names, Explore, what Claude Code refuses)."""

    CLAUDE_CODE_ONLY = ("Claude Code", "Explore", "vibecode-bestway:", "EnterWorktree", "SendMessage")

    def test_every_role_starts_with_the_codex_opening_and_no_claude_code_term(self):
        lead = gate_module("subagent-brief").CODEX_LEAD
        for role in ("planner", "implementer", "independent-reviewer", "web-researcher", "explorer", "tester"):
            with self.subTest(role):
                said = self.started(role, agent=f"01a26fb1-9aa6-7751-8e83-5155afd0740{len(role) % 10}")
                self.assertTrue(said.startswith(lead), said[:600])
                self.assertEqual([], [term for term in self.CLAUDE_CODE_ONLY if term in lead])

    def test_it_still_says_to_run_git_one_plain_command_a_line(self):
        lead = gate_module("subagent-brief").CODEX_LEAD
        for words in ("one plain command", "`;`", "`&&`", "pipe", "$(", "loop", "spawn_agent", "fork_turns"):
            self.assertIn(words, lead)

    def test_a_worker_gets_the_cell_and_process_wait_apis_before_the_repository_data(self):
        lead = self.started("implementer").split(hookio.PROVENANCE, 1)[0]
        for name in ("wait", "cell_id", "write_stdin", "session_id", "yield_time_ms", "Promise.all"):
            self.assertIn(name, lead)

    def test_only_the_codex_implementer_gets_the_conditional_edit_and_check_instruction(self):
        instruction = ("When an edit has a clear success signal and its local checks are known, use one "
                       "`exec`: await the edit, run checks only on success, and return both results. "
                       "Stop for uncertainty or separate approval.")
        lead = self.started("implementer").split(hookio.PROVENANCE, 1)[0]
        self.assertIn(instruction, lead.splitlines())
        self.assertLess(lead.index("vbw-plan"), lead.index(instruction))
        for i, role in enumerate(("planner", "independent-reviewer", "web-researcher", "explorer")):
            with self.subTest(role):
                self.assertNotIn(instruction, self.started(role, agent=f"{AGENT[:-1]}{i}"))
        proc = self.run_hook("subagent-brief", {"session_id": "s1", "hook_event_name": "SubagentStart",
                                                "agent_id": "a1", "agent_type": "implementer"})
        self.assertNotIn(instruction, json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"])


class TestResearchBriefs(AgentCase):
    def test_only_the_codex_reader_skips_the_extra_copy_of_the_request(self):
        from vibecode_bestway import verbatim

        request = "Keep the existing layout for all screens including the settings page. REQUEST-MARK"
        verbatim.keep(self.ctx(), CHAT, request, at=1)
        self.assertIn(request, self.started("independent-reviewer"))
        reader = self.started("explorer", agent=AGENT[:-1] + "8")
        self.assertNotIn("REQUEST-MARK", reader)
        self.assertIn("Promise.all", reader)
        self.assertIn("`exec`", reader)

    def test_research_alerts_reach_both_hosts_before_repository_data(self):
        for role in ("Explore", "vibecode-bestway:web-researcher", "explorer", "web-researcher"):
            with self.subTest(role=role):
                if role in ("explorer", "web-researcher"):
                    said = self.started(role)
                else:
                    proc = self.run_hook("subagent-brief", {"session_id": "s1", "agent_id": "a1",
                                                           "hook_event_name": "SubagentStart",
                                                           "agent_type": role})
                    self.assertEqual(0, proc.returncode, proc.stderr)
                    said = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
                guidance = " ".join(said.partition(hookio.PROVENANCE)[0].lower().split())
                if role in ("explorer", "Explore"):
                    self.assertIn("readers do not delegate", guidance)
                    self.assertIn("bulk reads", guidance)
                    self.assertNotIn("cannot answer by reading", guidance)
                self.assertIn("one concise conclusion with links or file locations and limits", guidance)
                self.assertIn("flag blockers or facts that change the decision as soon as possible", guidance)


class TestClaudeCodeKeepsItsOwnTools(AgentCase):
    def test_claude_codes_agent_brief_opens_with_its_own_roles_and_git_rules(self):
        proc = self.run_hook("subagent-brief", {"session_id": "s1", "hook_event_name": "SubagentStart",
                                                "agent_id": "a1", "agent_type": "Explore"})
        said = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        delegation, git_line = said.splitlines()[:2]
        for term in ("vibecode-bestway:implementer", "Explore"):
            self.assertIn(term, delegation)
        for term in ("spawn_agent", "fork_turns", "`explorer`"):
            self.assertNotIn(term, delegation)
        self.assertEqual(git_line,
            "Run git as one plain command alone on its line, `git …` in your "
            "tree: never after `cd … &&` or `;`, inside `$(…)`, a pipe or a loop, which Claude Code "
            "refuses an isolated agent.")

    def test_claude_codes_spawn_of_a_plugin_role_is_not_refused(self):
        """Claude Code's `Agent` has no `fork_turns`: its spawn of a role goes as it did."""
        proc = self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                          "tool_name": "Agent",
                                          "tool_input": {"subagent_type": "vibecode-bestway:independent-reviewer",
                                                         "description": "review", "prompt": "the task"}})
        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)

    def test_claude_codes_subagent_start_makes_no_tree(self):
        """Claude Code makes an isolated agent's tree itself, through WorktreeCreate."""
        self.gate("subagent-brief", {"session_id": "s1", "hook_event_name": "SubagentStart",
                                     "agent_id": "a1", "agent_type": "vibecode-bestway:implementer"})
        self.assertEqual([], self.trees())

    def test_an_identity_is_composed_from_the_chat_on_claude_code(self):
        event = hookio.HookEvent({"session_id": "s1", "agent_id": "a1", "cwd": str(self.repo)})
        self.assertEqual(hookio.compose_session_id("s1", str(self.repo)), event.session_id)
