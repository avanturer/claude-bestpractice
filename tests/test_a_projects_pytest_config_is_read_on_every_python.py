"""What a project configures pytest to do is read the same on every Python (card 0067 review).

Below 3.11 there is no `tomllib`, and `freeze.runner_section` raises for a TOML file, so on 3.9 a
project's `python_files` and its `-n` in `pyproject.toml` went unread: its tests were counted by
pytest's default names and its parallelism was dropped. `testcount.pytest_section` reads such a
file with the plugin's own `manifests.toml` there. Simulated on any Python by taking `tomllib`
away from `freeze`; a freeze's stamp still hashes the file whole below 3.11 (decision 0135).
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import RepoCase  # noqa: F401  (puts the plugin's library on the path)

from claude_bestpractice import freeze, testcount, witness

PYPROJECT = (
    '[project]\nname = "x"\nversion = "0.1.0"\n\n'
    '[tool.pytest.ini_options]\n'
    'python_files = ["check_*.py"]\n'
    'addopts = "-n auto --dist loadfile -q"\n'
)


class TestAPyprojectIsReadWithoutTomllib(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="claude-bp-pyproject-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
        testcount._READ.clear()
        self.addCleanup(testcount._READ.clear)

    def test_python_files_and_addopts_read_the_same_with_and_without_tomllib(self) -> None:
        for reader in ("tomllib", "own"):
            with self.subTest(reader=reader), \
                    mock.patch.object(freeze, "tomllib", freeze.tomllib if reader == "tomllib" else None):
                testcount._READ.clear()
                self.assertIn("pytest", testcount.runners_of("app/check_web.py", self.root))
                self.assertNotIn("pytest", testcount.runners_of("app/test_web.py", self.root))
                self.assertEqual(["-n", "auto", "--dist", "loadfile", "-q"],
                                 witness._addopts(self.root / "pyproject.toml"))

    def test_the_freeze_stamp_still_hashes_the_file_whole_without_tomllib(self) -> None:
        with mock.patch.object(freeze, "tomllib", None):
            self.assertNotEqual(freeze.section_hash("pyproject.toml", PYPROJECT),
                                freeze.section_hash("pyproject.toml", PYPROJECT.replace("0.1.0", "0.2.0")))


if __name__ == "__main__":
    unittest.main()
