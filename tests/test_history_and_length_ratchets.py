"""`tools/check_docstrings.py --history` and `tools/check_slop.py`'s function length cap: a plugin file gains no
history marker, a plugin function grows past the measured p99 only where it is already listed, and both
allowlists only shrink."""

from __future__ import annotations

import ast
import importlib
import subprocess
import sys
import unittest

from helpers import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "tools"))
docs = importlib.import_module("check_docstrings")
slop = importlib.import_module("check_slop")

HISTORY = '''"""This used to fork one call per path, until 2.15.0 (fuddy, 07.12).

Claude Code 2.1.319 sends an id; a record written before 2.29.0 has none; `2.29.10` sorts first.
"""
# The hook used
# to read it whole.
X = "it used to, in a string, 1.2.3"
Y = 1  # what is used to be passive here, and a version past Python 3.14, are no history
'''


def function(lines: int) -> ast.AST:
    return ast.parse("def f():\n" + "    x = 1\n" * (lines - 2) + "    return x\n")


class TestRatchets(unittest.TestCase):
    def test_history_markers_count_the_past_and_spare_contracts_literals_and_strings(self):
        self.assertEqual(docs.history_markers(HISTORY), 4)
        self.assertEqual(docs.check_history([("plugin/x", HISTORY)], {"plugin/x": 4}), [])
        self.assertEqual(len(docs.check_history([("plugin/x", HISTORY)], {"plugin/x": 3})), 1)
        lower = [str(p) for p in docs.check_history([("plugin/x", HISTORY)], {"plugin/x": 7})]
        self.assertEqual(len(lower), 1)
        self.assertIn("from 7 to 4", lower[0])

    def test_a_function_past_the_cap_is_listed_never_grows_and_its_number_follows_it_down(self):
        cap, key = slop.FUNCTION_LENGTH_CAP, "plugin/lib/x.py::f"
        at = lambda n: slop.function_lengths("plugin/lib/x.py", function(n))
        self.assertEqual(at(cap)[key][0], cap)
        self.assertEqual(slop.check_lengths(at(cap), {}), [])
        self.assertIn(f"cap {cap}", str(*slop.check_lengths(at(cap + 1), {})))
        self.assertEqual(slop.check_lengths(at(cap + 5), {key: cap + 5}), [])
        self.assertIn("past the", str(*slop.check_lengths(at(cap + 6), {key: cap + 5})))
        self.assertIn(f"from {cap + 5} to {cap + 2}", str(*slop.check_lengths(at(cap + 2), {key: cap + 5})))
        self.assertIn("delete its line", str(*slop.check_lengths(at(cap), {key: cap + 5})))
        self.assertIn("is gone", str(*slop.check_lengths({}, {key: cap + 5})))

    def test_the_plugin_passes_both(self):
        for command in (["tools/check_docstrings.py", "--history"], ["tools/check_slop.py", "--all"]):
            proc = subprocess.run([sys.executable, *command], capture_output=True, text=True,
                                  cwd=str(REPO_ROOT), timeout=300)
            self.assertEqual(proc.returncode, 0, proc.stdout)


if __name__ == "__main__":
    unittest.main()
