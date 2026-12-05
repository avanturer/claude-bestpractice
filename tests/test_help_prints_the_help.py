"""`claude-bp help` prints what `claude-bp -h` prints (#512).

Agents and people reach for `help` before `-h`, and the four commands a session is told to run
answered it with `error: argument command: invalid choice: 'help'` and exit 2. `help <command>`
prints that command's own `-h`.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest

from helpers import BIN

COMMANDS = ("claude-bp", "claude-bp-plan", "claude-bp-ci", "claude-bp-report")


def ran(where: str, name: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(BIN / name), *args],
                          capture_output=True, text=True, cwd=where, timeout=60)


class TestHelpPrintsTheHelp(unittest.TestCase):
    def setUp(self) -> None:
        # Outside every repository: help needs none, as -h needs none.
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.nowhere = held.name

    def test_help_prints_what_dash_h_prints(self):
        for name in COMMANDS:
            with self.subTest(name):
                wanted = ran(self.nowhere, name, "-h")
                self.assertEqual(0, wanted.returncode, wanted.stderr)
                got = ran(self.nowhere, name, "help")
                self.assertEqual(0, got.returncode, got.stdout + got.stderr)
                self.assertEqual(wanted.stdout, got.stdout)
                self.assertIn("usage:", got.stdout)

    def test_help_with_a_command_prints_that_commands_help(self):
        for name, command in (("claude-bp", "freeze"), ("claude-bp-plan", "park"),
                              ("claude-bp-report", "defect")):
            with self.subTest(name):
                wanted = ran(self.nowhere, name, command, "-h")
                self.assertEqual(0, wanted.returncode, wanted.stderr)
                got = ran(self.nowhere, name, "help", command)
                self.assertEqual(0, got.returncode, got.stdout + got.stderr)
                self.assertEqual(wanted.stdout, got.stdout)


if __name__ == "__main__":
    unittest.main()
