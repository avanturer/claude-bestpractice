"""A gate forked from the test process answers as the same gate spawned (card 0160).

`RepoCase.run_hook` forks rather than starting a new interpreter, to spare the suite the import of
the whole library on every hook. These hold that the gate still sees a process of its own: its pid,
the test process as its parent, the cwd and environment it is given, only stdin, stdout and stderr
open, a library imported afresh, and that its exit status and both outputs come back as
`subprocess.run` returns them.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import forked_hook
from claude_bestpractice import hostos
from helpers import BIN, RepoCase

PROBE = '''
import json, os, sys
sys.path.insert(0, os.environ["PROBE_LIB"])
import claude_bestpractice.hookio as hookio
event = json.load(sys.stdin)
fds = sorted(int(n) for n in os.listdir("/proc/self/fd")) if os.path.isdir("/proc/self/fd") else None
print(json.dumps({"pid": os.getpid(), "ppid": os.getppid(), "cwd": os.getcwd(),
                  "marker": os.environ.get("PROBE_MARKER"), "event": event, "argv0": sys.argv[0],
                  "name": __name__, "mocked": getattr(hookio, "PROBE_MOCKED", None),
                  "fds": fds}))
print("to stderr", file=sys.stderr)
sys.exit(int(event.get("exit", 0)))
'''


@unittest.skipUnless(forked_hook.can_fork(), "no fork here: every gate is spawned")
class TestTheForkedGateIsAProcessOfItsOwn(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="claude-bestpractice-forked-"))
        self.addCleanup(hostos.remove_tree, self.tmp)
        self.script = self.tmp / "probe"
        self.script.write_text(PROBE, encoding="utf-8")
        self.env = {**os.environ, "PROBE_MARKER": "given", "PROBE_LIB": str(BIN.parent / "lib")}

    def both(self, event: dict) -> tuple:
        text = json.dumps(event)
        return (forked_hook.run_gate(self.script, text, self.tmp, env=self.env),
                forked_hook.run_gate(self.script, text, self.tmp, env=self.env, spawn=True))

    def test_its_process_cwd_and_environment_are_a_spawned_ones(self) -> None:
        forked, spawned = self.both({"exit": 0})
        for proc in (forked, spawned):
            said = json.loads(proc.stdout)
            self.assertNotEqual(said["pid"], os.getpid())
            self.assertEqual(said["ppid"], os.getpid())
            self.assertEqual(Path(said["cwd"]).resolve(), self.tmp.resolve())
            self.assertEqual(said["marker"], "given")
            self.assertEqual(said["argv0"], str(self.script))
            self.assertEqual(said["name"], "__main__")
            if said["fds"] is not None:
                self.assertEqual(said["fds"][:3], [0, 1, 2])
        self.assertEqual(json.loads(forked.stdout)["fds"][:3], json.loads(spawned.stdout)["fds"][:3])

    def test_its_status_and_both_outputs_come_back(self) -> None:
        forked, spawned = self.both({"exit": 3})
        self.assertEqual((forked.returncode, forked.stderr), (spawned.returncode, spawned.stderr))
        self.assertEqual((forked.returncode, forked.stderr), (3, "to stderr\n"))

    def test_nothing_the_test_patched_in_the_library_reaches_it(self) -> None:
        import claude_bestpractice.hookio as hookio

        with mock.patch.object(hookio, "PROBE_MOCKED", "patched", create=True):
            forked = forked_hook.run_gate(self.script, "{}", self.tmp, env=self.env)
        self.assertIsNone(json.loads(forked.stdout)["mocked"])

    def test_a_change_to_how_an_interpreter_starts_is_spawned(self) -> None:
        self.assertTrue(forked_hook._startup_changed({**os.environ, "PYTHONIOENCODING": "latin-1"}))
        self.assertFalse(forked_hook._startup_changed({**os.environ, "PROBE_MARKER": "given"}))


class TestAGateAnswersTheSameEitherWay(RepoCase):
    """The real pre-tool on a refused call, forked and spawned: one decision, one reason."""

    def test_pre_tool_refuses_alike(self) -> None:
        event = json.dumps({"cwd": str(self.repo), "session_id": "s1", "hook_event_name": "PreToolUse",
                            "tool_name": "Write",
                            "tool_input": {"file_path": str(self.repo / ".git" / "config"), "content": ""}})
        forked = forked_hook.run_gate(BIN / "pre-tool", event, self.repo)
        spawned = forked_hook.run_gate(BIN / "pre-tool", event, self.repo, spawn=True)
        self.assertEqual(forked.returncode, spawned.returncode)
        self.assertEqual(self.hook_decision(forked), self.hook_decision(spawned))
        self.assertEqual(self.hook_reason(forked), self.hook_reason(spawned))


if __name__ == "__main__":
    unittest.main()
