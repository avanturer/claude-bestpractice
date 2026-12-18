"""The Stop gate runs a project's tests in the project's own environment (#282).

A uv project in `backend/` runs its tests with `uv run pytest`, in `backend/.venv`. Driven with
whatever `python3` the PATH found first, every test file failed to import `sqlalchemy`, and the
gate filed two failing of two over a suite the founder's own command passed 33 of 33.
"""

from __future__ import annotations

import subprocess
import venv
from pathlib import Path
from unittest import mock

from helpers import RepoCase

from vibecode_bestway import config, witness

ONLY_IN_THE_VENV = "only_in_the_project_venv"


def make_venv(where: Path) -> Path:
    """A real virtual environment at `where`, seeing the running interpreter's packages, with
    one module of its own that no other interpreter has. Its python, or None without pytest."""
    venv.create(where, system_site_packages=True, with_pip=False, symlinks=True)
    python = where / "bin" / "python"
    found = subprocess.run(
        [str(python), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    Path(found).mkdir(parents=True, exist_ok=True)
    (Path(found) / f"{ONLY_IN_THE_VENV}.py").write_text("VALUE = 33\n", encoding="utf-8")
    return python


class TestWhichPython(RepoCase):
    def test_a_uv_project_is_run_through_uv_without_rewriting_its_lockfile(self):
        self.write("backend/uv.lock", "version = 1\n")
        with mock.patch.object(witness.shutil, "which", return_value="/usr/bin/uv"):
            python = witness.python_for(self.repo / "backend", self.repo)
        self.assertEqual(python, ["uv", "run", "--frozen", "python"])

    def test_without_uv_installed_the_projects_virtualenv_is_used(self):
        self.write("backend/uv.lock", "version = 1\n")
        self.write("backend/.venv/pyvenv.cfg", "home = /usr/bin\n")
        self.write("backend/.venv/bin/python", "")
        with mock.patch.object(witness.shutil, "which", return_value=None):
            python = witness.python_for(self.repo / "backend", self.repo)
        self.assertEqual(python, [str(self.repo / "backend" / ".venv" / "bin" / "python")])

    def test_a_directory_named_venv_without_pyvenv_cfg_is_not_an_environment(self):
        self.write("backend/.venv/bin/python", "")
        self.assertEqual(witness.python_for(self.repo / "backend", self.repo), ["python3"])

    def test_the_environment_is_looked_for_up_to_the_top_of_the_tree_and_no_further(self):
        """A workspace keeps one `.venv` at its root for every member."""
        self.write(".venv/pyvenv.cfg", "home = /usr/bin\n")
        self.write(".venv/bin/python", "")
        member = self.repo / "packages" / "api"
        member.mkdir(parents=True)
        self.assertEqual(witness.python_for(member, self.repo),
                         [str(self.repo / ".venv" / "bin" / "python")])
        self.assertEqual(witness.python_for(member, member), ["python3"])


class TestTheGateRunsInTheProjectsEnvironment(RepoCase):
    def test_a_suite_that_imports_what_only_its_venv_has_passes(self):
        python = make_venv(self.repo / "backend" / ".venv")
        if subprocess.run([str(python), "-c", "import pytest"], capture_output=True).returncode:
            self.skipTest("the interpreter running this suite gives a new venv no pytest")
        self.write("backend/pyproject.toml", "[tool.pytest.ini_options]\n")
        self.write("backend/tests/test_value.py",
                   f"from {ONLY_IN_THE_VENV} import VALUE\n\n\n"
                   "def test_value():\n    assert VALUE == 33\n")
        self.write(".gitignore", ".venv/\n")
        self.commit("a project whose dependency lives in its own venv")
        seen = witness.run(self.ctx())
        self.assertIsNotNone(seen, "pytest was not driven at all")
        self.assertTrue(seen.passed, seen)
        self.assertEqual(seen.executed, 1)


class TestTheDetectedCommand(RepoCase):
    CASE = "from unittest import TestCase\nclass Example(TestCase):\n    def test_a(self): pass\n"

    def test_unittest_discovery_uses_the_project_environment(self):
        self.write("pyproject.toml", "[project]\nname = 'example'\n")
        self.write("uv.lock", "version = 1\n")
        self.write("tests/test_a.py", self.CASE)
        for uv, prefix in ((None, ["python3"]), ("/bin/uv", ["uv", "run", "--frozen", "python"])):
            with mock.patch.object(config.shutil, "which", return_value=uv):
                self.assertEqual(config.detect_test_command(self.repo),
                                 prefix + ["-m", "unittest", "discover", "-s", "tests"])
        self.configure(test_command=["make", "custom"])
        self.assertEqual(config.load(self.ctx()).test_command, ["make", "custom"])

    def test_aliases_and_nested_packages_under_tests(self):
        self.write("tests/unit/__init__.py", "")
        self.write("tests/unit/test_cases.py", "import unittest as u\n"
                   "class Example(u.TestCase):\n    def test_a(self): pass\n")
        self.write("tests/test_async.py", "from unittest import IsolatedAsyncioTestCase as Case\n"
                   "class Async(Case):\n    async def test_async(self): pass\n")
        cmd = config.detect_test_command(self.repo)
        self.assertEqual(cmd, ["python3", "-m", "unittest", "discover", "-s", "tests"])
        ran = subprocess.run(cmd, cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn("Ran 2 tests", ran.stderr)

    def test_package_discovery_preserves_relative_imports(self):
        self.write("tests/__init__.py", "")
        self.write("tests/test_a.py", "from .helper import number\n" + self.CASE)
        self.write("tests/helper.py", "number = 1\n")
        cmd = config.detect_test_command(self.repo)
        self.assertEqual(cmd, ["python3", "-m", "unittest", "discover"])
        ran = subprocess.run(cmd, cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn("Ran 1 test", ran.stderr)

    def test_discovery_must_not_omit_other_tests(self):
        self.write("tests/test_a.py", self.CASE)
        for name, body in (("tests/test_other.py", "def test_other(): pass\n"),
                           ("tests/test_other.py", "class TestOther:\n    def test_other(self): pass\n"),
                           ("tests/test_other.py", self.CASE + "def test_extra(): pass\n"),
                           ("tests/other_test.py", self.CASE),
                           ("tests/sub/test_other.py", self.CASE),
                           ("tests/conftest.py", "import pytest\n"),
                           ("tests/test_bad.py", "def test_syntax(: pass\n"),
                           ("tests/test_other.py", "import pytest\n" + self.CASE),
                           ("test_root.py", self.CASE),
                           ("pyproject.toml", "[tool.pytest.ini_options]\n"),
                           ("pyproject.toml", '[dependency-groups]\ndev = ["pytest>=8"]\n'),
                           ("requirements-dev.txt", "pytest>=8\n"),
                           ("pyproject.toml", '[project]\ndependencies = ["pytest>=8"]\n')):
            with self.subTest(name=name, body=body):
                path = self.write(name, body)
                self.assertEqual(config.detect_test_command(self.repo), ["python3", "-m", "pytest", "-q"])
                path.unlink()

    def test_custom_collection_or_imported_tests_are_not_silently_dropped(self):
        main = self.write("tests/test_a.py", self.CASE)
        for name, body in (("tests/test_imported.py", "from shared import check as test_failure\n"),
                           ("tests/test_imported.py", self.CASE + "from shared import check as test_failure\n"),
                           ("tests/other_test.py", "raise RuntimeError('collection')\n"),
                           ("tests/test_hooks.py", self.CASE + "def setup_module(): raise RuntimeError()\n"),
                           ("tests/test_hooks.py", self.CASE + "def load_tests(*args): return None\n"),
                           ("tests/__init__.py", "def load_tests(*args): return None\n"),
                           ("tests/test_mixed.py", self.CASE + "test_extra = lambda: False\n")):
            with self.subTest(name=name, body=body):
                path = self.write(name, body)
                self.assertEqual(config.detect_test_command(self.repo), ["python3", "-m", "pytest", "-q"])
                path.unlink()
        main.write_text(self.CASE + "value = " + "1+" * 5000 + "1\n")
        # Depending on CPython and its stack limit this parses or raises.
        self.assertIn(config.detect_test_command(self.repo)[2], ("pytest", "unittest"))
        with mock.patch("ast.parse", side_effect=RecursionError):
            self.assertEqual(config.detect_test_command(self.repo), ["python3", "-m", "pytest", "-q"])

    def test_flat_suite_discovers_every_case_and_ignores_framework_words_in_data(self):
        self.write("pyproject.toml", "[project]\nname = 'flat'\nversion = '0.1'\n")
        for file in range(44):
            source = "# No pytest required\nimport unittest\nfrom unittest import TestCase\n"
            base = "TestCase" if file < 35 else "unittest.TestCase"
            source += f"class TestExample({base}):\n"
            for index in range(file, 295, 44):
                if index < 2:
                    source += "    @unittest.skip('optional')\n"
                source += f"    def test_{index}(self): self.assertEqual('pytest', 'pytest')\n"
            self.write(f"tests/test_{file}.py", source)
        cmd = config.detect_test_command(self.repo)
        self.assertEqual(cmd, ["python3", "-m", "unittest", "discover", "-s", "tests"])
        ran = subprocess.run(cmd, cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn("Ran 295 tests", ran.stderr)
        self.assertIn("skipped=2", ran.stderr)

    def test_literals_and_descriptions_are_not_test_frameworks(self):
        self.write("tests/test_a.py", self.CASE + "test_data = [1, 2, 3]\n")
        self.write("pyproject.toml", '[project]\ndescription = "Works without pytest"\n')
        self.assertEqual(config.detect_test_command(self.repo),
                         ["python3", "-m", "unittest", "discover", "-s", "tests"])

    def test_a_uv_project_is_given_uv_run(self):
        self.write("backend/pyproject.toml", "[tool.pytest.ini_options]\n")
        self.write("backend/uv.lock", "version = 1\n")
        self.write("backend/tests/test_a.py", "def test_a():\n    pass\n")
        with mock.patch.object(config.shutil, "which", return_value="/usr/bin/uv"):
            command = config.detect_test_command(self.repo / "backend")
        self.assertEqual(command, ["uv", "run", "--frozen", "python", "-m", "pytest", "-q"])

    def test_without_uv_it_is_python3_as_before(self):
        self.write("backend/pyproject.toml", "[tool.pytest.ini_options]\n")
        self.write("backend/uv.lock", "version = 1\n")
        self.write("backend/tests/test_a.py", "def test_a():\n    pass\n")
        with mock.patch.object(config.shutil, "which", return_value=None):
            command = config.detect_test_command(self.repo / "backend")
        self.assertEqual(command, ["python3", "-m", "pytest", "-q"])

    def test_a_project_without_a_lockfile_is_unchanged(self):
        self.write("pyproject.toml", "[tool.pytest.ini_options]\n")
        self.write("tests/test_a.py", "def test_a():\n    pass\n")
        self.assertEqual(config.detect_test_command(self.repo), ["python3", "-m", "pytest", "-q"])
