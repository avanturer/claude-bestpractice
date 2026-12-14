"""Card 0126: the repository's own test runs left their temp directories on Windows.

Found 03.12 on the founder's Windows machine (a read-only look): 22,613 `vibecode-bestway-test-*`,
182 `-home-*` and 20 `-installer-*` directories in %TEMP%, made 28.11 21:00 to 29.11 03:59 MSK.
The cause card 0113 found in the doctor: `shutil.rmtree(tmp, ignore_errors=True)` swallows
Windows' refusal to delete git's read-only loose objects. Measured on Linux at 2.29.4 with the
sharded suite under a temp directory of its own: 25 `-home-` (one per process, never removed),
16 `-test-` (tests with no cleanup at all), 6 `-cli-` and 3 `tmp*` directories were left.

A directory without write permission stands in for a read-only file, as in card 0113's tests.
"""

from __future__ import annotations

import ast
import itertools
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import helpers
from helpers import REPO_ROOT, RepoCase
from test_the_doctor_leaves_windows_as_it_was import (AS_ROOT, ROOT_REMOVES_ANYTHING, TempDirCase,
                                                      force_remove, protect)

from vibecode_bestway import formerly, hostos, migrate

TESTS = REPO_ROOT / "tests"
# Card 0113's own test, which removes a tree with `shutil.rmtree` on purpose: the stand-in for the
# removal that leaves it behind, and its cleanup that gives write permission back first.
SHOWS_THE_DEFECT = "test_the_doctor_leaves_windows_as_it_was.py"
REPAIR = "0076-take-out-what-the-doctor-left"
DAY = 24 * 3600


class TestEveryTreeATestMadeIsRemovedThroughHostos(unittest.TestCase):
    """Card 0113's guard covers plugin/; a `rmtree` in tests/ left the founder's 22,815 directories."""

    def test_no_rmtree_in_the_tests(self):
        found = []
        for path in sorted(TESTS.glob("*.py")):
            if path.name == SHOWS_THE_DEFECT:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
                if isinstance(node, ast.Attribute) and node.attr == "rmtree":
                    found.append(f"tests/{path.name}:{node.lineno}")
                if isinstance(node, ast.ImportFrom) and node.module == "shutil" and any(
                        alias.name == "rmtree" for alias in node.names):
                    found.append(f"tests/{path.name}:{node.lineno}")
        self.assertEqual([], found, "remove a tree with vibecode_bestway.hostos.remove_tree")


@unittest.skipIf(AS_ROOT, ROOT_REMOVES_ANYTHING)
class TestATestsTreeGoesWithWhatItProtects(unittest.TestCase):
    """`RepoCase`'s directory, per test and kept for a class, holding what cannot be removed as it stands."""

    def run_case(self, kept: bool) -> list[Path]:
        made: list[Path] = []

        class Case(RepoCase):
            tree_kept = kept

            def test_it(self):
                made.append(self.kept if kept else self.tmp)
                protect(self.repo)

        result = unittest.TestResult()
        unittest.TestSuite([Case("test_it")]).run(result)
        self.assertEqual([], result.errors + result.failures)
        for path in made:
            self.addCleanup(force_remove, path)
        return made

    def test_a_tests_own_directory(self):
        self.assertEqual([], [str(p) for p in self.run_case(kept=False) if os.path.lexists(p)])

    def test_a_classs_kept_directory(self):
        self.assertEqual([], [str(p) for p in self.run_case(kept=True) if os.path.lexists(p)])


def quiet_for(path: Path, seconds: float) -> None:
    """`path` and its direct entries, all the repair reads of it, last changed `seconds` ago."""
    when = time.time() - seconds
    for entry in [*path.iterdir(), path]:
        os.utime(entry, (when, when), follow_symlinks=False)


class TestTheSuitesHomeGoesWithIt(unittest.TestCase):
    """`helpers` makes the sandbox home every test process runs in: one per process, never removed."""

    def setUp(self) -> None:
        self.temp = Path(tempfile.mkdtemp(prefix="vibecode-bestway-test-"))
        self.addCleanup(hostos.remove_tree, self.temp)

    def run_helpers(self, **env: str) -> subprocess.CompletedProcess:
        base = {k: v for k, v in os.environ.items() if k != "VBW_TEST_HOME"}
        temp = {"TMPDIR": str(self.temp), "TEMP": str(self.temp), "TMP": str(self.temp)}
        return subprocess.run([sys.executable, "-c", "import helpers, os; print(os.environ['HOME'])"],
                              cwd=str(TESTS), capture_output=True, text=True, timeout=120,
                              env={**base, **temp, **env})

    def test_the_home_a_process_made_goes_when_it_ends(self):
        proc = self.run_helpers()
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertTrue(Path(proc.stdout.strip()).name.startswith("vibecode-bestway-home-"))
        self.assertEqual([], sorted(p.name for p in self.temp.iterdir()))

    def test_a_running_suites_home_stays_fresh(self):
        """Every fixture's session start runs the repair against the real temp directory, which
        removes a `-home-` untouched for an hour: a test process living past one lost its home
        to another's fixture. Each `RepoCase` test keeps its process's home fresh. A home of this
        test's own stands in: the real one is every xdist worker's, and aged it is the repair's."""
        home = self.temp / "home"
        (home / ".claude").mkdir(parents=True)
        quiet_for(home, 2 * 3600)
        self.assertTrue(migrate._left_an_hour_ago(home), "the stand-in for an hour's quiet did not hold")

        class Case(RepoCase):
            def test_it(self):
                self.assertTrue(self.repo.is_dir())

        result = unittest.TestResult()
        with mock.patch.object(helpers, "_HOME", str(home)):
            unittest.TestSuite([Case("test_it")]).run(result)

        self.assertEqual([], result.errors + result.failures)
        self.assertFalse(migrate._left_an_hour_ago(home), "a live run's home reads as left an hour ago")

    def test_a_home_it_was_handed_stays(self):
        handed = self.temp / "handed"
        handed.mkdir()
        proc = self.run_helpers(VBW_TEST_HOME=str(handed))
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertTrue(handed.is_dir(), "a process removed the home its parent runs in")


class TestTheCliStandInGoesWithIt(unittest.TestCase):
    """`under_a_cli`, which every hand-off test runs a gate through, made a directory per call."""

    @unittest.skipIf(hostos.windows(), "the stand-in CLI is a POSIX shell script")
    def test_a_call_leaves_nothing(self):
        from test_a_hand_off_is_not_a_hook_error import under_a_cli

        temp = Path(tempfile.mkdtemp(prefix="vibecode-bestway-test-"))
        self.addCleanup(hostos.remove_tree, temp)
        with mock.patch.object(tempfile, "tempdir", str(temp)):
            proc = under_a_cli(["--flag"], ["true"])
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([], sorted(p.name for p in temp.iterdir()))


# Every prefix a test gave `tempfile.mkdtemp` in the temp directory itself at 2.29.4, measured with
# grep, but the two too generic to be ours alone.
TEST_PREFIXES = ("vibecode-bestway-test-", "vibecode-bestway-home-", "vibecode-bestway-kept-", "vibecode-bestway-anywhere-",
                 "vibecode-bestway-outcome-", "vibecode-bestway-cli-", "vibecode-bestway-installer-",
                 "vibecode-bestway-hostos-", "vibecode-bestway-lock-", "vibecode-bestway-doctor-home-",
                 "vibecode-bestway-psql-", "vibecode-bestway-nopsql-", "vibecode-bestway-release-",
                 "vibecode-bestway-spawns-", "vibecode-bestway-manifests-", "vibecode-bestway-origin-",
                 "vibecode-bestway-gh-", "vbw-pyproject-", "vbw-cli-")
# Those runs were 3.x's, and named them as 3.x did (card 0319).
TEST_PREFIXES += tuple(then + prefix[len(now):] for prefix in TEST_PREFIXES
                       for now, then in zip(("vibecode-bestway-", "vbw-"), formerly.TEMP_PREFIXES)
                       if prefix.startswith(now))


@unittest.skipIf(AS_ROOT, ROOT_REMOVES_ANYTHING)
class TestTheRepairTakesOutWhatTestRunsLeft(TempDirCase):
    """Card 0113's temp directory of the test's own, with leftovers holding a protected entry, on Windows."""

    def setUp(self) -> None:
        super().setUp()
        windows = mock.patch.object(hostos, "windows", return_value=True)
        windows.start()
        self.addCleanup(windows.stop)

    def test_the_upgrade_takes_them_out_and_nothing_else(self):
        left = [self.leftover(f"{prefix}{n:08d}", 2 * DAY) for n, prefix in enumerate(TEST_PREFIXES)]
        running = self.leftover("vibecode-bestway-home-runs0now", 0)
        theirs = [self.leftover(name, 2 * DAY) for name in
                  ("founder-a1b2c3d4", "tmpa1b2c3d4", "vibecode-bestway-home-", "my-vbw-cli-a1b2c3d4",
                   "vibecode-bestway-home-a1b2c3d4-mine")]
        nested = self.leftover("other", 2 * DAY) / "vibecode-bestway-home-a1b2c3d4"
        nested.mkdir()

        said = migrate._REPAIRS[REPAIR][1](self.ctx())

        self.assertEqual([], [p.name for p in left if os.path.lexists(p)], "a leftover was kept")
        self.assertTrue(running.is_dir(), "a test running now lost its directory")
        self.assertEqual([], [p.name for p in theirs if not p.is_dir()], "a directory not a test's was taken")
        self.assertTrue(nested.is_dir(), "a directory below the temp directory was taken")
        self.assertIn(f"{len(TEST_PREFIXES)} temp directories earlier test runs left", said)

    def test_off_windows_it_leaves_them(self):
        """On Linux and macOS `rmtree` removes read-only files, and the temp directory is cleared at boot."""
        left = self.leftover("vibecode-bestway-home-a1b2c3d4", 2 * DAY)
        with mock.patch.object(hostos, "windows", return_value=False):
            migrate._REPAIRS[REPAIR][1](self.ctx())
        self.assertTrue(left.is_dir())

    def test_the_registry_is_put_right_before_any_folder_goes(self):
        """The start hook has 30 s, and 22,815 folders of ~150k read-only files take longer: the
        cheap registry and Start-menu part, card 0113's `py --version` fix, comes first."""
        self.leftover("vibecode-bestway-test-a1b2c3d4", 2 * DAY)
        order = []
        remove = hostos.remove_tree

        def removed(path, *args, **kwargs):
            order.append("folder")
            return remove(path, *args, **kwargs)

        with mock.patch.object(migrate, "_unregister", side_effect=lambda *_: order.append("registry") or []), \
                mock.patch.object(migrate, "_the_doctors_shortcuts", side_effect=lambda: order.append("menu") or 0), \
                mock.patch.object(hostos, "remove_tree", side_effect=removed):
            migrate._REPAIRS[REPAIR][1](self.ctx())
        self.assertEqual(["registry", "registry", "menu", "folder"], order)

    def test_a_start_out_of_time_leaves_the_rest_to_the_next(self):
        """Removal stops at its deadline, well inside the hook's timeout, and the step stays
        pending: the next start goes on where this one stopped. The clock ticks once a read."""
        left = [self.leftover(f"vibecode-bestway-test-{n:08d}", 2 * DAY) for n in range(6)]
        ticks = itertools.count()
        with mock.patch.object(migrate, "_clock", side_effect=lambda: float(next(ticks)), create=True), \
                mock.patch.object(migrate, "_TEMP_DIRS_BUDGET", 3.5, create=True):
            said = migrate.repair(self.ctx())
        kept = [p for p in left if os.path.lexists(p)]
        self.assertTrue(kept and len(kept) < len(left), f"no stop midway: {len(kept)} of {len(left)} kept")
        self.assertIn(REPAIR, migrate.pending(self.ctx()), "a step that ran out of time was marked done")
        self.assertTrue([line for line in said if line.startswith(f"{REPAIR}: removed")], said)

        migrate.repair(self.ctx())
        self.assertEqual([], [p.name for p in left if os.path.lexists(p)])
        self.assertNotIn(REPAIR, migrate.pending(self.ctx()))

    def test_run_again_it_finds_nothing(self):
        self.leftover("vibecode-bestway-installer-a1b2c3d4", 2 * DAY)
        step = migrate._REPAIRS[REPAIR][1]
        self.assertIn("earlier test runs left", step(self.ctx()))
        self.assertNotIn("test runs", step(self.ctx()))


if __name__ == "__main__":
    unittest.main()
