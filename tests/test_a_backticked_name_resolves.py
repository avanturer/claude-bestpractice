"""A backticked name in a plugin docstring or in `docs/*.md` names something that exists.

`tools/check_docstrings.py --refs`, run by `make docs`: a name a rename left behind sends the reading
session after code that is gone.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import REPO_ROOT

TOOL = REPO_ROOT / "tools" / "check_docstrings.py"


def run_refs(cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), "--refs"], capture_output=True, text=True,
                          cwd=str(cwd), timeout=300)


class TestABacktickedNameResolves(unittest.TestCase):
    def test_a_dead_name_is_reported_and_a_living_one_is_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / "plugin").mkdir()
            (repo / "docs").mkdir()
            (repo / "plugin" / "store.py").write_text(
                '"""Leases by `acquire_lease`, once by `gone_helper`; `store.acquire_lease` too."""\n'
                "def acquire_lease():\n    return {'tool_input': 1}\n", encoding="utf-8")
            (repo / "docs" / "GUIDE.md").write_text(
                "Read `tool_input` and `store.py`; `Store.vanished_attr` is gone.\n",
                encoding="utf-8")
            proc = run_refs(repo)
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("plugin/store.py:1: `gone_helper`", proc.stdout)
        self.assertIn("docs/GUIDE.md:1: `Store.vanished_attr`", proc.stdout)
        self.assertNotIn("`acquire_lease`", proc.stdout)
        self.assertNotIn("`store.acquire_lease`", proc.stdout)
        self.assertNotIn("`tool_input`", proc.stdout)
        self.assertNotIn("`store.py`", proc.stdout)

    def test_this_project_names_nothing_that_is_gone(self):
        proc = run_refs(REPO_ROOT)
        self.assertEqual(proc.returncode, 0, proc.stdout)


if __name__ == "__main__":
    unittest.main()
