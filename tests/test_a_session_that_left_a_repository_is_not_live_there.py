"""A chat that left a repository stops counting as live there (card 0231).

What happened: a chat of claude-bestpractice ran commands with its shell in fuddy on 06.12 (`cd`,
`claude-bp set`); its hooks registered it in fuddy's Tier B, and it went back to its own
repository. The record stood live in fuddy for as long as the chat's CLI ran, the pid proving it
alive: on 07.12 at 04:36 мск fuddy's merge of #1364 told the chat "feat/photo-fallback was merged.
Your baseline is behind". The founder: «это баг такого не должно быть там свой репозиторий же и
вообще что за привязка зачем она».

What Claude Code records of where a chat is, measured on 2.1.337 on 07.12:
- every transcript line carries `cwd`, the shell's directory as the line was written. A `cd` in a
  Bash call moves it from the next line on (a headless run: `cd b`, and the next line said b), and
  so does EnterWorktree. It is the `cwd` every hook of the chat is handed, which only the chat's
  own hooks ever see;
- the registry entry `<config>/sessions/<pid>.json` carries `cwd` too: the chat's project. It moves
  with EnterWorktree (the same run's entry went to the tree, `updatedAt` with it, and so did
  `/proc/<pid>/cwd`) and never with a `cd` (after `cd b` both still said a);
- each agent of the chat has its own transcript, `<chat>/subagents/agent-<id>.jsonl`, its lines'
  `cwd` its own shell's, and beside it `agent-<id>.meta.json`, which says `"finished": true` once
  the agent is done (60 of the chat's 62 agents said it on 07.12; the two that did not were
  running). An agent starts with its shell where the chat's was: the one running at 04:36 мск had
  been launched at 04:04 мск, while the chat's shell was in fuddy, and its shell was still there.

The rule held here: a record in a repository is not live there once the newest transcript line
naming a directory in a repository names one outside that repository's clone (its main checkout
and every tree git lists for it), no agent of the chat still running has its shell in the clone,
and the chat's project is not in the clone either. Reaped then like a dead one. `test_a_session_still_in_a_repository_stays_live_there.py` holds what stays.
"""

from __future__ import annotations

import json
import os
import re
import time
import unittest
import uuid
from pathlib import Path, PureWindowsPath
from unittest import mock

from helpers import RepoCase, make_repo, session_record_for, sid, stamped

from claude_bestpractice import board, claude_process, hostos, inbox, sessions
from claude_bestpractice.gitctx import resolve

# What fuddy's merge of #1364 sent the chat (`pullrequest.complete`).
MERGED = ("feat/photo-fallback was merged. Your baseline is behind — take the base branch in "
          "before you finish, or your diff is measured from the wrong commit.")


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "a CLI's start is read through /proc")
class ElsewhereCase(RepoCase):
    """Two repositories on one machine: `self.repo`, where the chat ran commands (fuddy), and
    `self.own`, its own (claude-bestpractice). What Claude Code keeps of the chat is written as it
    writes it, under a config dir of the test's: the registry entry of its CLI, this test process
    (`lists`), and its transcript, filed under the folder it started in (`says`)."""

    def setUp(self) -> None:
        super().setUp()
        self.own = make_repo(self.tmp, "own", relax_git_policy=True)
        self.config = self.tmp / "config"
        patched = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config)})
        patched.start()
        self.addCleanup(patched.stop)
        self.chat = str(uuid.uuid4())
        folder = re.sub(r"[^A-Za-z0-9]", "-", self.own.as_posix())
        self.transcript = self.config / "projects" / folder / f"{self.chat}.jsonl"
        self.transcript.parent.mkdir(parents=True)
        self.transcript.touch()

    def lists(self, project: Path) -> None:
        """The registry entry of the chat's CLI, this process: this conversation, in `project`."""
        pid = os.getpid()
        registry = claude_process.registry_dir()
        registry.mkdir(parents=True, exist_ok=True)
        (registry / f"{pid}.json").write_text(json.dumps({
            "pid": pid, "sessionId": self.chat, "cwd": str(project),
            "procStart": claude_process.start_time(pid), "pidDomain": claude_process.pid_domain(),
            "kind": "interactive", "entrypoint": "cli", "version": "2.1.337",
        }), encoding="utf-8")

    def says(self, where: Path, at: float) -> None:
        """One more transcript line, written with the chat's shell in `where` at `at`: a call of the
        chat's that its shell runs there. A delivery of events to the chat is no act of it (the
        final review of card 0231), so it says nothing of where the chat works."""
        line = {"parentUuid": None, "isSidechain": False, "type": "assistant",
                "message": {"role": "assistant", "content": [
                    {"type": "tool_use", "id": f"toolu_{uuid.uuid4().hex[:12]}", "name": "Bash",
                     "input": {"command": "git status"}}]},
                "uuid": str(uuid.uuid4()), "timestamp": stamped(at), "userType": "external",
                "entrypoint": "cli", "cwd": str(where), "sessionId": self.chat,
                "version": "2.1.337", "gitBranch": "main"}
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, separators=(",", ":")) + "\n")

    def agent_of_it(self, where: Path, at: float, finished: bool) -> None:
        """An agent of the chat, its shell in `where` at `at`; `finished` as Claude Code marks it."""
        agent = f"a{uuid.uuid4().hex[:16]}"
        folder = self.transcript.parent / self.chat / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        meta = {"agentType": "general-purpose", "isBuiltIn": True, "description": "an agent",
                "spawnDepth": 1, "requestShape": "background", "requestNonInteractive": True}
        if finished:
            meta["finished"] = True
        (folder / f"agent-{agent}.meta.json").write_text(json.dumps(meta), encoding="utf-8")
        line = {"parentUuid": None, "isSidechain": True, "agentId": agent, "type": "attachment",
                "attachment": {"type": "poll_events", "deliveredVia": "poll_tool",
                               "envelopes": [], "kinds": []},
                "uuid": str(uuid.uuid4()), "timestamp": stamped(at), "userType": "external",
                "entrypoint": "cli", "cwd": str(where), "sessionId": self.chat,
                "version": "2.1.337", "gitBranch": "main"}
        (folder / f"agent-{agent}.jsonl").write_text(
            json.dumps(line, separators=(",", ":")) + "\n", encoding="utf-8")

    def registered_in(self, tree: Path) -> sessions.SessionRecord:
        """The chat's record in `tree`, as a hook of the chat acting there writes it: under its
        (chat, tree) id, its pid the CLI's."""
        ctx = resolve(tree)
        sessions.register(ctx, session_record_for(ctx, sid(tree, self.chat)))
        return sessions.get(ctx, sid(tree, self.chat))

    def live(self, tree: Path | None = None) -> list[str]:
        return [rec.session_id for rec in sessions.live_sessions(resolve(tree or self.repo))]

    def reaped_by_a_start_here(self) -> list[str]:
        """What a session starting in this repository reaps (`session-start`)."""
        return [rec.session_id for rec in
                sessions.reap(self.ctx(), exclude=sid(self.repo, "a-sibling-starting"))]


class TestAChatThatWentBackToItsOwnRepositoryIsNotLiveWhereItLeft(ElsewhereCase):
    """Criteria 1 to 4: not live, not on the board, told nothing, reaped."""

    def went_back(self) -> sessions.SessionRecord:
        """The incident: the chat's project is its own repository, its shell went into this one, a
        hook of it registered it here, and its shell went back."""
        self.lists(self.own)
        self.says(self.own, time.time() - 120)
        self.says(self.repo, time.time() - 60)
        rec = self.registered_in(self.repo)
        self.assertIn(rec.session_id, self.live(), "while its shell is here it is live here")
        self.says(self.own, rec.heartbeat_at + 1)
        return rec

    def test_it_is_not_live_here(self):
        rec = self.went_back()
        self.assertNotIn(rec.session_id, self.live())
        self.assertFalse(sessions.is_live(self.ctx(), rec))

    def test_it_is_not_on_the_board_here(self):
        self.went_back()
        self.assertIn("no other session", board.glance(self.ctx(), "somebody-else")["line"])
        self.assertEqual("", board.roster(self.ctx(), "somebody-else"))

    def test_a_merge_here_sends_it_nothing(self):
        rec = self.went_back()
        self.assertEqual(0, inbox.broadcast(self.ctx(), sid(self.repo, "merger"), MERGED))
        self.assertEqual([], inbox.pending(self.ctx(), rec.session_id))

    def test_it_is_reaped_like_a_dead_one_with_its_baseline_kept(self):
        rec = self.went_back()
        self.assertEqual([rec.session_id], self.reaped_by_a_start_here())
        self.assertIsNone(sessions.get(self.ctx(), rec.session_id))
        self.assertEqual(rec.baseline_commit,
                         sessions.reaped_memory(self.ctx(), rec.session_id).get("baseline_commit"))

    def test_an_agent_of_it_that_finished_here_keeps_it_no_longer(self):
        """The chat's agent worked here and is done; the chat's shell is home."""
        self.lists(self.own)
        self.says(self.repo, time.time() - 60)
        rec = self.registered_in(self.repo)
        self.agent_of_it(self.repo, rec.heartbeat_at + 0.5, finished=True)
        self.says(self.own, rec.heartbeat_at + 1)
        self.assertNotIn(rec.session_id, self.live())
        self.assertEqual([rec.session_id], self.reaped_by_a_start_here())

    def test_the_transcript_decides_where_the_cli_was_never_named(self):
        """A pid never resolved to the CLI (no /proc, a Claude Code naming none) has no registry
        entry to ask, and its death proves nothing: the transcript still says where the chat is."""
        self.says(self.repo, time.time() - 60)
        rec = self.registered_in(self.repo)
        rec = sessions.amend(self.ctx(), rec.session_id, pid_trust=sessions.PID_TRUST_PARENT)
        self.says(self.own, rec.heartbeat_at + 1)
        self.assertNotIn(rec.session_id, self.live())


class TestTheBoardOfASessionStartingThereLeavesItOut(ElsewhereCase):
    """Criterion 1 through the hooks Claude Code runs: the chat's `pre-tool` here, its shell back
    home, then another session's start here, which reaps and draws the board."""

    def test_a_session_starting_here_is_alone(self):
        self.lists(self.own)
        self.says(self.own, time.time() - 120)
        self.says(self.repo, time.time() - 60)
        self.run_hook("pre-tool", {
            "session_id": self.chat, "hook_event_name": "PreToolUse", "tool_name": "Read",
            "tool_input": {"file_path": str(self.repo / "README.md")},
            "transcript_path": str(self.transcript),
        }, env={**os.environ, "CLAUDE_PID": str(os.getpid())})
        rec = sessions.get(self.ctx(), sid(self.repo, self.chat))
        self.assertIsNotNone(rec, "the fixture: the chat's hook here registers it here")
        self.says(self.own, rec.heartbeat_at + 1)
        proc = self.run_hook("session-start", {
            "session_id": f"sibling-{uuid.uuid4().hex[:8]}", "hook_event_name": "SessionStart",
            "source": "startup",
        })
        said = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("OTHER LIVE SESSIONS: none", said)
        self.assertNotIn(rec.session_id[:8], said)
        self.assertIsNone(sessions.get(self.ctx(), rec.session_id), "reaped by that start")


class TestAPlaceIsComparedAsItsSystemComparesPaths(unittest.TestCase):
    """Criterion 7. Claude Code on Windows writes `C:\\Users\\…` in the transcript and the registry;
    git lists the same tree as `C:/Users/…`, and the drive letter comes in either case."""

    def test_on_windows_either_separator_and_any_case_name_one_place(self):
        root = PureWindowsPath("c:/users/founder/dev/fuddy")
        self.assertTrue(hostos.within(
            PureWindowsPath(r"C:\Users\Founder\dev\fuddy\.claude\worktrees\checkup"), root))
        self.assertTrue(hostos.within(PureWindowsPath(r"C:\Users\Founder\dev\fuddy"), root))

    def test_on_windows_a_neighbour_is_not_inside(self):
        root = PureWindowsPath("C:/Users/founder/dev/fuddy")
        for elsewhere in (r"C:\Users\founder\dev\fuddy-old",
                          r"C:\Users\founder\dev\claude-bestpractice",
                          r"D:\Users\founder\dev\fuddy"):
            self.assertFalse(hostos.within(PureWindowsPath(elsewhere), root), elsewhere)

    def test_names_are_this_systems_paths(self):
        self.assertTrue(hostos.within("/home/founder/dev/fuddy/.claude/worktrees/checkup",
                                      "/home/founder/dev/fuddy"))
        self.assertTrue(hostos.within("/home/founder/dev/fuddy", "/home/founder/dev/fuddy"))
        self.assertFalse(hostos.within("/home/founder/dev/fuddy-old", "/home/founder/dev/fuddy"))


if __name__ == "__main__":
    unittest.main()
