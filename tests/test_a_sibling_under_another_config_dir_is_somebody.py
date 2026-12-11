"""Card 0050: a sibling session started under another `CLAUDE_CONFIG_DIR` is somebody.

Claude Code lists each running CLI in `<config dir>/sessions/<pid>.json`, under the config dir that
CLI runs with. Another tree is somebody's only while a CLI still runs that somebody's conversation
(decision 0145), and the gate asked only the registry of the config dir its own hook runs with: a
sibling started as `CLAUDE_CONFIG_DIR=~/.claude-x claude` was found in none, its tree read as
nobody's, and this session's write into it was let through. The same sibling's tree under the
gate's own config dir is refused (`test_a_gate_refuses_only_what_it_rightly_refuses`).
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from test_a_gate_refuses_only_what_it_rightly_refuses import IsolatedCase

from claude_bestpractice import claude_process


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "processes are read through /proc")
class TestASiblingUnderAnotherConfigDir(IsolatedCase):
    """`IsolatedCase` keeps `require_worktree` on, which the rules about another session's tree
    are gated on, and gives this session its tree, `self.mine`."""
    # About the gate's process and the CLI above it: spawned as Claude Code spawns it (card 0160).
    hooks_spawned = True

    def setUp(self) -> None:
        super().setUp()
        self.theirs = self.add_worktree("repo-theirs")
        # This session's Claude Code keeps a registry, as every current one does.
        self.own = self.tmp / "claude-own"
        (self.own / "sessions").mkdir(parents=True)
        self.other = self.tmp / "claude-x"

    def lists(self, conversation: str | None) -> None:
        """The sibling's Claude Code lists its CLI under `conversation` in its own config dir, or
        no longer lists it (None). The CLI is this test's process, above every hook it starts."""
        pid = os.getpid()
        entry = self.other / "sessions" / f"{pid}.json"
        entry.parent.mkdir(parents=True, exist_ok=True)
        if conversation is None:
            entry.unlink()
            return
        entry.write_text(json.dumps({
            "pid": pid, "sessionId": conversation, "kind": "interactive",
            "procStart": claude_process.start_time(pid),
            "pidDomain": claude_process.pid_domain()}), encoding="utf-8")

    def sibling_starts(self) -> None:
        proc = self.run_hook(
            "session-start",
            {"session_id": "B", "hook_event_name": "SessionStart", "source": "startup"},
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(self.other), "CLAUDE_PID": str(os.getpid())},
            cwd=self.theirs)
        self.assertEqual(0, proc.returncode, proc.stderr)

    def write_there(self):
        return self.run_hook(
            "pre-tool",
            {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
             "tool_input": {"file_path": str(self.theirs / "app.py"), "content": "x = 1\n"}},
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(self.own)}, cwd=self.mine)

    def test_its_tree_is_refused_while_its_cli_runs_its_conversation(self):
        self.lists("B")
        self.sibling_starts()
        proc = self.write_there()
        self.assertEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        self.assertIn("another session's worktree", self.hook_reason(proc))
        # And nobody's once that CLI runs another conversation (`/clear`), or is listed no more.
        self.lists("C")
        proc = self.write_there()
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        self.lists(None)
        proc = self.write_there()
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))


if __name__ == "__main__":
    unittest.main()
