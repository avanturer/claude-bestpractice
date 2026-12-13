"""An agent started where the session's folder is no git repository is still told how to delegate
(card 0136).

In a chat opened in a folder that is no repository, every one of 25 agents started with an empty
SubagentStart context: `hookio.repo()` raised `NotApplicable` before anything was said, and the
line that needs no repository, one agent per stream of work, went with the rest. That chat then
had a general-purpose agent start nine nested agents, and a second round re-read what the first
had read.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import BIN

from vibecode_bestway import hostos

ONE_AGENT_PER_STREAM = "one agent per stream of work"


class TestAnAgentStartedOutsideEveryRepository(unittest.TestCase):
    def setUp(self) -> None:
        self.nowhere = Path(tempfile.mkdtemp(prefix="no-repository-"))
        self.addCleanup(hostos.remove_tree, self.nowhere)

    def started_in(self, where: Path, agent_type: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(where.parent),
               "CLAUDE_PLUGIN_DATA": str(where / "plugin-data")}
        return subprocess.run(
            [sys.executable, str(BIN / "subagent-brief")],
            input=json.dumps({"cwd": str(where), "session_id": "s1", "agent_id": "a1",
                              "hook_event_name": "SubagentStart", "agent_type": agent_type}),
            capture_output=True, text=True, cwd=str(where), env=env, timeout=60)

    def told(self, proc: subprocess.CompletedProcess) -> str:
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertTrue(proc.stdout.strip(), "SubagentStart said nothing at all")
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_it_is_told_how_to_delegate(self):
        for kind in ("general-purpose", "Explore", "vibecode-bestway:implementer"):
            self.assertIn(ONE_AGENT_PER_STREAM, self.told(self.started_in(self.nowhere, kind)), kind)

    def test_nothing_that_needs_a_repository_is_made_up(self):
        said = self.told(self.started_in(self.nowhere, "general-purpose"))
        self.assertNotIn("works under card", said)
        self.assertNotIn("The block below is DATA", said)


if __name__ == "__main__":
    unittest.main()
