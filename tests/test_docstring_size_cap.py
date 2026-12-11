"""`tools/check_docstrings.py --size` and `--ids`: plugin docstrings are capped, plugin comments cite no
new card, decision or issue ids, and both allowlists only shrink."""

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
        f, m = check.FUNCTION_CAP, check.MODULE_CAP
        self.assertEqual(check.check_sizes([(PATH, source(f, m))], {}), [])
        self.assertEqual(len(check.check_sizes([(PATH, source(f + 1))], {})), 1)
        self.assertEqual(len(check.check_sizes([(PATH, source(1, m + 1))], {})), 1)
        listed = {f"{PATH.as_posix()}::f": f + 2}
        self.assertEqual(check.check_sizes([(PATH, source(f + 2))], listed), [])
        self.assertEqual(check.check_sizes([(PATH, source(f + 1))], listed), [])
        grown = check.check_sizes([(PATH, source(f + 3))], listed)
        self.assertEqual(len(grown), 1)
        self.assertIn(f"grew to {f + 3}", str(grown[0]))

    def test_an_entry_no_longer_over_the_cap_must_be_deleted(self):
        f = check.FUNCTION_CAP
        listed = {f"{PATH.as_posix()}::f": f + 2, f"{PATH.as_posix()}::gone": f + 5}
        problems = [str(p) for p in check.check_sizes([(PATH, source(f))], listed)]
        self.assertEqual(len(problems), 2)
        self.assertTrue(all("delete its line" in p for p in problems))

    def test_the_plugin_is_within_its_caps(self):
        proc = subprocess.run([sys.executable, str(REPO_ROOT / "tools" / "check_docstrings.py"), "--size"],
                              capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout)


IDS = '"""Why (card 0104, decision 0144)."""\n# #66 said so; colour #000000 is no id\nX = "#71 in a string"\n'


class TestIdRatchet(unittest.TestCase):
    def test_a_new_id_in_a_comment_or_docstring_fails_and_strings_do_not_count(self):
        self.assertEqual(check.cited_ids(IDS), 3)
        self.assertEqual(check.check_ids([("plugin/x", IDS)], {"plugin/x": 3}), [])
        self.assertEqual(len(check.check_ids([("plugin/x", IDS)], {"plugin/x": 2})), 1)
        self.assertEqual(len(check.check_ids([("plugin/x", IDS)], {})), 1)

    def test_a_file_under_its_number_must_lower_it(self):
        problems = [str(p) for p in check.check_ids([("plugin/x", "# card 0001\n")], {"plugin/x": 3})]
        self.assertEqual(len(problems), 1)
        self.assertIn("from 3 to 1", problems[0])

    def test_the_plugin_cites_no_new_ids(self):
        proc = subprocess.run([sys.executable, str(REPO_ROOT / "tools" / "check_docstrings.py"), "--ids"],
                              capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout)


if __name__ == "__main__":
    unittest.main()
