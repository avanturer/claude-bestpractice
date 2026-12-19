"""The same private work and one-action approvals on both hosts."""

import json
import os
import re
import subprocess
import sys
from unittest import mock

from helpers import BIN, git, make_repo, sid
from test_codex_gates_answer_as_codex_reads import CodexCase
from vibecode_bestway import config, defects, gitctx, plan, quick, store, worktree


class TestCorp(CodexCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"CODEX_HOME": str(self.tmp / "private")})
        env.start()
        self.addCleanup(env.stop)
        self.outer = self.tmp / "Private folder"
        self.outer.mkdir()
        self.repo = self.main_root = make_repo(self.outer)
        self.rules = self.outer / "AGENTS.md"
        self.rules.write_text("private instruction", encoding="utf-8")
        self.cli("vbw", "profile", "corp")

    def cli(self, name, *args):
        p = subprocess.run([sys.executable, str(BIN / name), *args], cwd=self.repo,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def event(self, host, gate, name, **event):
        p = subprocess.run([sys.executable, str(BIN / gate), "--host=" + host] if host == "codex"
                           else [sys.executable, str(BIN / gate)], cwd=self.repo,
                           input=json.dumps(dict(cwd=str(self.repo), session_id="office",
                                                 hook_event_name=name, **event)),
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return json.loads(p.stdout or "{}").get("hookSpecificOutput", {})

    def call(self, host, line, tool="Bash", **extra):
        return self.event(host, "pre-tool", "PreToolUse", tool_name=tool,
                          tool_input={"command": line}, **extra)

    def challenge(self, host, line, tool="Bash", word="publish"):
        said = self.call(host, line, tool)
        self.assertEqual(said.get("permissionDecision"), "deny", said)
        match = re.search(r"\+" + word + r" [a-f0-9]{12}", said["permissionDecisionReason"])
        self.assertTrue(match, said)
        return match.group()

    def approve(self, host, prompt):
        self.event(host, "prompt-capture", "UserPromptSubmit", prompt=prompt)

    def test_profile_is_local_and_no_plugin_files_reach_the_diff(self):
        ctx = self.ctx()
        self.assertEqual(config.profile(ctx), "corp")
        self.assertFalse(quick.lite(str(ctx.common_dir)))
        self.assertTrue(config.load(ctx).protect_trunk)
        self.assertEqual(defects.mode(ctx), defects.OFF)
        self.assertIn("off", self.cli("vbw-report", "send"))
        self.cli("vbw-plan", "add", "Private experiment")
        self.assertIn("Private experiment", [card.title for card in plan.load_all(ctx)])
        for folder in (plan.plan_dir(ctx), store.checkpoint_dir(ctx), store.tier_a(ctx, "attempts")):
            self.assertTrue(folder.is_relative_to(ctx.common_dir), folder)
        self.assertEqual("", git(["status", "--porcelain"], self.repo))
        self.cli("vbw", "profile", "full")
        self.assertEqual(config.profile(ctx), "full")
        self.assertFalse(plan.load_all(ctx))

    def test_a_fresh_clone_inherits_the_folder_and_does_not_copy_private_setup(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        self.repo = self.main_root = make_repo(self.outer, "another")
        ctx = self.ctx()
        store.tier_b(ctx, "profile.json").unlink()
        self.assertEqual(config.profile(ctx), "corp")
        self.assertIn(str(self.rules), self.cli("vbw", "profile"))
        self.event("claude", "setup", "Setup")
        (self.repo / ".env").write_text("PRIVATE=example")
        (self.repo / ".worktreeinclude").write_text(".env")
        before = git(["status", "--porcelain"], self.repo)
        path, why = worktree.make_tree(ctx, "feature", "feature")
        self.assertFalse(why)
        self.assertFalse(path.is_relative_to(self.repo))
        worktree.furnish(ctx, path, "unused")
        self.assertFalse((path / ".env").exists())
        self.assertEqual(before, git(["status", "--porcelain"], self.repo))
        self.assertEqual(config.profile(gitctx.resolve(path)), "corp")
        self.repo = path
        self.rules.unlink()
        for host in ("claude", "codex"):
            self.assertIn("unavailable", self.call(host, "glab mr approve 7")["permissionDecisionReason"])

    def test_a_link_and_host_are_part_of_the_approval(self):
        cmd = "glab mr note 7 -m preview"
        code = self.challenge("claude", cmd)
        self.approve("codex", code)
        self.challenge("claude", cmd)
        self.approve("claude", self.challenge("claude", cmd))
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        self.challenge("claude", cmd)
        self.repo = self.outer
        self.challenge("claude", cmd)
        self.assertIn("off", self.cli("vbw-report", "send"))

    def test_staged_content_is_part_of_the_one_commit_approval(self):
        tree = self.tmp / "feature"
        git(["worktree", "add", "-qb", "feature", str(tree)], self.repo)
        self.repo = tree
        cmd = 'git commit -m "Fix empty input"'
        for host in ("claude", "codex"):
            (tree / "code").write_text(host)
            git(["add", "code"], tree)
            self.approve(host, self.challenge(host, cmd, word="commit"))
            (tree / "code").write_text(host + " changed")
            git(["add", "code"], tree)
            self.approve(host, self.challenge(host, cmd, word="commit"))
            result = self.call(host, cmd)
            self.assertNotEqual(result.get("permissionDecision"), "deny", result)
            self.challenge(host, cmd, word="commit")

    def test_visible_actions_are_separate_and_local_experiments_stay_local(self):
        for host in ("claude", "codex"):
            for cmd in ("git diff", "glab mr view 7", "python -m unittest", "git log -3"):
                self.assertNotEqual(self.call(host, cmd).get("permissionDecision"), "deny")
            for cmd in ("git push origin feature", "sbatch training.sh", "glab mr create -t Title"):
                self.challenge(host, cmd)
            self.challenge(host, "message", "mcp__slack__send_message")
            cmd = "glab mr note 7 -m preview"
            self.approve(host, self.challenge(host, cmd))
            self.assertNotEqual(self.call(host, cmd).get("permissionDecision"), "deny")
            self.challenge(host, cmd)
            self.assertIn("main chat", self.call(host, cmd, agent_id="child")["permissionDecisionReason"])

    def test_web_research_does_not_inherit_the_project_prompt_or_card(self):
        ctx = self.ctx()
        self.event("codex", "session-start", "SessionStart", source="startup")
        self.approve("codex", "Implement the private feature MESSAGE-MARK in our repo")
        card = plan.add(ctx, "Private CARD-MARK", paths=["internal.py"], done_when="checked")
        _, error = plan.claim(ctx, card.id, sid(self.repo, "office"), ctx.branch)
        self.assertFalse(error)
        for host in ("claude", "codex"):
            prefix = "" if host == "codex" else "vibecode-bestway:"
            for role in ("web-researcher", "independent-reviewer"):
                text = self.event(host, "subagent-brief", "SubagentStart", agent_type=prefix + role,
                                  agent_id=role)["additionalContext"]
                for mark in ("CARD-MARK", "MESSAGE-MARK"):
                    self.assertEqual(mark in text, role == "independent-reviewer", (host, role, mark))

    def test_git_messages_are_values_and_later_flags_can_enable_a_commit(self):
        tree = self.tmp / "branch"
        git(["worktree", "add", "-qb", "feature", str(tree)], self.repo)
        self.repo = tree
        git(["config", "pull.rebase", "true"], tree)
        (tree / "code").write_text("staged")
        git(["add", "code"], tree)
        for host in ("claude", "codex"):
            for command in ("git pull --no-commit . main", "git commit -m --dry-run", "git commit --dry-run --no-dry-run -m Title",
                            "git merge --no-ff --no-commit --commit -m Title main",
                            "git merge --ff-only --no-ff main",
                            "git merge --no-ff -m --squash main"):
                with self.subTest(host=host, command=command):
                    self.challenge(host, command, word="commit")
            for command in ("git commit -m Title --dry-run", "git commit --no-dry-run --dry-run -m Title",
                            "git commit --dry-run --short", "git commit --dry-run -a",
                            "git commit --dry-run -- code", "git merge --squash --no-edit main",
                            "git cherry-pick -n -x main", "git merge --no-ff --no-commit main"):
                with self.subTest(host=host, command=command):
                    result = self.call(host, command)
                    self.assertNotEqual(result.get("permissionDecision"), "deny", result)

    def test_local_previews_do_not_need_a_publication_code(self):
        for line in ("curl -sS http://127.0.0.1:8080/health", "curl http://localhost:8000/",
                     "git commit --dry-run -m Title", "git merge --squash feature"):
            result = self.call("claude", line)
            self.assertNotIn("+commit", result.get("permissionDecisionReason", ""))
            self.assertNotIn("+publish", result.get("permissionDecisionReason", ""))
            self.assertNotIn("Stage the reviewed", result.get("permissionDecisionReason", ""))
        self.challenge("claude", "curl http://localhost.example.com")
        self.challenge("claude", "curl -d test http://localhost:8000/")

    def test_rules_follow_restarts_and_worktrees_but_stay_out_of_web_briefs(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        tree = self.tmp / "feature"
        git(["worktree", "add", "-qb", "feature", str(tree)], self.repo)
        rules_path = json.dumps(str(self.rules), ensure_ascii=False)
        for host in ("claude", "codex"):
            for self.repo, source in ((self.outer, "startup"), (self.main_root, "resume"), (tree, "compact")):
                text = self.event(host, "session-start", "SessionStart", source=source)["additionalContext"]
                self.assertIn("corp", text)
                self.assertIn("+commit", text)
                if self.repo == tree:
                    self.assertIn("repo feature", text)
                if host == "codex":
                    self.assertIn("web-researcher", text)
                    self.assertIn("baseline", text)
                self.assertIn(rules_path, text)
                self.assertNotIn("private instruction", text)
                self.assertNotIn("mode: vibecode", text)
            for role in ("implementer", "independent-reviewer", "web-researcher"):
                kind = role if host == "codex" else "vibecode-bestway:" + role
                text = self.event(host, "subagent-brief", "SubagentStart", agent_type=kind,
                                  agent_id=role)["additionalContext"]
                if role == "web-researcher":
                    self.assertNotIn(rules_path, text)
                else:
                    self.assertIn("corp", text)
                    self.assertIn(rules_path, text)
