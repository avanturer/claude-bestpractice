"""The Python floor is one number, and a project below it is told what to do (card 0111).

Ubuntu 26.04 has no build of 3.9, the floor until v2.29.0, so every release shard failed to set it
up. The floor is now `MIN_PYTHON`, 3.10, which fuddy's hooks run on (a `mise.toml` above it pins
it); `SUPPORTED_FROM` is the oldest python.org supports. Under the floor every hook says so and
lets the call through except `worktree-create`, which exits 2 with the reason (0104): `pre-tool` is on `onFailure: block`, so a crash on newer syntax refused every call. Between the
two, SessionStart hands the session the steps that raise the project's Python (decision 0170).
"""

from __future__ import annotations

import collections
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from claude_bestpractice import MIN_PYTHON, SUPPORTED_FROM, upgrade

REPO = Path(__file__).resolve().parent.parent
BIN = REPO / "plugin" / "bin"
FLOOR = ".".join(map(str, MIN_PYTHON))
VersionInfo = collections.namedtuple("VersionInfo", "major minor micro releaselevel serial")


class TestTheSessionStartLine(unittest.TestCase):
    def test_a_python_past_its_support_is_told_how_to_raise_it(self) -> None:
        old = VersionInfo(*MIN_PYTHON, 4, "final", 0)
        with mock.patch.object(sys, "version_info", old):
            line = upgrade.python_line()
        self.assertIn(f"Python {FLOOR}.4 at {sys.executable}", line)
        for step in ("mise.toml", ".python-version", "requires-python", "recreate the venv",
                     "CI matrix", "run the project's tests", "%d.%d or newer" % SUPPORTED_FROM):
            self.assertIn(step, line)

    def test_a_supported_python_hears_nothing(self) -> None:
        with mock.patch.object(sys, "version_info", VersionInfo(*SUPPORTED_FROM, 0, "final", 0)):
            self.assertEqual("", upgrade.python_line())


class TestAHookUnderTheFloor(unittest.TestCase):
    """Run as Python reports a version below the floor, through a `sitecustomize` that says so."""

    def run_bin(self, name: str, event: dict) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / "site"
            site.mkdir()
            (site / "sitecustomize.py").write_text(
                "import collections, sys\n"
                "V = collections.namedtuple('V', 'major minor micro releaselevel serial')\n"
                f"sys.version_info = V({MIN_PYTHON[0]}, {MIN_PYTHON[1] - 1}, 0, 'final', 0)\n",
                encoding="utf-8")
            return subprocess.run([sys.executable, str(BIN / name)], input=json.dumps(event),
                                  capture_output=True, text=True, cwd=tmp, timeout=60,
                                  env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(site)})

    def test_pre_tool_says_why_and_lets_the_call_through(self) -> None:
        proc = self.run_bin("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "rm -rf .git/claude-bestpractice"}})
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("", proc.stdout)
        said = proc.stderr.strip()
        self.assertEqual(1, len(said.splitlines()), said)
        self.assertIn(f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1] - 1}", said)
        self.assertIn(f"the {FLOOR} its gates need, so they are off", said)

    def test_session_start_hands_the_model_the_steps(self) -> None:
        proc = self.run_bin("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("mise.toml", proc.stdout)
        self.assertIn("run the project's tests", proc.stdout)

    def test_a_command_of_the_founders_fails(self) -> None:
        proc = self.run_bin("claude-bp-plan", {})
        self.assertEqual(1, proc.returncode)
        self.assertIn("so they are off", proc.stderr)

    def test_worktree_create_says_why_it_made_no_tree(self) -> None:
        """At 0 with no path Claude Code fails the tree and shows nothing; 2 shows the reason."""
        proc = self.run_bin("worktree-create", {"session_id": "s1", "hook_event_name": "WorktreeCreate",
                                                "name": "x"})
        self.assertEqual(2, proc.returncode)
        self.assertEqual("", proc.stdout)
        self.assertIn("so they are off", proc.stderr)


class TestTheFloorIsOneNumber(unittest.TestCase):
    def read(self, rel: str) -> str:
        return (REPO / rel).read_text(encoding="utf-8")

    def test_the_workflows_run_it(self) -> None:
        release = set(re.findall(r'python-version:\s*"([0-9.]+)"', self.read(".github/workflows/release.yml")))
        self.assertEqual({FLOOR}, release)
        matrix = re.search(r"python-version:\s*\[([^\]]*)\]", self.read(".github/workflows/check.yml"))
        self.assertEqual(f'"{FLOOR}"', matrix.group(1).split(",")[0].strip())

    def test_install_sh_and_the_readmes_say_it(self) -> None:
        self.assertIn(f'FLOOR="{FLOOR}"', self.read("install.sh"))
        for readme in ("README.md", "docs/README.ru.md", "docs/README.zh.md"):
            self.assertIn(f"python-{FLOOR}%2B", self.read(readme), readme)
            self.assertIn(f"Python {FLOOR}+", self.read(readme), readme)
