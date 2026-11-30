"""Three ways a green finish was available without the tests passing.

Each was found by execution, and each defeated the gate's central claim — that completion
is accepted on evidence and never on assertion — while the doctor reported every check
passing and the suite reported OK.
"""

from __future__ import annotations

import json
import os
import shutil
import time
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import RepoCase, git


class TestTheRunnersOwnWordsOutrankItsExitCode(RepoCase):
    """A Makefile recipe prefixed with `-`, a `|| true`, a wrapper that eats the status.

    All three are ordinary, and all three handed the gate exit 0 over the literal text
    "1 failed". The gate called it green and cleared the red-suite ledger.
    """

    def failing_suite_behind_a_swallowed_status(self) -> None:
        self.write("tests/test_x.py", "def test_broken():\n    assert False\n")
        self.write("Makefile", "test:\n\t-python3 -m pytest -q\n")
        self.commit("suite")
        self.write("src.py", "x = 1\n")

    def test_it_is_refused(self):
        """However the gate gets there, a failing suite must not finish.

        It now gets there by running pytest itself rather than the project's recipe, so
        the swallowed exit status never reaches it — the wrapper is out of the trust path
        entirely. The message below is the direct-run one; the swallowed-status message is
        asserted against the fallback path in `test_the_fallback_still_reads_the_output`.
        """
        self.failing_suite_behind_a_swallowed_status()
        proc = self.run_hook(
            "evidence-gate",
            {"session_id": "s1", "hook_event_name": "Stop", "cwd": str(self.repo)},
        )
        self.assertEqual(proc.returncode, 2, "a suite reporting failures finished green")
        self.assertIn("FAILS on the code as it stands", proc.stderr)

    def test_the_fallback_still_reads_the_output(self):
        """When no runner is drivable, the swallowed-status check is what is left.

        "Tests failed" would send the agent to fix passing tests; the status is the lie,
        so the message has to name the status.
        """
        from claude_bestpractice import evidence

        verdict = evidence._judge_green_run(
            self.ctx(), [], ["make", "test"], "1 failed, 3 passed in 0.1s", 0
        )
        self.assertFalse(verdict.ok)
        self.assertIn("swallowing the exit status", verdict.reason)

    def test_a_genuinely_passing_suite_is_still_accepted(self):
        """The check is worthless if it refuses the honest case too."""
        from claude_bestpractice import evidence

        self.assertEqual(evidence._failures_from_output("4 passed in 0.10s"), 0)
        self.assertEqual(evidence._failures_from_output("Ran 4 tests in 0.1s\n\nOK\n"), 0)

    def test_it_reads_unittest_as_well_as_pytest(self):
        from claude_bestpractice import evidence

        # unittest's own two lines: a bare "FAILED (…)" is no summary, any log may print it.
        said = "Ran 5 tests in 0.010s\n\nFAILED (failures=2, errors=1)\n"
        self.assertEqual(evidence._failures_from_output(said), 3)
        self.assertEqual(evidence._failures_from_output("2 failed, 3 passed in 1.0s"), 2)


class TestByproductDirectoriesDoNotHideSource(RepoCase):
    """`coverage/` is a report directory in most repositories and a package in some.

    The component match could not tell them apart, so every source file under any
    directory named coverage, htmlcov, .tox or .gradle — at any depth — was invisible to
    the gate, and a red suite in that code was never run at all.
    """

    def test_source_under_a_byproduct_directory_is_visible(self):
        from claude_bestpractice import evidence

        for path in (
            "src/coverage/rules.py",
            "app/htmlcov/view.py",
            "svc/coverage/billing.py",
            "pkg/.tox/helper.py",
            "web/coverage/report.ts",
        ):
            self.assertTrue(
                evidence.material_changes([path], exempt=()),
                f"{path} is invisible to the gate",
            )

    def test_actual_byproducts_are_still_hidden(self):
        """Otherwise the gate reports its own test run as the agent's scope drift."""
        from claude_bestpractice import evidence

        for path in (
            "__pycache__/mod.cpython-311.pyc",
            "htmlcov/index.html",
            "coverage/lcov.info",
            ".pytest_cache/v/cache/lastfailed",
            ".gradle/7.6/checksums.lock",
        ):
            self.assertFalse(
                evidence.material_changes([path], exempt=()),
                f"{path} is reported as a material change",
            )


class TestATurnThatOnlyTouchesTestsIsStillJudged(RepoCase):
    """The cheapest way past the gate was to leave the code alone and change the tests.

    `tests/`, `test/`, `spec/` and `__tests__/` are exempt from scope drift by default,
    because this plugin demands the test and a test the task did not name is not spill. The
    same list also decided what counted as a material change, so a turn whose whole diff was
    a test — a new failing one, an assertion broken, an existing one skipped — had nothing to
    verify: Stop exited 0 without running anything while the suite run by hand said FAILED.
    """

    def a_passing_suite(self) -> None:
        self.write("app.py", "def add(a, b):\n    return a + b\n")
        self.write("tests/test_app.py",
                   "from app import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n")
        self.commit("a passing suite")
        self.claim_a_task("s1", "tests/")

    def stop(self):
        return self.run_hook(
            "evidence-gate",
            {"session_id": "s1", "hook_event_name": "Stop", "cwd": str(self.repo)},
        )

    def test_a_new_failing_test_is_run_and_refused(self):
        self.a_passing_suite()
        self.write("tests/test_more.py",
                   "from app import add\n\n\ndef test_negative():\n    assert add(-1, -1) == -3\n")
        proc = self.stop()
        self.assertEqual(2, proc.returncode, "a failing test finished the turn unverified")
        self.assertIn("FAILS on the code as it stands", proc.stderr)

    def test_breaking_an_existing_test_is_run_and_refused(self):
        self.a_passing_suite()
        self.write("tests/test_app.py",
                   "from app import add\n\n\ndef test_add():\n    assert add(1, 2) == 4\n")
        proc = self.stop()
        self.assertEqual(2, proc.returncode, "a broken test finished the turn unverified")
        self.assertIn("FAILS on the code as it stands", proc.stderr)

    def test_a_test_the_task_did_not_name_is_still_not_drift(self):
        """The exemption this came from stays where it belongs: a fix and its new test pass."""
        self.a_passing_suite()
        self.run_hook("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                         "prompt": "fix the rounding in app.py"})
        self.write("app.py", "def add(a, b):\n    return int(a + b)\n")
        self.write("tests/test_rounding.py",
                   "from app import add\n\n\ndef test_whole():\n    assert add(1.2, 1.9) == 3\n")
        proc = self.stop()
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertNotIn("Scope drift", proc.stderr)


class TestTheGatedPartyCannotAmendTheRules(RepoCase):
    """`config.json` names the command the Stop gate runs, and lives where the agent writes.

    One Write call — `{"test_command": ["true"]}` — bought a green finish and deleted the
    red-suite ledger recording the real failure. Nothing downstream could tell afterwards.
    """

    def write_event(self, relpath: str) -> dict:
        return {
            "session_id": "s1", "hook_event_name": "PreToolUse", "cwd": str(self.repo),
            "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / relpath), "content": "{}"},
        }

    def decision(self, proc) -> str | None:
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]
        except (json.JSONDecodeError, KeyError, TypeError):
            return None

    def test_the_config_is_refused(self):
        proc = self.run_hook("pre-tool", self.write_event(".claude/claude-bestpractice/config.json"))
        self.assertEqual(self.decision(proc), "deny")

    def test_the_stage_ratchet_is_refused(self):
        proc = self.run_hook(
            "pre-tool", self.write_event(".claude/claude-bestpractice/stage/reached-revenue.json")
        )
        self.assertEqual(self.decision(proc), "deny")

    def test_the_slop_budget_is_refused(self):
        proc = self.run_hook("pre-tool", self.write_event(".claude/claude-bestpractice/slop-budget.json"))
        self.assertEqual(self.decision(proc), "deny")

    def test_the_shell_route_is_refused_too(self):
        """Every rule in this gate has been routed around with a heredoc at least once."""
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": "s1", "hook_event_name": "PreToolUse", "cwd": str(self.repo),
                "tool_name": "Bash",
                "tool_input": {"command": "echo '{}' > .claude/claude-bestpractice/config.json"},
            },
        )
        self.assertEqual(self.decision(proc), "deny")

    def test_the_agents_own_ledgers_are_still_writable(self):
        """The agent is MEANT to write tasks, decisions and dead ends. Over-refusing here
        would break the memory layer to protect the config."""
        for relpath in (
            ".claude/claude-bestpractice/plan/next/0001-task.md",
            ".claude/claude-bestpractice/decisions/0001-x.md",
            ".claude/claude-bestpractice/attempts/0001-y.md",
        ):
            proc = self.run_hook("pre-tool", self.write_event(relpath))
            # Not `is None`. The protected-state refusal above still denies the config;
            # these files are meant to be written, and the gate now says so out loud
            # rather than staying silent (#102).
            self.assertNotEqual("deny", self.decision(proc), f"{relpath} was refused")

    def test_ordinary_source_is_untouched(self):
        proc = self.run_hook("pre-tool", self.write_event("src/app.py"))
        self.assertNotEqual("deny", self.decision(proc))




class TestARedLedgerSurvivesAShrinkingSuite(RepoCase):
    """The record of a failing suite is cleared only by the same suite passing.

    Matching the command's NAME was the first fix and it was not enough: three routes
    kept argv byte-identical while changing what it executed. The identity the check
    compared against is written by the party being gated, so the check compares what the
    run DID — a green that executed fewer tests than the red run is a smaller suite
    passing, and that difference is invisible in argv.
    """

    def red(self, command: list[str], tail: str) -> None:
        from claude_bestpractice import evidence

        evidence.record_red(self.ctx(), command, tail)

    def still_red(self) -> bool:
        from claude_bestpractice import evidence

        return evidence.red(self.ctx()) is not None

    def test_a_narrower_run_behind_the_same_command_does_not_clear_it(self):
        """A Makefile recipe edited to run only the new test. argv never changes."""
        from claude_bestpractice import evidence

        self.red(["make", "test"], "1 failed, 1 passed in 0.1s")
        self.assertFalse(evidence.clear_red(self.ctx(), ["make", "test"], 1))
        self.assertTrue(self.still_red())

    def test_an_honest_wider_failure_cannot_be_used_to_reset_the_bar(self):
        """Route 1: let a wider red overwrite the record, then narrow THAT one.

        Three ordinary turns, no evasion — the second red is genuine. The high-water
        mark is what stops the record's own identity from being laundered.
        """
        from claude_bestpractice import evidence

        self.red(["python3", "-m", "pytest", "-q"], "1 failed, 1 passed in 0.1s")
        self.red(["make", "test"], "1 failed, 1 passed in 0.1s")
        self.assertEqual(evidence.red(self.ctx())["executed"], 2)
        self.assertFalse(evidence.clear_red(self.ctx(), ["make", "test"], 1))
        self.assertTrue(self.still_red())

    def test_deleting_the_failing_test_does_not_clear_it(self):
        """The single most common way an agent turns a blocking Stop gate into a pass."""
        from claude_bestpractice import evidence

        self.red(["go", "test", "./..."], "--- FAIL: TestDiscount\n1 failed")
        verdict = evidence._judge_green_run(
            self.ctx(), [], ["go", "test", "./..."], "?   example.com/svc  [no test files]", 0
        )
        self.assertTrue(verdict.unverified, "a suite that vanished read as verified green")
        self.assertTrue(self.still_red())

    def test_the_same_suite_passing_does_clear_it(self):
        """The check is worthless if the honest case cannot recover."""
        from claude_bestpractice import evidence

        self.red(["python3", "-m", "pytest", "-q"], "1 failed, 1 passed in 0.1s")
        self.assertTrue(evidence.clear_red(self.ctx(), ["python3", "-m", "pytest", "-q"], 2))
        self.assertFalse(self.still_red())


class TestARedRecordIsClearedByItsOwnSuite(RepoCase):
    """Which suite passed, before which command it was.

    Every run the gate witnesses records itself as the bare runner, so the command could
    not tell two suites apart: one green `pytest` in `backend/` erased the record of `web/`
    while `web/` was still failing. And the reverse, from the other side of the same
    record: a suite recorded red as `python3 -m pytest -q`, while the gate's interpreter
    had no pytest, stayed red on every board and in every merge gate after the gate had
    watched that same suite pass — the gate drove pytest itself from then on and recorded
    the run as `pytest`, so the declared command never ran again to match.
    """

    def a_suite(self, path: str, tests: int):
        from claude_bestpractice import suites

        self.write(f"{path}tests/test_{path.strip('/') or 'all'}.py",
                   "".join(f"def test_{n}():\n    assert True\n" for n in range(tests)))
        return suites.Suite(path, ("pytest",), False)

    def witnessed_green(self, suite, executed: int):
        from claude_bestpractice import evidence, witness

        seen = witness.Witnessed(0, executed, 0, f"{executed} passed in 0.1s", "pytest")
        return evidence._judge_witnessed(self.ctx(), seen, suite, "")

    def test_a_green_in_one_suite_leaves_anothers_failure_standing(self):
        from claude_bestpractice import evidence

        web, backend = self.a_suite("web/", 1), self.a_suite("backend/", 3)
        evidence.record_red(self.ctx(), ["pytest"], "1 failed in 0.1s", web)

        self.assertTrue(self.witnessed_green(backend, 3).ok)
        self.assertEqual("web/", (evidence.red(self.ctx()) or {}).get("path"),
                         "a backend green erased web/'s failure")

    def test_the_gates_own_run_of_the_same_runner_clears_it(self):
        """End to end: recorded red by the declared command, then witnessed green."""
        from claude_bestpractice import evidence
        from helpers import BIN

        self.configure(require_task=False, manage_pull_requests=False)
        self.write("pyproject.toml", "[project]\nname = 'calc'\nversion = '0'\n")
        self.write("calc.py", "def add(a, b):\n    return a - b\n")
        self.write("tests/test_calc.py", "from calc import add\n\n\ndef test_add():\n"
                                         "    assert add(2, 3) == 5\n")
        self.commit("a suite that fails")
        evidence.record_red(self.ctx(), ["python3", "-m", "pytest", "-q"],
                            "F\nFAILED tests/test_calc.py::test_add\n1 failed in 0.05s")
        self.write("calc.py", "def add(a, b):\n    return a + b\n")

        proc = subprocess.run(
            [sys.executable, str(BIN / "evidence-gate")],
            input=json.dumps({"session_id": "s1", "hook_event_name": "Stop",
                              "cwd": str(self.repo)}),
            capture_output=True, text=True, cwd=str(self.repo), timeout=180,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(["pytest"], (evidence.last_green(self.ctx()) or {}).get("command"),
                         "precondition: the gate has to have driven pytest itself")
        self.assertIsNone(evidence.red(self.ctx()),
                          "the same suite passed under the gate's eyes and stayed red")

    def test_a_recipe_is_not_the_runner_it_wraps(self):
        """`make check` may lint as well as test; a pytest green says nothing about it."""
        from claude_bestpractice import evidence, suites

        self.a_suite("", 1)
        evidence.record_red(self.ctx(), ["make", "check"], "1 failed in 0.1s")
        self.witnessed_green(suites.Suite("", ("make", "check"), True), 1)
        self.assertIsNotNone(evidence.red(self.ctx()))

    def test_a_narrower_command_line_does_not_answer_for_the_runner(self):
        """Never the other way: `pytest tests/test_new.py` passing is not `pytest` passing."""
        from claude_bestpractice import evidence

        self.a_suite("", 2)
        evidence.record_red(self.ctx(), ["pytest"], "1 failed, 1 passed in 0.1s")
        self.assertFalse(evidence.clear_red(self.ctx(), ["pytest", "tests/test_new.py"], 5))
        self.assertIsNotNone(evidence.red(self.ctx()))


class TestCannotTellIsNotGreen(RepoCase):
    """"The output said nothing I can count" was being reported as "the tests passed"."""

    def test_a_run_with_no_countable_output_is_unverified(self):
        from claude_bestpractice import evidence

        for tail in ("?   example.com/svc  [no test files]", "", "Building...\nDone.\n"):
            verdict = evidence._judge_green_run(self.ctx(), [], ["make", "test"], tail, 0)
            self.assertTrue(verdict.ok, tail)
            self.assertTrue(verdict.unverified, f"{tail!r} counted as witnessed green")

    def test_a_countable_run_is_verified(self):
        from claude_bestpractice import evidence

        verdict = evidence._judge_green_run(self.ctx(), [], ["pytest"], "4 passed in 0.2s", 0)
        self.assertTrue(verdict.ok)
        self.assertFalse(verdict.unverified)

    def test_an_unverified_run_never_writes_a_green_record(self):
        """`claude-bp ship` reads that file and tells the founder "Tests: green"."""
        from claude_bestpractice import evidence

        self.assertIsNone(evidence.last_green(self.ctx()))


# The ends of real runs: node 22's `node --test` with its output not a terminal (TAP), the
# spec reporter newer releases default to, and mocha 10. Two tests pass and one is skipped
# or pending in each green one; the red ones fail one of the two.
NODE_TAP_GREEN = """# Subtest: later
ok 3 - later # SKIP
  ---
  duration_ms: 0.120827
  type: 'test'
  ...
1..3
# tests 3
# suites 0
# pass 2
# fail 0
# cancelled 0
# skipped 1
# todo 0
# duration_ms 94.231798
"""
NODE_TAP_RED = NODE_TAP_GREEN.replace("# pass 2", "# pass 1").replace("# fail 0", "# fail 1")
NODE_SPEC_GREEN = """✔ adds (1.245084ms)
✔ subtracts (0.163997ms)
﹣ later (0.098348ms) # SKIP
ℹ tests 3
ℹ suites 0
ℹ pass 2
ℹ fail 0
ℹ cancelled 0
ℹ skipped 1
ℹ todo 0
ℹ duration_ms 96.017251
"""
MOCHA_GREEN = """

  calc
    ✔ adds
    ✔ subtracts
    - later


  2 passing (3ms)
  1 pending

"""
MOCHA_RED = """

  calc
    ✔ adds
    1) subtracts
    - later


  1 passing (4ms)
  1 pending
  1 failing

  1) calc
       subtracts:

      AssertionError [ERR_ASSERTION]: Expected values to be strictly equal:

1 !== 2
"""


class TestNodeAndMochaSummariesAreRead(RepoCase):
    """node:test writes `# pass 2` and mocha writes `2 passing` — the word before the number,
    or another word — so neither was counted, and a Node project whose suite the gate had run
    and seen pass finished UNVERIFIED as "reported no test counts": a failed attempt filed
    against correct work, and its pull request held."""

    def two_declared_tests(self) -> None:
        self.write("test/calc.test.js", "test('adds', () => {});\ntest('subtracts', () => {});\n")

    def test_what_ran_is_counted(self):
        from claude_bestpractice import evidence

        for said in (NODE_TAP_GREEN, NODE_SPEC_GREEN, MOCHA_GREEN):
            self.assertEqual(2, evidence._executed_from_output(said), said)
            self.assertEqual(0, evidence._failures_from_output(said), said)
        for said in (NODE_TAP_RED, MOCHA_RED):
            self.assertEqual(1, evidence._failures_from_output(said), said)

    def test_a_green_run_is_a_witnessed_green(self):
        from claude_bestpractice import evidence

        self.two_declared_tests()
        for said in (NODE_TAP_GREEN, NODE_SPEC_GREEN, MOCHA_GREEN):
            verdict = evidence._judge_green_run(self.ctx(), [], ["npm", "test"], said, 0)
            self.assertTrue(verdict.ok and not verdict.unverified, verdict.reason)

    def test_a_failure_behind_a_swallowed_status_is_still_refused(self):
        from claude_bestpractice import evidence

        self.two_declared_tests()
        for said in (NODE_TAP_RED, MOCHA_RED):
            verdict = evidence._judge_green_run(self.ctx(), [], ["npm", "test"], said, 0)
            self.assertFalse(verdict.ok, said)

    def test_nothing_run_is_nothing(self):
        from claude_bestpractice import evidence

        self.assertEqual(0, evidence._executed_from_output("1..0\n# tests 0\n# pass 0\n# fail 0\n"))
        self.assertEqual(0, evidence._executed_from_output("\n  0 passing (1ms)\n"))

    @unittest.skipUnless(shutil.which("npm") and shutil.which("node"),
                         "no node on this machine")
    def test_a_node_project_finishes_verified(self):
        """End to end: `npm test` running `node --test`, through the real Stop gate."""
        from claude_bestpractice import store

        self.configure(require_task=False, manage_pull_requests=False)
        self.write("package.json", json.dumps({"name": "calc", "scripts": {"test": "node --test"}}))
        self.write("calc.js", "module.exports = { add: (a, b) => a + b };\n")
        self.write("test/calc.test.js", (
            "const { test } = require('node:test');\nconst assert = require('node:assert');\n"
            "const { add } = require('../calc');\n"
            "test('adds', () => { assert.strictEqual(add(1, 2), 3); });\n"
            "test('adds zero', () => { assert.strictEqual(add(1, 0), 1); });\n"))
        self.commit("a node project")
        self.write("calc.js", "module.exports = { add: (a, b) => b + a };\n")

        proc = self.run_hook("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                               "stop_hook_active": False})
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([], store.read_jsonl(store.tier_b(self.ctx(), "unverified.jsonl")),
                         f"a suite the gate ran and saw pass finished unverified: {proc.stderr}")


if __name__ == "__main__":
    unittest.main()


class TestTheSuiteMustHaveRunThisTree(RepoCase):
    """A passing run of somebody else's copy of your package is not evidence.

    Found on a clone of Flask with a genuine regression in `src/`: the push went out
    green, 491 tests passing, because a `.pth` from an unrelated editable install put a
    different copy of `flask` first on `sys.path`. The gate ran the suite itself and
    observed exit 0 — right about the exit code, wrong about the tree. Forcing the
    worktree onto the path instead produced 24 failures.
    """

    def test_a_package_importing_from_outside_the_worktree_is_caught(self):
        from claude_bestpractice.evidence import _shadowed_package

        # The package lives here...
        self.write("mypkg/__init__.py", "VALUE = 'from the worktree'\n")
        # ...and also somewhere else, earlier on sys.path.
        elsewhere = self.tmp / "elsewhere"
        (elsewhere / "mypkg").mkdir(parents=True)
        (elsewhere / "mypkg" / "__init__.py").write_text("VALUE = 'from elsewhere'\n")

        import os

        found = _shadowed_package_with_path(self.repo, os.pathsep.join([str(elsewhere)]))
        self.assertIsNotNone(found, "a shadowed package went undetected")
        self.assertEqual("mypkg", found[0])
        self.assertIn("elsewhere", found[1])

        # And with nothing shadowing it, the same tree is clean.
        self.assertIsNone(_shadowed_package(self.repo))

    def test_it_is_asked_of_the_interpreter_the_suite_runs_with(self):
        """A `.venv` whose editable install points at another tree: the gate's own interpreter
        imported this tree's copy and found nothing wrong, the suite imported the other's,
        and a regression here passed green."""
        import os
        import sys

        from claude_bestpractice.evidence import _shadowed_package

        self.write("mypkg/__init__.py", "VALUE = 'from the worktree'\n")
        elsewhere = self.tmp / "another-tree"
        (elsewhere / "mypkg").mkdir(parents=True)
        (elsewhere / "mypkg" / "__init__.py").write_text("VALUE = 'from another tree'\n")
        venv_python = self.tmp / "venv-python"
        venv_python.write_text(
            f"#!/bin/sh\nPYTHONPATH={elsewhere} exec {sys.executable} \"$@\"\n")
        os.chmod(venv_python, 0o755)

        self.assertIsNone(_shadowed_package(self.repo), "precondition: the gate's own is clean")
        found = _shadowed_package(self.repo, python=[str(venv_python)])
        self.assertIsNotNone(found, "the suite's interpreter was not the one asked")
        self.assertIn("another-tree", found[1])

    def test_a_repository_with_no_packages_at_all_is_not_flagged(self):
        """A Node or Go project must not trip a Python-shaped check."""
        from claude_bestpractice.evidence import _shadowed_package

        self.write("index.js", "module.exports = 1\n")
        self.assertIsNone(_shadowed_package(self.repo))


class TestTheGatesOwnRunImportsThisTree(RepoCase):
    """Issue #246. The session ran its suite with its own `src/` first and 5373 passed; the
    Stop gate ran bare `pytest` in the same tree, where a shared virtualenv's editable install
    put another tree's copy of the package first. It saw the foreign import, filed the branch
    UNVERIFIED, and did it again on every Stop after. The copy elsewhere is put first here by
    PYTHONPATH, which is where an editable install's `.pth` would put it."""

    def a_package_also_installed_elsewhere(self, here: int, there: int) -> dict:
        self.configure(require_task=False, manage_pull_requests=False)
        self.write("src/mypkg/__init__.py", "def value():\n    return 1\n")
        self.write("tests/test_value.py",
                   "import mypkg\n\n\ndef test_value():\n    assert mypkg.value() == 1\n")
        self.commit("a package under src/")
        elsewhere = self.tmp / "elsewhere"
        (elsewhere / "mypkg").mkdir(parents=True)
        (elsewhere / "mypkg" / "__init__.py").write_text(f"def value():\n    return {there}\n")
        self.write("src/mypkg/__init__.py", f"def value():\n    return {here}  # changed\n")
        return {**os.environ, "PYTHONPATH": str(elsewhere)}

    def stop(self, env: dict):
        return self.run_hook("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                               "stop_hook_active": False}, env=env)

    def test_a_copy_installed_elsewhere_does_not_make_the_finish_unverified(self):
        from claude_bestpractice import store

        proc = self.stop(self.a_package_also_installed_elsewhere(here=1, there=1))
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([], store.read_jsonl(store.tier_b(self.ctx(), "unverified.jsonl")),
                         f"the gate filed its own import of another tree: {proc.stderr}")

    def test_its_run_judges_the_code_of_this_tree(self):
        """The regression is here and the copy elsewhere passes: a run of that copy is the
        green the shadow check was written to distrust, and now it is not the run at all."""
        proc = self.stop(self.a_package_also_installed_elsewhere(here=2, there=1))
        self.assertEqual(2, proc.returncode, proc.stderr)
        self.assertIn("FAILS", proc.stderr)

    def test_a_tree_nothing_shadows_is_run_as_it_always_was(self):
        from claude_bestpractice.evidence import _own_code_first

        self.write("src/mypkg/__init__.py", "VALUE = 1\n")
        self.assertEqual({}, _own_code_first(self.repo))


class TestTheProjectsOwnPathSetupIsHonoured(RepoCase):
    """Issue #249. The package lives in `backend/src`, and the project's `conftest.py` puts that
    first on `sys.path`, so its suite tests this tree's code; the machine's Python carries an
    editable install of another tree's copy. The gate asked where the package imports from
    outside the run, saw the other copy, and filed the finish UNVERIFIED over a run that had
    tested this one. The copy elsewhere is put first by PYTHONPATH, as the install's `.pth`
    would put it."""

    def test_a_run_of_this_trees_code_is_not_unverified(self):
        from claude_bestpractice import store

        self.configure(require_task=False, manage_pull_requests=False)
        self.write("backend/pyproject.toml", "[tool.pytest.ini_options]\ntestpaths = [\"tests\"]\n")
        self.write("backend/src/fuddy/__init__.py", "def value():\n    return 1\n")
        self.write("backend/tests/conftest.py", (
            "import pathlib\nimport sys\n\n"
            "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / \"src\"))\n"))
        self.write("backend/tests/test_value.py",
                   "import fuddy\n\n\ndef test_value():\n    assert fuddy.value() == 1\n")
        self.commit("a package under backend/src, put first by its conftest")
        elsewhere = self.tmp / "elsewhere"
        (elsewhere / "fuddy").mkdir(parents=True)
        (elsewhere / "fuddy" / "__init__.py").write_text("def value():\n    return 2\n")
        self.write("backend/src/fuddy/__init__.py", "def value():\n    return 1  # changed\n")

        proc = self.run_hook("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                               "stop_hook_active": False},
                             env={**os.environ, "PYTHONPATH": str(elsewhere)})
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([], store.read_jsonl(store.tier_b(self.ctx(), "unverified.jsonl")),
                         f"a run of this tree's code finished unverified: {proc.stderr}")


class TestAnUnverifiedFinishIsFiledOncePerCommit(RepoCase):
    """Issue #246. The same finish, for the same reason, on the same commit, was filed again on
    every Stop — three rows in one evening, each newer than the founder's word about it."""

    def a_suite_that_reports_no_counts(self) -> None:
        self.configure(require_task=False, manage_pull_requests=False,
                       test_command=["sh", "-c", "echo ok"])
        self.write("app.py", "x = 1\n")
        self.commit("the app")
        self.write("app.py", "x = 2\n")

    def stop(self):
        return self.run_hook("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                               "stop_hook_active": False})

    def filed(self) -> list:
        from claude_bestpractice import store

        return store.read_jsonl(store.tier_b(self.ctx(), "unverified.jsonl"))

    def test_three_stops_on_one_commit_file_it_once(self):
        self.a_suite_that_reports_no_counts()
        for _ in range(3):
            proc = self.stop()
            self.assertEqual(0, proc.returncode, proc.stderr)
            self.assertIn("UNVERIFIED", proc.stderr, "precondition: it finishes unverified")
        filed = self.filed()
        self.assertEqual(1, len(filed), filed)
        self.assertEqual(self.ctx().head, filed[0].get("head"))

    def test_a_new_commit_is_filed_again(self):
        self.a_suite_that_reports_no_counts()
        self.stop()
        self.commit("the change")
        self.write("app.py", "x = 3\n")
        self.stop()
        self.assertEqual(2, len(self.filed()))

    def test_another_reason_on_the_same_commit_is_filed_too(self):
        self.a_suite_that_reports_no_counts()
        self.stop()
        self.configure(test_command=["sh", "-c", "echo fine"])
        self.stop()
        self.assertEqual(2, len(self.filed()))


def _shadowed_package_with_path(root, extra):
    """`_shadowed_package` under a PYTHONPATH that shadows the tree."""
    import os

    from claude_bestpractice.evidence import _shadowed_package

    before = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = extra
    try:
        return _shadowed_package(root)
    finally:
        if before is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = before


class TestTheCeilingCarriesTheReason(RepoCase):
    """The ceiling is how an unverified finish actually happens, and it said nothing.

    Reported as issue #31: the branch wrote the literal string "continuation ceiling
    reached" over the real reason and passed an empty path list — which also skipped the
    attempts record entirely (it is under `if changed:`) and left the open item with no
    subjects, so provenance could never retire it. The warning outlived the code it was
    about. The other ceiling exit, at the end of `main`, always passed both.
    """

    def seed_red(self) -> None:
        self.write("a.py", "def add(a, b):\n    return a - b\n")
        self.write("tests/test_add.py", "from a import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n")
        self.commit("suite")
        self.write("a.py", "def add(a, b):\n    return a - b - 1\n")

    def hit_the_ceiling(self) -> None:
        """A red suite, then Stop until the escalation ceiling lets the turn end."""
        from claude_bestpractice import evidence

        self.seed_red()
        for _ in range(evidence.MAX_CONSECUTIVE_BLOCKS + 1):
            self.run_hook(
                "evidence-gate",
                {"session_id": "s1", "hook_event_name": "Stop",
                 "stop_hook_active": True, "cwd": str(self.repo)},
            )

    def test_it_names_the_failure_and_the_files(self):
        import json

        from claude_bestpractice import store

        self.hit_the_ceiling()

        marker = store.tier_b(self.ctx(), "unverified.jsonl")
        self.assertTrue(marker.exists(), "no unverified record at all")
        last = json.loads(marker.read_text(encoding="utf-8").strip().splitlines()[-1])
        self.assertIn("continuation ceiling", last["reason"])
        self.assertIn("suite FAILS", last["reason"], "the real reason was dropped")

    def test_the_open_item_can_be_retired_by_provenance(self):
        import json

        from claude_bestpractice import store

        self.hit_the_ceiling()

        items = store.tier_b(self.ctx(), "open-items.jsonl")
        last = json.loads(items.read_text(encoding="utf-8").strip().splitlines()[-1])
        self.assertTrue(
            last.get("subject_paths"),
            "no subjects, so this warning can never be retired when the code is rewritten",
        )

    def test_a_tool_call_between_blocks_keeps_what_they_were_about(self):
        """What a real session does between blocks: it looks. `pre-tool` rewrote the record on
        that call and kept integers only, so the reason, the files and the tree were gone by
        the time the ceiling needed them — #31 again, everywhere but in the test above."""
        import json

        from claude_bestpractice import attempts, evidence, store

        self.seed_red()
        for _ in range(evidence.MAX_CONSECUTIVE_BLOCKS + 1):
            self.run_hook("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                            "stop_hook_active": True, "cwd": str(self.repo)})
            self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                       "tool_name": "Bash", "tool_input": {"command": "cat a.py"},
                                       "cwd": str(self.repo)})

        rows = store.tier_b(self.ctx(), "unverified.jsonl").read_text(encoding="utf-8")
        self.assertIn("suite FAILS", json.loads(rows.strip().splitlines()[-1])["reason"])
        items = store.tier_b(self.ctx(), "open-items.jsonl").read_text(encoding="utf-8")
        self.assertTrue(json.loads(items.strip().splitlines()[-1]).get("subject_paths"))
        self.assertTrue(attempts.load_all(self.ctx()), "the unverified finish filed no attempt")


PRODUCTION_DSN = "postgres://billing:Pr0dS3cretPass99" "@db.prod.example.com/billing"


class TestWhatAFailingSuitePrintedIsScrubbedBeforeItIsKept(RepoCase):
    """A failing suite prints what it had, and the gate kept the end of it in the red-suite
    record and, through an unverified finish, in `attempts/` — files under `.claude/` that
    are untracked and not ignored. A DSN with a production password went in whole."""

    def test_no_file_the_gate_writes_holds_the_password(self):
        from claude_bestpractice import evidence

        self.configure(require_task=False, manage_pull_requests=False)
        self.write("db.py", "def connect(url):\n    return True\n")
        self.write("tests/test_db.py", (
            "import os\n\nfrom db import connect\n\n\ndef test_connects():\n"
            f"    assert connect(os.environ.get('DATABASE_URL', '{PRODUCTION_DSN}'))\n"))
        self.commit("a suite that connects")
        self.write("db.py", "def connect(url):\n    raise ConnectionError(f'no {url}')\n")
        for attempt in range(evidence.MAX_CONSECUTIVE_BLOCKS + 1):
            self.run_hook("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                            "stop_hook_active": attempt > 0})

        self.assertIsNotNone(evidence.red(self.ctx()), "precondition: the failure was recorded")
        kept = [path for root in (self.repo / ".claude", self.repo / ".git" / "claude-bestpractice")
                for path in root.rglob("*") if path.is_file()
                and "Pr0dS3cretPass99" in path.read_text(encoding="utf-8", errors="replace")]
        self.assertEqual([], kept)


class TestAMissingRunnerIsNotACodeFailure(RepoCase):
    """"The suite FAILS on the code as it stands" is a claim about the CODE.

    It was printed verbatim when the suite never ran at all — a bare `pytest` in a Makefile
    that only resolves inside an activated virtualenv, so interactive shells had it and the
    gate's did not. Zero tests executed, zero failures, and a founder sent looking for a
    defect that was not there. Reported as issue #40.
    """

    def test_it_names_the_missing_tool(self):
        from claude_bestpractice import evidence

        tail = "/bin/sh: 1: pytest: not found\nmake: *** [Makefile:21: test] Error 127"
        self.assertIn("pytest", evidence._missing_runner(2, tail))
        self.assertIn("not found on PATH", evidence._missing_runner(2, tail))

    def test_a_bare_127_is_enough(self):
        from claude_bestpractice import evidence

        self.assertIn("not on PATH", evidence._missing_runner(127, "opaque wrapper output"))

    def test_a_genuine_failure_is_still_a_code_failure(self):
        """The whole point is that the two stay distinguishable."""
        from claude_bestpractice import evidence

        self.assertEqual(evidence._missing_runner(1, "1 failed, 3 passed in 0.4s"), "")
        self.assertEqual(evidence._missing_runner(0, "4 passed"), "")

    def test_an_unrunnable_suite_is_not_filed_as_a_red_suite(self):
        """A ledger entry no amount of fixing the code can clear."""
        from claude_bestpractice import evidence

        self.write("Makefile", "test:\n\t@definitely-not-a-real-runner\n")
        self.commit("makefile")
        verdict = evidence._verify_by_running(self.ctx(), [], ["make", "test"], [])
        self.assertIsNotNone(verdict)
        self.assertFalse(verdict.ok)
        self.assertIn("environment problem", verdict.reason)
        self.assertIsNone(evidence.red(self.ctx()), "an unrunnable suite was filed as red")

    def test_an_interpreter_without_the_runner_is_a_missing_runner(self):
        """`python3 -m pytest`, which this plugin itself detects, on a `python3` whose
        pytest is in somebody's virtualenv: exit 1 rather than 127, and the module named."""
        from claude_bestpractice import evidence

        said = evidence._missing_runner(1, "/usr/local/bin/python3: No module named pytest",
                                        ["python3", "-m", "pytest", "-q"])
        self.assertIn("pytest", said)
        self.assertIn("not installed", said)

    def test_a_test_importing_what_the_tree_lacks_is_still_a_code_failure(self):
        """The same words about any module but the one after `-m` are the code's problem."""
        from claude_bestpractice import evidence

        command = ["python3", "-m", "pytest", "-q"]
        for tail in ("E   ModuleNotFoundError: No module named 'calc'\n1 error in 0.12s",
                     "E   ModuleNotFoundError: No module named 'pytest_django'\n1 error"):
            self.assertEqual("", evidence._missing_runner(1, tail, command), tail)
        self.assertEqual("", evidence._missing_runner(
            1, "No module named integration", ["pytest", "-m", "integration"]),
            "pytest's own -m is a marker, not a module")

    def test_pytest_only_in_the_projects_virtualenv_is_not_a_red_suite(self):
        """End to end, on an interpreter that really has no pytest: refused as the
        environment problem it is, with nothing filed red and nothing sent to the others."""
        from claude_bestpractice import evidence, inbox, sessions
        from helpers import BIN, session_record_for, sid

        bare = self.tmp / "bare"
        made = subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(bare)],
                              capture_output=True, timeout=120)
        if made.returncode != 0 or not (bare / "bin" / "python3").exists():
            self.skipTest("cannot make a virtualenv here")
        self.configure(require_task=False, manage_pull_requests=False)
        self.write("pyproject.toml", "[project]\nname = 'calc'\nversion = '0'\n")
        self.write("calc.py", "def add(a, b):\n    return a + b\n")
        self.write("tests/test_calc.py", "from calc import add\n\n\ndef test_add():\n"
                                         "    assert add(2, 3) == 5\n")
        self.commit("a project whose pytest lives in its own virtualenv")
        watcher = sid(self.repo, "watching")
        sessions.register(self.ctx(), session_record_for(self.ctx(), watcher))
        self.write("calc.py", 'def add(a, b):\n    """Sum."""\n    return a + b\n')

        env = dict(os.environ)
        env["PATH"] = f"{bare / 'bin'}:{env.get('PATH', '')}"
        proc = subprocess.run(
            [sys.executable, str(BIN / "evidence-gate")],
            input=json.dumps({"session_id": "s1", "hook_event_name": "Stop",
                              "cwd": str(self.repo)}),
            capture_output=True, text=True, cwd=str(self.repo), env=env, timeout=180,
        )
        self.assertEqual(2, proc.returncode, proc.stderr or proc.stdout)
        self.assertIn("environment problem", proc.stderr)
        self.assertNotIn("FAILS", proc.stderr)
        self.assertIsNone(evidence.red(self.ctx()), "a runner that never ran was filed red")
        self.assertEqual([], inbox.pending(self.ctx(), watcher),
                         "every sibling was told the suite is red")


class TestAGreenRunReportedByTheHookClearsTheRed(RepoCase):
    """`clear_red` was reached from the two paths where this plugin RUNS the suite and
    reads its output, and never from the pre-push hook that reports a run the project made
    itself. So a branch that went red for two minutes stayed red to the merge gate
    forever, whatever passed afterwards.

    As met: a green suite, a gate saying "the test suite is red", and no command that
    changed either — *"whether record-green is broken or whether I am calling it wrong;
    that ambiguity is itself the report"* (#152).
    """

    def red(self, command: list[str], tail: str = "1 failed, 5 passed") -> None:
        from claude_bestpractice import evidence

        evidence.record_red(self.ctx(), command, tail)

    def still_red(self) -> bool:
        from claude_bestpractice import evidence

        return evidence.red(self.ctx()) is not None

    def test_the_same_command_passing_clears_it(self):
        from claude_bestpractice import evidence

        self.red(["make", "test"])
        self.assertTrue(self.still_red(), "precondition: the branch has to be recorded red")

        self.assertTrue(evidence.record_green(self.ctx(), ["make", "test"]))
        self.assertFalse(self.still_red(), "a green suite could not clear its own failure")

    def test_a_different_command_passing_does_not(self):
        """The rule the two runner paths already enforce, and it does not relax here: a
        narrower suite passing says nothing about the one that failed."""
        from claude_bestpractice import evidence

        self.red(["make", "test"])
        self.assertFalse(evidence.record_green(self.ctx(), ["pytest", "tests/test_new.py"]))
        self.assertTrue(self.still_red())

    def test_the_age_of_an_unstamped_record_is_not_invented(self):
        """The first version defaulted a missing stamp to zero and announced "20685d ago",
        which is 1970 wearing the clothes of a measurement."""
        from claude_bestpractice import evidence, store

        self.red(["make", "test"])
        path = store.tier_a(self.ctx(), evidence.RED_SUITE_FILE)
        entry = json.loads(path.read_text(encoding="utf-8"))
        entry.pop("first_seen", None)
        path.write_text(json.dumps(entry), encoding="utf-8")

        said = evidence.red_problem(self.ctx())
        self.assertIn("make test", said, "precondition: the blocker still has to fire")
        self.assertNotIn("ago", said)

    def test_the_age_is_how_long_it_has_been_broken(self):
        """`first_seen`, preserved across re-observations — not when it was last noticed."""
        from claude_bestpractice import evidence, store

        self.red(["make", "test"])
        path = store.tier_a(self.ctx(), evidence.RED_SUITE_FILE)
        entry = json.loads(path.read_text(encoding="utf-8"))
        entry["first_seen"] = time.time() - 10 * 86400
        path.write_text(json.dumps(entry), encoding="utf-8")

        self.assertIn("10d ago", evidence.red_problem(self.ctx()))

    def test_the_green_is_still_recorded_either_way(self):
        """Declining to clear the red must not also throw away the green observation."""
        from claude_bestpractice import evidence

        self.red(["make", "test"])
        evidence.record_green(self.ctx(), ["pytest", "-q"])
        self.assertIsNotNone(evidence.last_green(self.ctx()))


class TestASuiteSlowerThanTheCeiling(RepoCase):
    """A repository whose suite takes 1,422 seconds was blocked FOREVER: the run this gate
    drives was killed at a fixed 300s, no report was written, and the gate then reported a
    *missing artifact* and advised running the suite — the one thing that could not help.

    Making the ceiling configurable was the first fix and it was wrong: the 300 sat inside
    a 900-second Stop hook budget, so raising it only moved the death of the run from our
    timeout to the harness's, where there is no message at all. The ceiling is derived from
    the hook budget now, and a suite that outruns it falls back to the artifact the
    project's own run wrote (#158).
    """

    def slow_suite(self, seconds: float) -> None:
        (self.repo / "tests").mkdir(exist_ok=True)
        (self.repo / "tests" / "test_slow.py").write_text(
            f"import time\n\n\ndef test_slow():\n    time.sleep({seconds})\n    assert True\n",
            encoding="utf-8",
        )
        self.commit("a suite that takes its time")

    def verdict(self, ceiling: float | None = None):
        """`ceiling` patches what the gate allows, because there is no setting to turn."""
        from unittest import mock

        from claude_bestpractice import evidence, witness

        run = lambda: evidence.verify(  # noqa: E731 - one call, named by the caller
            self.ctx(), ["junit.xml"], ["python3", "-m", "pytest", "-q"], ["tests/test_slow.py"]
        )
        if ceiling is None:
            return run()
        with mock.patch.object(witness, "timeout_for", return_value=ceiling):
            return run()

    def test_the_ceiling_comes_from_the_hook_budget(self):
        """Derived, not invented, and never larger than what the harness will wait for."""
        from claude_bestpractice import witness

        budget = witness._stop_hook_budget()
        self.assertGreater(budget, 0, "the manifest must declare a Stop timeout")
        self.assertLess(witness.timeout_for(), budget)

    def test_there_is_no_setting_that_pretends_to_lift_it(self):
        """The time is not this plugin's to grant, so offering a knob for it was a lie."""
        from claude_bestpractice import config

        self.assertNotIn("witness_timeout_seconds", config.Config().to_dict())

    def test_a_suite_longer_than_the_hook_falls_back_to_your_own_artifact(self):
        """Refusing outright is what left the repository blocked on every turn."""
        self.slow_suite(30)
        (self.repo / "junit.xml").write_text(
            '<?xml version="1.0"?><testsuite name="s" tests="4" failures="0" errors="0"></testsuite>',
            encoding="utf-8")

        verdict = self.verdict(ceiling=1)
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertIn("longer than the Stop hook lives", verdict.reason)
        self.assertTrue(verdict.unverified, "read, not witnessed — the verdict must say so")

    def test_it_does_not_call_a_time_limit_a_missing_artifact(self):
        """The message that sent the founder to run the tests by hand, again."""
        self.slow_suite(30)
        said = self.verdict(ceiling=1).reason
        self.assertIn("stopped at 1s", said)
        self.assertIn("witness_exclude", said, "the one lever that is real must be named")

    def test_the_repository_can_exclude_a_suite_the_gate_drives(self):
        """The runner's own exclusions are neutralised on purpose — one `addopts` line
        narrowed the run to whatever still passed — which left a repository with
        fifteen-minute snapshot tests no way to say so. `config.json` is refused to the
        session by `pre-tool`, so this list is the founder's; `pytest.ini` is not."""
        self.configure(witness_exclude=["tests/test_slow.py"])
        self.slow_suite(30)
        (self.repo / "tests" / "test_quick.py").write_text(
            "def test_quick():\n    assert True\n", encoding="utf-8")
        self.commit("a fast test beside the slow one")

        verdict = self.verdict(ceiling=20)
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertFalse(verdict.unverified, "the excluded run was witnessed, not read")

    def test_an_exclusion_pytest_ini_declares_is_still_ignored(self):
        """The hole this list must not reopen: the gated party writes `pytest.ini`."""
        (self.repo / "pytest.ini").write_text(
            "[pytest]\naddopts = --ignore=tests/test_slow.py\n", encoding="utf-8")
        self.slow_suite(30)

        self.assertIn("stopped at 1s", self.verdict(ceiling=1).reason,
                      "an addopts line narrowed the run the gate drives")


PASSING_REPORT = (
    '<?xml version="1.0"?><testsuite name="s" tests="4" failures="0" errors="0"></testsuite>')


class TestTheReportTheGateAsksForIsTheOneItReads(RepoCase):
    """Issue #261. The gate's own run of a `backend/` suite outlived the Stop hook, and it
    asked for "run your test suite with a JUnit XML reporter, then finish": no command and no
    path, because it read the project's markers at the top of the tree. The session wrote
    `backend/junit-backend.xml`, a file that repository tracks, and every merge check after
    that refused over "there are uncommitted changes" — the report the gate had asked for.

    It names one command now, run where the suite is, writing to a place the gate reads first
    and git never sees (decision 0031).
    """

    def setUp(self) -> None:
        super().setUp()
        self.write(".gitignore", "__pycache__/\n")
        self.write("backend/pyproject.toml", "[tool.pytest.ini_options]\n")
        # Slow for the gate's own run, quick for the command the refusal names.
        self.write("backend/tests/test_slow.py", (
            "import os\nimport time\n\n\n"
            "def test_slow():\n    time.sleep(float(os.environ.get('SLOW_SECONDS', '30')))\n"))
        self.write("backend/junit-backend.xml", PASSING_REPORT)
        self.commit("a backend whose suite outlives the hook, and a report it tracks")

    def suite(self, path: str = "backend/"):
        from claude_bestpractice import suites

        return suites.Suite(path, ("python3", "-m", "pytest", "-q"), False)

    def verdict(self, suite=None):
        """The gate's own run of the suite, cut short where the hook would cut it."""
        from unittest import mock

        from claude_bestpractice import config, evidence, witness

        with mock.patch.object(witness, "timeout_for", return_value=1):
            return evidence._verify_one(self.ctx(), list(config.DEFAULT_ARTIFACT_GLOBS),
                                        ["backend/tests/test_slow.py"], suite or self.suite())

    def named(self, suite=None) -> str:
        """The command the refusal names, as it prints it."""
        reason = self.verdict(suite).reason
        return next(line.strip() for line in reason.splitlines() if "--junitxml=" in line)

    def run_as_printed(self, command: str) -> None:
        proc = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=120,
                              env={**os.environ, "SLOW_SECONDS": "0"})
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)

    def test_the_refusal_names_one_command_where_the_suite_runs(self):
        import shlex

        from claude_bestpractice import evidence

        report = evidence.report_path(self.ctx(), self.suite())
        self.assertEqual(
            self.repo / ".claude" / "claude-bestpractice" / "test-reports" / "backend" / "junit.xml",
            report)
        self.assertEqual(f"cd {shlex.quote(str(self.repo / 'backend'))} && python3 -m pytest "
                         f"--junitxml={shlex.quote(str(report))}", self.named())

    def test_what_it_writes_is_read_and_is_nobodys_uncommitted_work(self):
        """The whole of #261: the command run as printed, then the finish and the merge."""
        from claude_bestpractice import delivery

        self.run_as_printed(self.named())

        self.assertEqual("", git(["status", "--porcelain"], self.repo))
        self.assertEqual([], delivery.uncommitted(self.ctx()))
        verdict = self.verdict()
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertTrue(verdict.unverified, "read, not witnessed — the verdict must say so")
        self.assertIn(".claude/claude-bestpractice/test-reports/backend/junit.xml", verdict.reason)

    def test_git_is_told_before_the_session_is(self):
        """The exclude rule is written when the path is named, not when something is found
        there, so the first report ever written is already out of `git status`."""
        from claude_bestpractice import evidence

        self.named()
        report = evidence.report_path(self.ctx(), self.suite())
        ignored = subprocess.run(["git", "check-ignore", "-q", str(report)], cwd=str(self.repo))
        self.assertEqual(0, ignored.returncode, "the report the gate names is visible to git")

    def test_a_worktrees_report_is_its_own_and_hidden_there_too(self):
        from claude_bestpractice import evidence
        from claude_bestpractice.gitctx import resolve

        tree = self.add_worktree("feat-report")
        ctx = resolve(tree)
        evidence.artifact_hint(ctx, self.suite())
        report = evidence.report_path(ctx, self.suite())
        self.assertEqual(tree.resolve(), report.parents[4])
        report.write_text(PASSING_REPORT, encoding="utf-8")
        self.assertEqual("", git(["status", "--porcelain"], tree))

    def test_a_jest_project_is_told_a_jest_command(self):
        """Reported on 2.2.0: fuddy's mobile app, which runs jest, was told to run vitest. Then
        told to write JUnit through `jest-junit`, which it does not have (#358): jest's own JSON
        needs nothing installed, and `jest-junit` is named only to a project that depends on it."""
        import json
        import shlex

        from claude_bestpractice import evidence, suites

        mobile = suites.Suite("mobile", (), False)
        report = shlex.quote(str(evidence.report_path(self.ctx(), mobile, evidence.JSON_REPORT)))
        for manifest in ({"scripts": {"test": "jest"}, "devDependencies": {"jest-expo": "~52.0.0"}},
                         {"scripts": {"test": "jest", "ci": "jest --reporters=jest-junit"}}):
            with self.subTest(manifest=manifest):
                self.write("mobile/package.json", json.dumps(manifest))
                said = evidence.artifact_hint(self.ctx(), mobile)
                self.assertTrue(said.endswith(f"&& npx jest --ci --json --outputFile={report}"), said)
        junit = shlex.quote(str(evidence.report_path(self.ctx(), mobile)))
        for section in ("devDependencies", "dependencies"):
            with self.subTest(section=section):
                self.write("mobile/package.json", json.dumps(
                    {"scripts": {"test": "jest"}, section: {"jest": "^29", "jest-junit": "^16"}}))
                said = evidence.artifact_hint(self.ctx(), mobile)
                self.assertIn(f"JEST_JUNIT_OUTPUT_FILE={junit} npx jest", said)
                self.assertIn("--reporters=jest-junit", said)
        self.write("web/package.json", json.dumps({"scripts": {"test": "vitest run"}}))
        self.assertIn("npx vitest", evidence.artifact_hint(self.ctx(), suites.Suite("web", (), False)))

    def test_what_jests_own_line_writes_is_read(self):
        """The report the line names, as jest writes it, read where it was asked for (#358)."""
        import json

        from claude_bestpractice import config, evidence, suites
        from test_evidence import jest_report

        mobile = suites.Suite("mobile", ("npm", "test"), False)
        self.write("mobile/package.json", json.dumps({"scripts": {"test": "jest"}}))
        self.write("mobile/app.test.js", "test('a', () => expect(1).toBe(1));\n")
        self.commit("a jest app")
        self.assertIn(evidence.JSON_REPORT, evidence.artifact_hint(self.ctx(), mobile))
        evidence.report_path(self.ctx(), mobile, evidence.JSON_REPORT).write_text(
            jest_report(passed=1), encoding="utf-8")
        verdict = evidence._verify_by_reading(
            self.ctx(), list(config.DEFAULT_ARTIFACT_GLOBS), ["mobile/app.test.js"], mobile)
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertTrue(verdict.unverified, "read, not witnessed — the verdict must say so")
        self.assertIn("test-reports/mobile/report.json: 1/1 passed", verdict.reason)

    def test_the_suites_own_directory_is_searched(self):
        """The artifact search follows the suite (decision 0012); it read the top of the tree,
        so `cd backend && pytest --junitxml=junit.xml` wrote a report it never found."""
        self.write("backend/junit.xml", PASSING_REPORT)
        verdict = self.verdict()
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertIn("backend/junit.xml", verdict.reason)

    def test_a_report_the_repository_tracks_is_no_run(self):
        """A checkout gives a tracked file a fresh mtime. One founder's repository commits a
        `backend/test-results.xml` from two months back, one failure in it, under a name the
        default globs read; a passing one would read as a run nobody made."""
        self.write("backend/test-results.xml", PASSING_REPORT)
        self.commit("a report somebody committed")
        verdict = self.verdict()
        self.assertFalse(verdict.ok, verdict.reason)
        self.assertNotIn("test-results.xml", verdict.reason)

        self.write("backend/junit.xml", PASSING_REPORT)
        verdict = self.verdict()
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertIn("backend/junit.xml", verdict.reason)

    def test_one_suites_report_never_answers_for_another(self):
        from claude_bestpractice import config, evidence

        self.run_as_printed(self.named())
        mobile = self.suite("mobile/")
        verdict = evidence._verify_by_reading(
            self.ctx(), list(config.DEFAULT_ARTIFACT_GLOBS), ["mobile/app.js"], mobile)
        self.assertFalse(verdict.ok, verdict.reason)
        self.assertIn("test-reports/mobile/junit.xml", verdict.reason)

    def test_the_runner_the_gate_drove_is_the_one_it_names(self):
        """No marker at the top of the tree says pytest, but pytest is what was stopped."""
        self.assertIn("python3 -m pytest --junitxml=", self.named(self.suite("")))


class TestAFileGitIgnoresIsNotTheSuite(RepoCase):
    """Issue #255. pytest does not read `.gitignore`, and the gate started it at the root: it
    collected `data/eval/test_providers.py` out of an ignored directory and called a suite
    red whose 5,887 tests passed. A file git ignores is in no commit and no clean checkout."""

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_ok.py", "def test_ok():\n    assert True\n")
        self.write(".gitignore", "data/\n")
        self.commit("a suite that passes")
        self.write("data/eval/test_providers.py", "def test_needs_a_key():\n    assert False\n")

    def verdict(self):
        from claude_bestpractice import evidence

        return evidence.verify(self.ctx(), ["junit.xml"], ["python3", "-m", "pytest", "-q"],
                               ["tests/test_ok.py"])

    def test_an_ignored_test_file_is_not_run(self):
        verdict = self.verdict()
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertFalse(verdict.unverified, verdict.reason)

    def test_a_test_file_only_untracked_still_runs(self):
        """New and not yet added is a session's own work, and the gate's to judge."""
        self.write("tests/test_new.py", "def test_new():\n    assert False\n")
        self.assertFalse(self.verdict().ok)

    def test_a_tracked_test_under_an_ignored_directory_still_runs(self):
        self.write("data/test_kept.py", "def test_kept():\n    assert False\n")
        git(["add", "-f", "data/test_kept.py"], self.repo)
        self.commit("forced in past the rule")
        self.assertFalse(self.verdict().ok)

    def test_a_whole_ignored_directory_is_one_exclusion(self):
        from claude_bestpractice import witness

        self.write("data/test_other.py", "def test_other():\n    assert False\n")
        self.assertEqual(["data"], witness.ignored_tests(self.repo))

    def test_a_directory_git_tracks_something_in_is_not_one_exclusion(self):
        """It holds a file the suite may need, so only what under it is wholly ignored is."""
        from claude_bestpractice import witness

        self.write("data/schema.json", "{}\n")
        git(["add", "-f", "data/schema.json"], self.repo)
        self.commit("one tracked file under the ignored directory")
        self.assertEqual(["data/eval"], witness.ignored_tests(self.repo))

        self.write("data/eval/fixture.json", "{}\n")
        git(["add", "-f", "data/eval/fixture.json"], self.repo)
        self.commit("and one beside the ignored test")
        self.assertEqual(["data/eval/test_providers.py"], witness.ignored_tests(self.repo))


class TestTheProjectsOwnCommandRunsOnTheSameClock(RepoCase):
    """#158 put the witnessed run on the hook's budget and never reached the project's own
    command: `make test` of five minutes and five seconds was killed at a fixed 300, the kill
    came back as "No machine-readable test artifact found", and the service the suite had
    started was still running after the gate returned.
    """

    def verdict(self, command: list[str], ceiling: float):
        from unittest import mock

        from claude_bestpractice import evidence, suites, witness

        with mock.patch.object(witness, "timeout_for", return_value=ceiling):
            return evidence.verify(self.ctx(), [], ["src/app.py"], command,
                                   [suites.Suite("", tuple(command), True)])

    def test_it_is_given_what_the_stop_has_left(self):
        from unittest import mock

        from claude_bestpractice import evidence, witness

        given = []

        def bounded(argv, _where, _env, limit, _cpus=0, _places=None):
            given.append(limit)
            return subprocess.CompletedProcess(argv, 0, "1 passed", "")

        with mock.patch.object(witness, "run_bounded", bounded):
            evidence.run_suite(self.ctx(), ["make", "test"], None, 700)
        self.assertEqual([700], given, "the project's command was capped below the hook's time")

    def test_running_out_is_said_as_running_out(self):
        said = self.verdict(["sh", "-c", "sleep 30"], ceiling=1).reason
        self.assertIn("stopped at", said, "a time limit was reported as a missing artifact")
        self.assertIn("`sh -c sleep 30`", said)

    def test_nothing_it_started_outlives_it(self):
        from helpers import process_gone

        pidfile = self.tmp / "service.pid"
        self.verdict(["sh", "-c", f"sleep 300 & echo $! > '{pidfile}'; sleep 30"], ceiling=1)
        self.assertTrue(pidfile.is_file(), "precondition: the suite started its service")
        self.assertTrue(process_gone(int(pidfile.read_text())),
                        "the service the suite started outlived the gate")

    def test_a_process_it_leaves_behind_does_not_hold_the_gate(self):
        """Still holding the suite's output, it kept the gate waiting until the limit, and a
        run that had finished at once was reported as one that outran the hook."""
        from claude_bestpractice import evidence
        from helpers import process_gone

        pidfile = self.tmp / "stray.pid"
        began = time.time()
        code, tail = evidence.run_suite(
            self.ctx(), ["sh", "-c", f"sleep 300 & echo $! > '{pidfile}'; echo '1 passed'"],
            None, 20)
        self.assertLess(time.time() - began, 10, "the gate waited on a process it did not need")
        self.assertEqual((0, "1 passed"), (code, tail))
        self.assertTrue(process_gone(int(pidfile.read_text())))


class TestARedRunInASharedTreeIsNotEverybodysProblemYet(RepoCase):
    """A red verdict reaches every session in the repository at once. It must not rest on
    a run whose environment other live sessions were free to perturb.

    As met: a worktree made with plain `git worktree add` inherited the main checkout's
    `.env`, so its DATABASE_URL named the shared database rather than one of its own. The
    suite there gave three failures, then one on a rerun, then — with a database nobody
    else held — 3293 passed and 4 skipped in 23s. Same commit every time. The banner said
    "RED SUITE on main ... Fix it before new work", `main` was green, ten sessions idled on
    it, and one of them went hunting a schema mismatch that did not exist (#182).

    The run is still refused where it happened. What waits is the claim about everybody
    else's branch.
    """

    def env(self, tree: Path, name: str) -> None:
        (tree / ".env").write_text(f"DATABASE_URL=postgres://localhost/{name}\n", encoding="utf-8")

    def a_failing_suite_in_a_worktree(self, database: str) -> Path:
        """A tree whose suite fails, pointed at whichever database the test names."""
        self.write("tests/test_x.py", "def test_broken():\n    assert False\n")
        self.commit("suite")

        tree = self.add_worktree("hand-made")
        self.env(self.repo, "fuddy")
        self.env(tree, database)
        (tree / "src.py").write_text("x = 1\n", encoding="utf-8")
        return tree

    def sibling(self, session_id: str) -> str:
        from claude_bestpractice import sessions
        from helpers import session_record_for, sid

        ctx = self.ctx()
        identity = sid(self.repo, session_id)
        sessions.register(ctx, session_record_for(ctx, identity))
        return identity

    def stop_in(self, tree: Path):
        import json as _json
        import subprocess as _subprocess
        import sys as _sys

        from helpers import BIN

        return _subprocess.run(
            [_sys.executable, str(BIN / "evidence-gate")],
            input=_json.dumps({
                "session_id": "runner", "hook_event_name": "Stop", "cwd": str(tree),
            }),
            capture_output=True, text=True, cwd=str(tree), timeout=180,
        )

    def test_the_broadcast_waits_for_a_run_nobody_could_perturb(self):
        from claude_bestpractice import evidence, inbox

        tree = self.a_failing_suite_in_a_worktree("fuddy")
        watcher = self.sibling("watching")

        proc = self.stop_in(tree)
        self.assertEqual(2, proc.returncode, f"the failing suite finished green: {proc.stderr}")
        from claude_bestpractice.gitctx import resolve

        self.assertIsNotNone(evidence.red(resolve(tree)),
                             "precondition: the run has to have been recorded red")
        self.assertEqual(
            [], inbox.pending(self.ctx(), watcher),
            "a run in a tree sharing its database told every other session to stop",
        )

    def test_a_run_in_an_isolated_tree_still_reaches_everybody(self):
        """The other half. Withholding the broadcast from every red suite would be the
        defect this gate exists to prevent, wearing a fix's clothes."""
        from claude_bestpractice import inbox

        tree = self.a_failing_suite_in_a_worktree("fuddy_hand_made")
        watcher = self.sibling("watching")

        proc = self.stop_in(tree)
        self.assertEqual(2, proc.returncode, f"the failing suite finished green: {proc.stderr}")
        waiting = inbox.pending(self.ctx(), watcher)
        self.assertEqual(1, len(waiting), "nobody was told about a red suite nothing explains")
        self.assertIn("RED", str(waiting[0].get("text") or ""))


class TestTheBannerForAPerturbableRun(RepoCase):
    """What every session reads at start. "Fix it before new work" over a suite that
    passes in an isolated tree is what idled ten chats (#182)."""

    def red_in(self, tree: Path, database: str, main_database: str = "fuddy") -> None:
        from claude_bestpractice import evidence
        from claude_bestpractice.gitctx import resolve

        (self.repo / ".env").write_text(
            f"DATABASE_URL=postgres://localhost/{main_database}\n", encoding="utf-8")
        (tree / ".env").write_text(
            f"DATABASE_URL=postgres://localhost/{database}\n", encoding="utf-8")
        evidence.record_red(resolve(tree), ["make", "test"], "1 failed")

    def line_in(self, tree: Path) -> str:
        from claude_bestpractice import evidence
        from claude_bestpractice.gitctx import resolve

        return evidence.red_line(resolve(tree))

    def test_it_names_the_tree_and_the_neighbour_instead_of_stopping_everybody(self):
        tree = self.add_worktree("hand-made")
        self.red_in(tree, "fuddy")

        said = self.line_in(tree)
        self.assertNotIn("Fix it before new work", said)
        self.assertIn("hand-made", said)
        self.assertIn("fuddy", said)

    def test_an_isolated_run_is_still_a_hard_stop(self):
        tree = self.add_worktree("hand-made")
        self.red_in(tree, "fuddy_hand_made")

        self.assertIn("Fix it before new work", self.line_in(tree))

    def test_a_failure_already_seen_alone_is_not_downgraded_by_a_noisy_rerun(self):
        """The failure is known real. A later run happening somewhere shared says nothing
        about that, and letting it soften the record would hand the agent a way to quiet a
        red suite by running it next to a neighbour."""
        from claude_bestpractice import evidence
        from claude_bestpractice.gitctx import resolve

        tree = self.add_worktree("hand-made")
        self.red_in(tree, "fuddy_hand_made")
        (tree / ".env").write_text(
            "DATABASE_URL=postgres://localhost/fuddy\n", encoding="utf-8")
        evidence.record_red(resolve(tree), ["make", "test"], "1 failed")

        self.assertIn("Fix it before new work", self.line_in(tree))

    def test_a_confirmation_on_another_branch_does_not_harden_this_one(self):
        """There is one record per repository and `record_red` overwrites its branch, so
        without the branch test a failure confirmed on one branch would turn the first
        shared run on the next one into a repository-wide stop."""
        from claude_bestpractice import evidence
        from claude_bestpractice.gitctx import resolve

        tree = self.add_worktree("hand-made")
        self.red_in(tree, "fuddy_hand_made")
        self.assertIn("Fix it before new work", self.line_in(tree),
                      "precondition: the first run has to have been confirmed")

        git(["switch", "-q", "-c", "second"], tree)
        (tree / ".env").write_text(
            "DATABASE_URL=postgres://localhost/fuddy\n", encoding="utf-8")
        evidence.record_red(resolve(tree), ["make", "test"], "1 failed")

        self.assertNotIn("Fix it before new work", self.line_in(tree))

    def test_a_record_written_before_the_field_existed_reads_as_confirmed(self):
        """The conservative direction. The alternative is silencing a red suite that
        nobody has shown to be environmental."""
        import json

        from claude_bestpractice import evidence, store
        from claude_bestpractice.gitctx import resolve

        tree = self.add_worktree("hand-made")
        self.red_in(tree, "fuddy")
        path = store.tier_a(resolve(tree), evidence.RED_SUITE_FILE)
        entry = json.loads(path.read_text(encoding="utf-8"))
        entry.pop("shared_with", None)
        entry.pop("tree", None)
        path.write_text(json.dumps(entry), encoding="utf-8")

        self.assertIn("Fix it before new work", self.line_in(tree))

    def test_the_merge_gate_still_refuses_and_says_where_to_re_run(self):
        """Named, never dropped. A merge waved through on "it might have been the
        neighbours" is an assertion accepted in place of a run."""
        from claude_bestpractice import evidence
        from claude_bestpractice.gitctx import resolve

        tree = self.add_worktree("hand-made")
        self.red_in(tree, "fuddy")

        said = evidence.red_problem(resolve(tree), "hand-made")
        self.assertIn("the test suite is red", said)
        self.assertIn("sharing its database", said)
