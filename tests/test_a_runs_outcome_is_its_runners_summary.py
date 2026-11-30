"""A run's outcome is read from its runner's own summary, in that runner's own grammar (card 0044).

Any "N errors" anywhere in the output used to be read: an exit-0 run that logged
"INFO upstream: gave up after 3 errors" and then "50 passed in 0.50s" counted 3 failures and 53
tests run, and was refused as a swallowed status. Now only a line that is, whole, a runner's
summary is read; where there is none, the outcome is unknown, which the gate allows unverified
and never files green. Each format is checked against the real runner where it is installed:
the suites below are generated, run, and their own output compared with what they hold.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import RepoCase

from claude_bestpractice import evidence

STRAY = ("INFO upstream: gave up after 3 errors", "retrying: 2 failed, 1 passed", "3 errors",
         "# fail 3", "ℹ fail 4", "  5 failing", "Tests: 2 failed", "FAILED (failures=6)")


def counts(said: str) -> tuple[int, int]:
    return evidence._executed_from_output(said), evidence._failures_from_output(said)


class TestTheAuditsRun(RepoCase):
    SAID = "INFO upstream: gave up after 3 errors\n50 passed in 0.50s\n"

    def test_a_log_line_is_not_the_runners_summary(self):
        self.assertEqual((50, 0), counts(self.SAID))

    def test_the_run_is_not_refused_as_a_swallowed_status(self):
        verdict = evidence._judge_green_run(self.ctx(), [], ["make", "test"], self.SAID, 0)
        self.assertTrue(verdict.ok and not verdict.unverified, verdict.reason)

    def test_with_no_summary_the_outcome_is_unknown_and_never_green(self):
        said = "\n".join(STRAY)
        self.assertEqual((-1, 0), counts(said))
        verdict = evidence._judge_green_run(self.ctx(), [], ["make", "test"], said, 0)
        self.assertTrue(verdict.ok and verdict.unverified, verdict.reason)

    def test_a_summary_behind_a_swallowed_status_is_still_refused(self):
        said = "INFO upstream: all good\n1 failed, 49 passed in 0.50s\n"
        verdict = evidence._judge_green_run(self.ctx(), [], ["make", "test"], said, 0)
        self.assertFalse(verdict.ok)
        self.assertIn("swallowing the exit status", verdict.reason)


def _run(argv: list[str], where: Path) -> str:
    """Everything a runner said, its output before its errors, as the gate reads it."""
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("PYTEST_", "NODE_", "FORCE_COLOR", "NO_COLOR"))}
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    proc = subprocess.run(argv, cwd=str(where), capture_output=True, text=True, timeout=120,
                          env=env)
    return proc.stdout + proc.stderr


class RealRunnerCase(unittest.TestCase):
    def setUp(self) -> None:
        self.where = Path(tempfile.mkdtemp(prefix="claude-bestpractice-outcome-"))
        self.addCleanup(shutil.rmtree, self.where, True)

    def suite(self, name: str, body: str) -> Path:
        path = self.where / name
        path.write_text(body, encoding="utf-8")
        return path


PYTEST_MIX = '''import logging, pytest
def test_logs():
    print("INFO upstream: gave up after 3 errors"); print("3 errors"); print("# fail 3")
    logging.getLogger("x").error("retrying: 2 failed, 1 passed")
def test_passes(): pass
def test_fails(): assert 1 == 2
@pytest.fixture
def broken(): raise RuntimeError("down")
def test_errors(broken): pass
@pytest.mark.skip(reason="later")
def test_skipped(): pass
@pytest.mark.xfail
def test_xfails(): assert 0
@pytest.mark.xfail
def test_xpasses(): pass
'''
PYTEST_GREEN = '''def test_logs(): print("INFO upstream: gave up after 3 errors"); print("FAILED (failures=6)")
def test_passes(): pass
'''


@unittest.skipUnless(importlib.util.find_spec("pytest"), "no pytest here")
class TestPytestAsItPrints(RealRunnerCase):
    """Ran: logs, passes, fails, errors, xfails, xpasses = 6; broke: fails, errors = 2."""

    def runs(self, *flags: str) -> str:
        (self.where / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        return _run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *flags], self.where)

    def test_every_verbosity_and_a_capture_turned_off(self):
        self.suite("test_mix.py", PYTEST_MIX)
        for flags in ((), ("-q",), ("-v",), ("-s",), ("-q", "-s"), ("-rA",), ("--color=yes",)):
            said = self.runs(*flags)
            self.assertEqual((6, 2), counts(said), f"{flags}\n{said}")

    def test_a_green_run_with_stray_lines(self):
        self.suite("test_green.py", PYTEST_GREEN)
        for flags in ((), ("-q", "-s")):
            said = self.runs(*flags)
            self.assertEqual((2, 0), counts(said), f"{flags}\n{said}")

    def test_nothing_selected_is_nothing_run(self):
        self.suite("test_green.py", PYTEST_GREEN)
        for flags in (("-k", "nothing"), ("-q", "-k", "nothing")):
            said = self.runs(*flags)
            self.assertEqual((0, 0), counts(said), f"{flags}\n{said}")


UNITTEST_MIX = '''import unittest
class T(unittest.TestCase):
    def test_logs(self): print("INFO upstream: gave up after 3 errors"); print("FAILED (failures=6)")
    def test_fails(self): self.assertEqual(1, 2)
    def test_errors(self): raise RuntimeError("down")
    @unittest.skip("later")
    def test_skipped(self): pass
    @unittest.expectedFailure
    def test_xfails(self): self.assertEqual(1, 2)
    @unittest.expectedFailure
    def test_xpasses(self): pass
'''
UNITTEST_GREEN = '''import unittest
class T(unittest.TestCase):
    def test_logs(self): print("3 errors"); print("1 failed, see the log")
    def test_passes(self): pass
    @unittest.skip("later")
    def test_skipped(self): pass
'''


class TestUnittestAsItPrints(RealRunnerCase):
    """Ran less skipped; broke: failures, errors and unexpected successes, as unittest says."""

    def runs(self, *flags: str) -> str:
        return _run([sys.executable, "-m", "unittest", *flags], self.where)

    def test_a_mixed_suite(self):
        self.suite("test_mix.py", UNITTEST_MIX)
        for flags in ((), ("-v",)):
            said = self.runs(*flags)
            self.assertEqual((5, 3), counts(said), f"{flags}\n{said}")

    def test_a_green_suite_with_a_skip(self):
        self.suite("test_green.py", UNITTEST_GREEN)
        said = self.runs()
        self.assertEqual((2, 0), counts(said), said)

    def test_no_tests(self):
        said = self.runs()
        self.assertEqual((0, 0), counts(said), said)


NODE_MIX = '''import test from 'node:test'; import assert from 'node:assert';
test('logs', () => { for (const line of %s) console.log(line); });
test('passes', () => {});
test('fails', () => { assert.strictEqual(1, 2); });
test('skipped', { skip: true }, () => {});
test('todo', { todo: true }, () => {});
test('a suite', async (t) => { await t.test('inner', () => {}); });
''' % repr(list(STRAY)).replace("'", '"')


@unittest.skipUnless(shutil.which("node"), "no node here")
class TestNodeTestAsItPrints(RealRunnerCase):
    """node counts a todo and a skip in `tests` and in neither `pass` nor `fail`; the subtest
    and its parent are both tests: ran 5 (logs, passes, fails, a suite, inner), broke 1."""

    def test_both_reporters(self):
        self.suite("a.test.mjs", NODE_MIX)
        for reporter in ("tap", "spec"):
            said = _run(["node", "--test", f"--test-reporter={reporter}"], self.where)
            self.assertEqual((5, 1), counts(said), f"{reporter}\n{said}")


class TestTheOtherRunnersSummaries(unittest.TestCase):
    """Runners not installed here, from the lines their own sources print."""

    def test_go(self):
        verbose = ("=== RUN   TestAdd\n--- PASS: TestAdd (0.00s)\n=== RUN   TestSub\n"
                   "    calc_test.go:9: 3 errors\n--- FAIL: TestSub (0.00s)\n"
                   "    --- FAIL: TestSub/neg (0.00s)\nFAIL\nFAIL\texample.com/calc\t0.002s\n"
                   "?   \texample.com/cmd\t[no test files]\nok  \texample.com/util\t0.001s\n"
                   "--- SKIP: TestLater (0.00s)\n")
        self.assertEqual((2, 1), counts(verbose))
        quiet = "ok  \texample.com/calc\t0.002s\nok  \texample.com/util\t(cached)\n"
        self.assertEqual((-1, 0), counts(quiet))
        nothing = ("?   \texample.com/cmd\t[no test files]\n"
                   "ok  \texample.com/calc\t0.001s [no tests to run]\n")
        self.assertEqual((0, 0), counts(nothing))
        broken = "FAIL\texample.com/calc [build failed]\n"
        self.assertEqual(1, counts(broken)[1])

    def test_jest(self):
        said = ("console.log\n    Tests: 9 failed\n\nTest Suites: 1 failed, 2 passed, 3 total\n"
                "Tests:       1 failed, 1 skipped, 1 todo, 4 passed, 7 total\n"
                "Snapshots:   0 total\nTime:        1.2 s\nRan all test suites.\n")
        self.assertEqual((5, 1), counts(said))
        suite_broke = ("Test Suites: 1 failed, 1 passed, 2 total\nTests:       3 passed, 3 total\n"
                       "Snapshots:   0 total\n")
        self.assertEqual((3, 1), counts(suite_broke))

    def test_vitest(self):
        said = (" ✓ src/a.test.ts (3 tests) 2ms\n\n Test Files  1 failed | 1 passed (2)\n"
                "      Tests  1 failed | 3 passed | 1 skipped | 1 todo (6)\n"
                "   Start at  12:00:00\n   Duration  310ms\n")
        self.assertEqual((4, 1), counts(said))

    def test_mocha(self):
        said = "\n  calc\n    ✔ adds\n\n  2 passing (3ms)\n  1 pending\n  1 failing\n"
        self.assertEqual((3, 1), counts(said))

    def test_cargo(self):
        said = ("running 3 tests\ntest a ... ok\n"
                "test result: FAILED. 2 passed; 1 failed; 1 ignored; 0 measured; 0 filtered out; "
                "finished in 0.00s\n\n"
                "test result: ok. 4 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; "
                "finished in 0.01s\n")
        self.assertEqual((7, 1), counts(said))


if __name__ == "__main__":
    unittest.main()
