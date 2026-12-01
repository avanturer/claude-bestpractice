"""Card 0067, part C: the gate's own pytest keeps the project's parallelism, bounded by its CPUs.

The gate still blanks `addopts` (`-o addopts=`): a `-k` or `--deselect` there would narrow what
is run. Out of it, only `-n`/`--numprocesses`, `--maxprocesses` and `--dist` are kept, and only
where the interpreter the tests run under imports `xdist`; `auto`, or more than `witness_cpus`,
becomes `witness_cpus`. The second run of tests that broke before the code answered (`--lf`,
decision 0034) runs without `-n`.

pytest-xdist is not a dependency of this repository, so a stand-in plays it: a package named
`xdist` whose plugin takes xdist's options and writes down, for each run, what it was given. The
tests' interpreter is the project's own virtual environment (`.venv`, decision 0053), a script
that puts the stand-in on the path.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

from helpers import RepoCase

from claude_bestpractice import witness

STANDIN_PLUGIN = '''import json

LOG = {log!r}


def pytest_addoption(parser):
    group = parser.getgroup("xdist")
    # As pytest-xdist registers it: a lowercase short option is pytest's to give.
    group._addoption("-n", "--numprocesses", dest="numprocesses", default=None)
    group.addoption("--maxprocesses", dest="maxprocesses", default=None)
    group.addoption("--dist", dest="dist", default="no")


def pytest_configure(config):
    with open(LOG, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({{
            "numprocesses": config.getoption("numprocesses"),
            "maxprocesses": config.getoption("maxprocesses"),
            "dist": config.getoption("dist"),
            "lf": bool(config.getoption("lf", False)),
        }}) + "\\n")
'''

# The interpreter of the project's environment: the one running these tests, with `path` first on
# its import path and pytest loading no plugin it was not named (an installed pytest-xdist would
# otherwise take the same options as the stand-in).
WRAPPER = '''#!/bin/sh
PYTHONPATH={path}${{PYTHONPATH:+:$PYTHONPATH}}
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export PYTHONPATH PYTEST_DISABLE_PLUGIN_AUTOLOAD
{plugins}exec {python} "$@"
'''

TWO_TESTS = (
    "def test_the_one_the_card_wants():\n    assert True\n\n\n"
    "def test_narrowed_away():\n    assert True\n"
)
# Errors in setup on its first run only, as a test does when the machine dropped its connection.
ERRORS_ONCE = '''import os

import pytest

MARK = {mark!r}


@pytest.fixture
def connection():
    if not os.path.exists(MARK):
        open(MARK, "w").close()
        raise ConnectionError("server closed the connection unexpectedly")
    yield


def test_needs_a_connection(connection):
    assert True


def test_needs_nothing():
    assert True
'''


@unittest.skipIf(os.name == "nt", "the project's interpreter is a shell script here")
class TestTheProjectsParallelismIsKept(RepoCase):

    def setUp(self) -> None:
        super().setUp()
        self.log = self.tmp / "xdist-runs.jsonl"
        standin = self.tmp / "standin"
        (standin / "xdist").mkdir(parents=True)
        (standin / "xdist" / "__init__.py").write_text("", encoding="utf-8")
        (standin / "xdist" / "plugin.py").write_text(
            STANDIN_PLUGIN.format(log=str(self.log)), encoding="utf-8")
        self.standin = standin
        # Where `import xdist` fails, as it does with pytest-xdist not installed.
        absent = self.tmp / "absent"
        (absent / "xdist").mkdir(parents=True)
        (absent / "xdist" / "__init__.py").write_text(
            "raise ImportError('pytest-xdist is not installed here')\n", encoding="utf-8")
        self.absent = absent
        self.write(".gitignore", ".venv/\n")
        self.write("tests/test_two.py", TWO_TESTS)
        self.commit("two tests")
        self.configure(witness_cpus=2)
        self.with_xdist(True)

    def with_xdist(self, installed: bool) -> None:
        venv = self.repo / ".venv"
        (venv / "bin").mkdir(parents=True, exist_ok=True)
        (venv / "pyvenv.cfg").write_text(f"home = {Path(sys.executable).parent}\n",
                                         encoding="utf-8")
        python = venv / "bin" / "python"
        python.write_text(WRAPPER.format(
            path=str(self.standin if installed else self.absent),
            plugins="PYTEST_PLUGINS=xdist.plugin\nexport PYTEST_PLUGINS\n" if installed else "",
            python=sys.executable), encoding="utf-8")
        python.chmod(0o755)

    def addopts(self, value: str) -> None:
        self.write("pytest.ini", f"[pytest]\naddopts = {value}\n")

    def runs(self) -> list[dict]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_auto_runs_on_witness_cpus_with_the_projects_dist_and_nothing_else_of_addopts(self):
        self.addopts('-n auto --dist loadfile -k "not narrowed_away"')
        seen = witness.run(self.ctx())
        self.assertIsNotNone(seen)
        self.assertTrue(seen.passed, seen.tail)
        self.assertEqual(2, seen.executed, "a -k from addopts narrowed the gate's run")
        self.assertEqual(1, len(self.runs()), self.runs())
        self.assertEqual("2", self.runs()[0]["numprocesses"], "auto is witness_cpus")
        self.assertEqual("loadfile", self.runs()[0]["dist"])

    def test_a_count_is_kept_up_to_witness_cpus(self):
        for given, expected in (("-n 8", "2"), ("--numprocesses=8", "2"), ("-n 1", "1"),
                                ("-n1", "1")):
            self.log.unlink(missing_ok=True)
            self.addopts(given)
            seen = witness.run(self.ctx())
            self.assertTrue(seen is not None and seen.passed, seen and seen.tail)
            self.assertEqual([expected], [run["numprocesses"] for run in self.runs()],
                             f"addopts = {given}")

    def test_where_xdist_does_not_import_the_flags_are_dropped_and_the_run_passes(self):
        self.addopts("-n auto --dist loadfile")
        seen = witness.run(self.ctx())
        self.assertEqual(["2"], [run["numprocesses"] for run in self.runs()])
        self.with_xdist(False)
        seen = witness.run(self.ctx())
        self.assertIsNotNone(seen)
        self.assertTrue(seen.passed, "-n reached a pytest with no xdist: " + seen.tail)
        self.assertEqual(2, seen.executed)

    def test_the_second_run_of_what_errored_runs_without_n(self):
        self.write("tests/test_errors_once.py",
                   ERRORS_ONCE.format(mark=str(self.tmp / "errored-once")))
        self.addopts("-n auto")
        seen = witness.run(self.ctx())
        self.assertIsNotNone(seen)
        self.assertTrue(seen.passed, seen.tail)
        self.assertEqual(1, seen.recovered, seen.tail)
        runs = self.runs()
        self.assertEqual(2, len(runs), runs)
        self.assertEqual(("2", False), (runs[0]["numprocesses"], runs[0]["lf"]))
        self.assertEqual((None, True), (runs[1]["numprocesses"], runs[1]["lf"]))


if __name__ == "__main__":
    unittest.main()
