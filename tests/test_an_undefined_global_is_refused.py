"""`make lint` refuses a global a module reads and never binds (tools/check_undefined_globals.py).

Card 0105 removed `startup._bytes` and left two callers; compileall and the suite passed, and
`claude-bp status` raised NameError in six releases (#480, card 0130).
"""

from __future__ import annotations

import subprocess
import sys
import unittest

from helpers import REPO_ROOT, RepoCase

CHECK = REPO_ROOT / "tools" / "check_undefined_globals.py"


def _check(*paths) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CHECK), *map(str, paths)],
                          capture_output=True, text=True, timeout=120)


class TestAnUndefinedGlobalIsRefused(RepoCase):
    def test_a_caller_of_a_removed_helper_is_named_by_line_and_scope(self):
        module = self.write("startup.py", "def _parts(named):\n    return len(named)\n\n\n"
                                          "def status_line(found):\n"
                                          "    return _bytes(found.hooks)\n")
        script = self.write("bin/gate", "#!/usr/bin/env python3\nclass Gate:\n"
                                        "    limit = TIMEOUT\n")
        proc = _check(module, script)
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn(f"{module}:5: _bytes read in status_line, never bound", proc.stdout)
        self.assertIn(f"{script}:2: TIMEOUT read in Gate, never bound", proc.stdout)
        self.assertNotIn("_parts", proc.stdout)

    def test_what_a_module_binds_in_any_way_is_no_finding(self):
        module = self.write("ok.py", "import os\nfrom pathlib import Path as P\n\n"
                                     "def setup():\n    global CACHE\n    CACHE = {}\n\n\n"
                                     "class Box:\n    size = len(__file__)\n\n\n"
                                     "def use():\n    return CACHE, Box, os, P, print, [n for n in ()]\n")
        proc = _check(module)
        self.assertEqual(0, proc.returncode, proc.stdout)

    def test_the_plugin_as_it_ships_has_none(self):
        proc = _check()
        self.assertEqual(0, proc.returncode, proc.stdout)
        self.assertRegex(proc.stdout, r"^globals: \d+ files, every global read is bound")


if __name__ == "__main__":
    unittest.main()
