"""A chat is live in a repository while its project is there or an agent of it runs there (card 0231).

What happened: a chat of claude-bestpractice ran commands with its shell in fuddy on 06.12; its hooks
registered it in fuddy's Tier B, and its live CLI kept that record live there: on 07.12 at 04:36 мск
fuddy's merge of #1364 told the chat its baseline was behind. The founder: «это баг такого не должно
быть таам свой репозиторий же и вообще что за привязка зачем она».

The rule (decision 0199): a record in repository X is live only while the chat's project, the cwd
of Claude Code's registry entry for it (the entry of its live CLI, else the newest one), is in X,
compared by git common dir, or an agent of the chat Claude Code has not marked finished has its
tree (meta.json worktreePath) in X. Where no registry entry names a project in a repository, the
record is judged as before. No transcript is read.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from helpers import RepoCase, git, make_repo, session_record_for, sid

from claude_bestpractice import board, claude_process, inbox, plan, sessions
from claude_bestpractice.gitctx import resolve

# What fuddy's merge of #1364 sent the chat (`pullrequest.complete`).
MERGED = ("feat/photo-fallback was merged. Your baseline is behind — take the base branch in "
          "before you finish, or your diff is measured from the wrong commit.")


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "a CLI's start is read through /proc")
class ProjectCase(RepoCase):
    """Two repositories on one machine: `self.repo` (fuddy), where the chat ran commands, and
    `self.own` (claude-bestpractice), its own. Claude Code's registry and agent metas are written
    as it writes them, under a config dir of the test's."""

    def setUp(self) -> None:
        super().setUp()
        self.own = make_repo(self.tmp, "own", relax_git_policy=True)
        self.config = self.tmp / "config"
        patched = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config)})
        patched.start()
        self.addCleanup(patched.stop)
        self.chat = str(uuid.uuid4())

    def lists(self, project: Path, pid: int | None = None, start: str | None = None,
              updated: float | None = None) -> None:
        """A registry entry for the chat: its CLI `pid` (this process by default) in `project`."""
        pid = pid or os.getpid()
        registry = claude_process.registry_dir()
        registry.mkdir(parents=True, exist_ok=True)
        (registry / f"{pid}.json").write_text(json.dumps({
            "pid": pid, "sessionId": self.chat, "cwd": str(project),
            "procStart": claude_process.start_time(pid) if start is None else start,
            "pidDomain": claude_process.pid_domain(), "kind": "interactive", "entrypoint": "cli",
            "version": "2.1.337", "updatedAt": int((updated or time.time()) * 1000),
        }), encoding="utf-8")

    def agent_of_it(self, tree: Path | None, finished: bool) -> None:
        """An agent of the chat, its meta as Claude Code writes it: `worktreePath` when isolated."""
        folder = self.config / "projects" / "-some-project" / self.chat / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        meta: dict = {"agentType": "bestpractice:implementer", "isBuiltIn": False,
                      "spawnDepth": 1, "requestShape": "background"}
        if tree is not None:
            meta.update(worktreePath=str(tree), spawnedWithWorktree=True)
        if finished:
            meta["finished"] = True
        (folder / f"agent-a{uuid.uuid4().hex[:16]}.meta.json").write_text(
            json.dumps(meta), encoding="utf-8")

    def registered_in(self, tree: Path, trust: str = sessions.PID_TRUST_OWNER
                      ) -> sessions.SessionRecord:
        """The chat's record in `tree`, as a hook of the chat acting there writes it."""
        ctx = resolve(tree)
        rec = session_record_for(ctx, sid(tree, self.chat))
        rec.pid_trust = trust
        sessions.register(ctx, rec)
        return sessions.get(ctx, sid(tree, self.chat))

    def live(self) -> list[str]:
        return [rec.session_id for rec in sessions.live_sessions(self.ctx())]

    def reaped_by_a_start_here(self) -> list[str]:
        return [rec.session_id for rec in
                sessions.reap(self.ctx(), exclude=sid(self.repo, "a-sibling-starting"))]

    def outside_the_clone(self, name: str) -> Path:
        """A worktree of `self.repo` beside the clone, as claude-bestpractice-wt-* are."""
        target = self.tmp / "elsewhere" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        git(["worktree", "add", "-q", "-b", name, str(target)], self.repo)
        return target

    def a_dead_pid(self) -> int:
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        return proc.pid


class TestTheIncident(ProjectCase):
    """The chat's project is its own repository; a hook of it registered it here."""
    # About the gate's process and the CLI above it: spawned as Claude Code spawns it (card 0160).
    hooks_spawned = True

    def went_home(self) -> sessions.SessionRecord:
        self.lists(self.own)
        return self.registered_in(self.repo)

    def test_it_is_not_live_here(self):
        rec = self.went_home()
        self.assertNotIn(rec.session_id, self.live())
        self.assertFalse(sessions.is_live(self.ctx(), rec))

    def test_it_is_not_on_the_board_here(self):
        self.went_home()
        self.assertIn("no other session", board.glance(self.ctx(), "somebody-else")["line"])
        self.assertEqual("", board.roster(self.ctx(), "somebody-else"))

    def test_a_merge_here_sends_it_nothing(self):
        rec = self.went_home()
        self.assertEqual(0, inbox.broadcast(self.ctx(), sid(self.repo, "merger"), MERGED))
        self.assertEqual([], inbox.pending(self.ctx(), rec.session_id))

    def test_it_is_reaped_like_a_dead_one_with_its_baseline_kept(self):
        rec = self.went_home()
        self.assertEqual([rec.session_id], self.reaped_by_a_start_here())
        self.assertIsNone(sessions.get(self.ctx(), rec.session_id))
        self.assertEqual(rec.baseline_commit,
                         sessions.reaped_memory(self.ctx(), rec.session_id).get("baseline_commit"))

    def test_acting_here_again_it_gets_back_its_baseline_and_its_card(self):
        rec = self.went_home()
        card = self.claim_a_task(self.chat, "work.py")
        self.write("work.py", "print('written here')\n")
        self.commit("its work here")
        self.reaped_by_a_start_here()
        back = sessions.adopt(self.ctx(), rec.session_id)
        self.assertEqual(rec.baseline_commit, back.baseline_commit)
        owners = {task.id: task.owner for task in plan.load_all(self.ctx(), plan.DOING)}
        self.assertEqual(rec.session_id, owners.get(card.id))

    def test_a_session_starting_here_is_alone(self):
        """Through the hooks: the chat's pre-tool here registers it, another session starts here."""
        self.lists(self.own)
        self.run_hook("pre-tool", {
            "session_id": self.chat, "hook_event_name": "PreToolUse", "tool_name": "Read",
            "tool_input": {"file_path": str(self.repo / "README.md")},
        }, env={**os.environ, "CLAUDE_PID": str(os.getpid())})
        rec = sessions.get(self.ctx(), sid(self.repo, self.chat))
        self.assertIsNotNone(rec, "the fixture: the chat's hook here registers it here")
        proc = self.run_hook("session-start", {
            "session_id": f"sibling-{uuid.uuid4().hex[:8]}", "hook_event_name": "SessionStart",
            "source": "startup",
        })
        said = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("OTHER LIVE SESSIONS: none", said)
        self.assertIsNone(sessions.get(self.ctx(), rec.session_id), "reaped by that start")


class TestTheChatsProjectIsItsLiveCli(ProjectCase):
    """The registry keeps entries of CLIs that are gone; the live CLI's entry decides."""

    def test_a_dead_entry_here_and_the_live_one_elsewhere(self):
        self.lists(self.own, updated=time.time() - 3600)
        self.lists(self.repo, pid=self.a_dead_pid(), start="12345", updated=time.time())
        rec = self.registered_in(self.repo, trust=sessions.PID_TRUST_PARENT)
        self.assertNotIn(rec.session_id, self.live())

    def test_with_no_live_entry_the_newest_decides(self):
        self.lists(self.repo, pid=self.a_dead_pid(), start="12345", updated=time.time() - 3600)
        self.lists(self.own, pid=self.a_dead_pid(), start="12346", updated=time.time())
        rec = self.registered_in(self.repo, trust=sessions.PID_TRUST_PARENT)
        self.assertNotIn(rec.session_id, self.live())


class TestAnAgentElsewhereOrFinishedKeepsItNoLonger(ProjectCase):

    def test_a_finished_agent_here_keeps_it_no_longer(self):
        self.lists(self.own)
        self.agent_of_it(self.add_worktree("agent-tree"), finished=True)
        rec = self.registered_in(self.repo)
        self.assertNotIn(rec.session_id, self.live())

    def test_an_unfinished_agent_in_its_own_repository_keeps_it_not_here(self):
        self.lists(self.own)
        self.agent_of_it(self.own, finished=False)
        self.agent_of_it(None, finished=False)
        rec = self.registered_in(self.repo)
        self.assertNotIn(rec.session_id, self.live())


if __name__ == "__main__":
    unittest.main()
