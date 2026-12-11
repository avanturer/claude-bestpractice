"""`tools/check_docstrings.py --size`: plugin docstrings are capped, and the allowlist only shrinks."""

from __future__ import annotations

import ast
import importlib
import pathlib
import subprocess
import sys
import unittest

from helpers import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "tools"))
check = importlib.import_module("check_docstrings")

PATH = pathlib.Path("plugin/lib/example.py")


def source(function_lines: int, module_lines: int = 1) -> ast.AST:
    def doc(lines: int, indent: str) -> str:
        if lines == 1:
            return f'{indent}"""One line."""\n'
        body = "".join(f"{indent}line {i}\n" for i in range(lines - 2))
        return f'{indent}"""First.\n{body}{indent}"""\n'

    return ast.parse(doc(module_lines, "") + "\n\ndef f() -> None:\n" + doc(function_lines, "    ") + "    return None\n")


class TestSizeCap(unittest.TestCase):
    def test_an_item_over_the_cap_passes_only_listed_and_never_past_its_number(self):
        self.assertEqual(check.check_sizes([(PATH, source(10, 20))], {}), [])
        self.assertEqual(len(check.check_sizes([(PATH, source(11))], {})), 1)
        self.assertEqual(len(check.check_sizes([(PATH, source(1, 21))], {})), 1)
        listed = {f"{PATH.as_posix()}::f": 12}
        self.assertEqual(check.check_sizes([(PATH, source(12))], listed), [])
        self.assertEqual(check.check_sizes([(PATH, source(11))], listed), [])
        grown = check.check_sizes([(PATH, source(13))], listed)
        self.assertEqual(len(grown), 1)
        self.assertIn("grew to 13", str(grown[0]))

    def test_an_entry_no_longer_over_the_cap_must_be_deleted(self):
        listed = {f"{PATH.as_posix()}::f": 12, f"{PATH.as_posix()}::gone": 15}
        problems = [str(p) for p in check.check_sizes([(PATH, source(10))], listed)]
        self.assertEqual(len(problems), 2)
        self.assertTrue(all("delete its line" in p for p in problems))

    def test_the_plugin_is_within_its_caps(self):
        proc = subprocess.run([sys.executable, str(REPO_ROOT / "tools" / "check_docstrings.py"), "--size"],
                              capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout)


if __name__ == "__main__":
    unittest.main()
