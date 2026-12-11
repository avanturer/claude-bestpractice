"""Decision 0142: a gate refuses only where it was measured to be right.

From the main checkout's `-C`, a tree added, locked or pruned and a fetch change no tree that
exists. Another tree is somebody's only while a CLI still runs that somebody's conversation, by
Claude Code's own registry. And what the deleted gates left on disk is taken away (repair 0064).
"""

from __future__ import annotations

import json
import os

from helpers import RepoCase, session_record_for

from claude_bestpractice import claude_process, hostos, migrate, sessions, store
from claude_bestpractice.gitctx import resolve


class IsolatedCase(RepoCase):
    # The rules under test are gated on `require_worktree`, so this keeps it on.
    # About the gate's process and the CLI above it: spawned as Claude Code spawns it (card 0160).
    hooks_spawned = True
    relax_git_policy = False

    def setUp(self) -> None:
        super().setUp()
        self.write("seed.py", "x = 0\n")
        self.commit("seed a history")
        self.mine = self.add_worktree("repo-mine")

    def bash(self, command: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}}, cwd=self.mine)


class TestFromTheMainCheckout(IsolatedCase):
    def test_a_tree_added_locked_or_pruned_and_a_fetch_are_no_act_on_it(self):
        """Measured: `git -C fuddy fetch -q origin main && git -C fuddy worktree add -q
        ../fuddy-articles-launch -b docs/articles-launch origin/main` was refused as an act on
        the main checkout, 22 times in a month."""
        for command in (
            f"git -C {self.repo} fetch -q origin main && git -C {self.repo} worktree add -q "
            f"{self.repo.parent / 'repo-next'} -b feat/next",
            f"git -C {self.repo} worktree lock {self.mine} && git -C {self.repo} worktree unlock {self.mine}",
            f"git -C {self.repo} worktree prune",
        ):
            with self.subTest(command=command):
                proc = self.bash(command)
                self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))

    def test_a_reset_there_is_still_refused(self):
        proc = self.bash(f"git -C {self.repo} worktree add -q ../x && git -C {self.repo} reset --hard")
        self.assertEqual("deny", self.hook_decision(proc))


class TestAnotherTree(IsolatedCase):
    """Its record live by its heartbeat and its pid, but no CLI of Claude Code's runs its
    conversation: a chat's own tree after a restart was refused to it as another session's."""

    def setUp(self) -> None:
        super().setUp()
        self.theirs = self.add_worktree("repo-theirs")
        record = session_record_for(resolve(self.theirs), "B", os.getpid())
        record.pid_trust = sessions.PID_TRUST_OWNER
        sessions.register(self.ctx(), record)
        registry = claude_process.registry_dir()
        if not registry.is_dir():
            registry.mkdir(parents=True)
            self.addCleanup(hostos.remove_tree, registry)

    def write_there(self, rel: str = "app.py"):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.theirs / rel), "content": "x = 1\n"}}, cwd=self.mine)

    def test_a_tree_no_cli_works_in_is_nobodys(self):
        proc = self.write_there()
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))

    def test_a_tree_a_cli_works_in_is_still_refused(self):
        entry = claude_process.registry_dir() / f"{os.getpid()}.json"
        entry.write_text(json.dumps({"pid": os.getpid(), "sessionId": "B",
                                     "procStart": claude_process.start_time(os.getpid())}),
                         encoding="utf-8")
        self.addCleanup(entry.unlink)
        proc = self.write_there()
        self.assertEqual("deny", self.hook_decision(proc))


class TestWhatTheCutGatesLeft(RepoCase):
    def test_their_records_and_their_keys_go(self):
        loaded = store.tier_b(self.ctx(), "rules-in-context")
        loaded.mkdir(parents=True, exist_ok=True)
        (loaded / "h1.json").write_text("{}", encoding="utf-8")
        self.configure(route_search=False, subagent_fanout=2, lint_on_edit=False)
        said = migrate._let_go_of_the_cut_gates(self.ctx())
        self.assertFalse(loaded.exists())
        kept = json.loads(config_text(self.ctx()))
        # The founder's committed file is not rewritten: their keys are read past in silence.
        self.assertEqual((False, 2), (kept["route_search"], kept["subagent_fanout"]))
        self.assertFalse(kept["lint_on_edit"])
        self.assertIn("scoped rules", said)
        from claude_bestpractice import config
        self.assertEqual([], config.load_checked(self.ctx())[1])
        self.assertEqual("", migrate._let_go_of_the_cut_gates(self.ctx()), "it runs once")


def config_text(ctx) -> str:
    from claude_bestpractice import config

    return config.config_path(ctx).read_text(encoding="utf-8")
