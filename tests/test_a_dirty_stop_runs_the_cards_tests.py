"""Card 0067, parts A and B: a Stop over a dirty tree runs the card's tests, and records nothing.

The whole suite is run where its answer is used: the Stop over a clean tree, the pre-push hook and
`claude-bp verify`. While the tree carries uncommitted work the Stop gate runs the card's tests
instead: the acceptance tests frozen for any card in this tree (`freeze.applying`) and the test
files changed since the session's baseline that are still on disk, less what the gate's own run
leaves out (`witness.left_out`). `evidence.the_cards_tests` names them, [] where the whole suite
is owed, and `evidence.verify(..., only=...)` runs them. Such a run writes no record of any kind:
no green, no red, no run, no run cut short. A red one still refuses the turn.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from helpers import RepoCase, git

from claude_bestpractice import config, evidence, freeze, plan, suites

# The card's tests: one sleeps as long as the environment says, so the founder can write while
# it runs.
CARD_TESTS = (
    "import os\nimport time\n\n\n"
    "def test_the_card_asks_for_this():\n"
    "    time.sleep(float(os.environ.get('CARD_TEST_SECONDS') or 0))\n\n\n"
    "def test_and_for_this():\n"
    "    assert 2 + 2 == 4\n"
)
ONE_MORE = "\n\ndef test_and_the_one_this_turn_added():\n    assert 'card'\n"
# A test the card never touches, broken on the trunk: only a run of the whole suite meets it.
BROKEN_ELSEWHERE = "def test_broken_where_this_card_never_went():\n    assert 1 == 2\n"
A_FAILING_CARD_TEST = "def test_the_card_is_not_done_yet():\n    assert 'done' == 'not done'\n"
# Four declarations, one of which pytest runs: two skipped by a mark, one deleted after it.
MOSTLY_SKIPPED = (
    "import pytest\n\n\n"
    "@pytest.mark.skip(reason='not now')\n"
    "def test_skipped_once():\n    assert False\n\n\n"
    "@pytest.mark.skip(reason='not now either')\n"
    "def test_skipped_twice():\n    assert False\n\n\n"
    "def test_deleted_below():\n    assert False\n\n\n"
    "del test_deleted_below\n\n\n"
    "def test_the_only_one_that_runs():\n    assert True\n"
)
# One declaration pytest expands to forty cases: past the ceiling a whole-tree count is held to.
PARAMETRISED = (
    "import pytest\n\n\n"
    "@pytest.mark.parametrize('n', range(40))\n"
    "def test_each_of_forty(n):\n    assert n >= 0\n"
)
PYTEST = ["python3", "-m", "pytest"]


def enqueued(text: str) -> str:
    """A message the founder sent while the session was busy, as the harness files it."""
    return json.dumps({"type": "queue-operation", "operation": "enqueue",
                       "timestamp": "2026-12-01T10:00:00.000Z", "sessionId": "s",
                       "content": text}) + "\n"


def appended_later(path: Path, text: str, after: float) -> threading.Timer:
    """`text` added to the end of `path` in `after` seconds, the way the harness appends."""
    def append() -> None:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(text)
    timer = threading.Timer(after, append)
    timer.start()
    return timer


class TestADirtyStopRunsTheCardsTests(RepoCase):
    """Through the Stop gate itself: what it runs over a dirty tree, what it says, and that it
    writes nothing a merge, a push or the board would read as the suite's state."""

    def setUp(self) -> None:
        super().setUp()
        self.configure(require_task=False, manage_pull_requests=False, test_command=PYTEST)
        self.write("app.py", "VERSION = 1\n")
        self.write("tests/test_card.py", CARD_TESTS)
        self.write("tests/test_elsewhere.py", BROKEN_ELSEWHERE)
        self.commit("a suite with a test broken where the card never goes")
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                        "source": "startup"})
        self.transcript = self.tmp / "transcript.jsonl"
        self.transcript.write_text("", encoding="utf-8")
        # The turn's work, uncommitted: product code and the card's test file.
        self.write("app.py", "VERSION = 2\n")
        self.write("tests/test_card.py", CARD_TESTS + ONE_MORE)

    def stop(self, card_seconds: float = 0, said: str = ""):
        timer = appended_later(self.transcript, enqueued(said), 1.0) if said else None
        proc = self.run_hook(
            "evidence-gate",
            {"session_id": "s1", "hook_event_name": "Stop", "stop_hook_active": False,
             "transcript_path": str(self.transcript)},
            env={**os.environ, "CARD_TEST_SECONDS": str(card_seconds)})
        if timer is not None:
            timer.join()
        return proc

    def test_it_runs_the_cards_tests_says_so_and_records_nothing(self):
        before = evidence.unproven(self.ctx())
        proc = self.stop()
        self.assertEqual(0, proc.returncode, "the whole suite ran: " + proc.stdout + proc.stderr)
        ran = re.search(r"ran the card's tests \((\d+) test", proc.stderr)
        self.assertIsNotNone(ran, proc.stderr)
        self.assertEqual(3, int(ran.group(1)), proc.stderr)
        self.assertIn("the whole suite runs at the Stop after a commit, and at push", proc.stderr)
        ctx = self.ctx()
        self.assertIsNone(evidence.red(ctx), "a test outside the card's was run")
        self.assertIsNone(evidence.last_run(ctx), "a run of the card's tests was recorded")
        self.assertFalse(evidence.green_covers_tree(ctx))
        self.assertEqual(before, evidence.unproven(ctx))

    def test_the_founder_writing_while_it_runs_leaves_no_record_either(self):
        began = time.monotonic()
        proc = self.stop(card_seconds=60, said="+merge")
        self.assertLess(time.monotonic() - began, 30, "the run went on while the founder waited")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        ctx = self.ctx()
        self.assertIsNone(evidence.last_run(ctx), "a stopped run of the card's tests was recorded")
        self.assertIsNone(evidence.cut_short(ctx))


class TestARunOfTheCardsTestsIsJudgedOnItsOwnFiles(RepoCase):
    """`evidence.verify(..., only=...)` over a dirty tree in which a test outside the card's is
    broken: anything but a run of the named files alone meets it."""

    def setUp(self) -> None:
        super().setUp()
        self.configure(test_command=PYTEST)
        self.write("app.py", "VERSION = 1\n")
        self.write("tests/test_card.py", CARD_TESTS)
        self.write("tests/test_elsewhere.py", BROKEN_ELSEWHERE)
        self.commit("a suite with a test broken where the card never goes")
        self.write("app.py", "VERSION = 2\n")

    def verify_the_card(self, text: str) -> evidence.Verdict:
        self.write("tests/test_card.py", text)
        ctx = self.ctx()
        changed = ["app.py", "tests/test_card.py"]
        cfg = config.load(ctx)
        return evidence.verify(ctx, changed, list(cfg.test_command),
                               suites.for_changes(ctx, cfg, changed), only=["tests/test_card.py"])

    def test_a_red_card_test_refuses_and_files_nothing(self):
        verdict = self.verify_the_card(A_FAILING_CARD_TEST)
        self.assertFalse(verdict.ok, verdict.reason)
        self.assertIn("test_the_card_is_not_done_yet", verdict.reason)
        ctx = self.ctx()
        self.assertIsNone(evidence.red(ctx), "a run of the card's tests filed a red record")
        self.assertIsNone(evidence.last_run(ctx))

    def test_declarations_skipped_or_deleted_in_a_named_file_fall_short(self):
        verdict = self.verify_the_card(MOSTLY_SKIPPED)
        self.assertTrue(verdict.unverified, verdict.reason)
        self.assertIsNone(evidence.last_run(self.ctx()))

    def test_a_parametrised_file_is_a_witnessed_pass(self):
        verdict = self.verify_the_card(PARAMETRISED)
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertFalse(verdict.unverified, verdict.reason)
        ctx = self.ctx()
        self.assertIsNone(evidence.last_run(ctx), "a run of the card's tests was recorded")
        self.assertFalse(evidence.green_covers_tree(ctx))


TWO_TESTS = "def test_one():\n    assert True\n\n\ndef test_two():\n    assert True\n"
THREE_TESTS = ("def test_three():\n    assert True\n\n\ndef test_four():\n    assert True\n\n\n"
               "def test_five():\n    assert True\n")
A_THIRD_TEST = "\n\ndef test_one_more():\n    assert True\n"


class TestWhichTestsADirtyStopRuns(RepoCase):
    """`evidence.the_cards_tests(ctx, changed, plan)`: the files a Stop runs in place of the whole
    suite, [] where the whole suite is owed. A suite of five passing tests in two files."""

    def setUp(self) -> None:
        super().setUp()
        self.write("app.py", "VERSION = 1\n")
        self.write("tests/conftest.py", "")
        self.write("tests/helpers.py", "ANSWER = 42\n")
        self.write("tests/test_a.py", TWO_TESTS)
        self.write("tests/test_b.py", THREE_TESTS)
        self.commit("a suite of five")
        self.plan = [suites.Suite("", tuple(PYTEST), False)]

    def the_cards_tests(self, changed: list[str]) -> list[str]:
        return sorted(evidence.the_cards_tests(self.ctx(), changed, self.plan))

    def test_the_frozen_tests_and_the_test_files_changed_that_still_exist(self):
        self.write("tests/test_frozen.py", "def test_frozen():\n    assert 'code' == 'written'\n")
        self.write("tests/test_gone.py", "def test_gone():\n    assert True\n")
        self.write("tests/test_left_out.py", "def test_left_out():\n    assert True\n")
        self.commit("the card's acceptance test, and two more")
        git(["switch", "-q", "-c", "feat/frozen"], self.repo)  # a freeze is made on a branch
        ctx = self.ctx()
        card = plan.add(ctx, "the card whose tests are frozen")
        code, said = freeze.freeze(ctx, card.id, [str(self.repo / "tests/test_frozen.py")],
                                   False, "")
        self.assertEqual(0, code, said)
        self.configure(witness_exclude=["tests/test_left_out.py"])
        self.write("app.py", "VERSION = 2\n")
        self.write("tests/test_a.py", TWO_TESTS + A_THIRD_TEST)
        self.write("tests/test_new.py", "def test_new():\n    assert True\n")
        self.write("tests/test_left_out.py", "def test_left_out():\n    assert 1\n")
        (self.repo / "tests" / "test_gone.py").unlink()
        changed = ["app.py", "tests/test_a.py", "tests/test_gone.py", "tests/test_left_out.py",
                   "tests/test_new.py"]
        self.assertEqual(["tests/test_a.py", "tests/test_frozen.py", "tests/test_new.py"],
                         self.the_cards_tests(changed))
        for touched in ("tests/conftest.py", "tests/helpers.py", "pytest.ini", "uv.lock",
                        "poetry.lock"):
            existed = (self.repo / touched).exists()
            self.write(touched, "# touched\n")
            try:
                self.assertEqual([], self.the_cards_tests([*changed, touched]),
                                 f"{touched} bends every test, so the whole suite is owed")
            finally:
                if existed:
                    git(["checkout", "--", touched], self.repo)
                else:
                    (self.repo / touched).unlink()

    def test_product_code_with_no_test_touched_and_none_frozen_owes_the_whole_suite(self):
        self.write("app.py", "VERSION = 2\n")
        self.assertEqual([], self.the_cards_tests(["app.py"]))

    def test_a_red_record_of_this_branch_owes_the_whole_suite_and_verify_runs_it_whole(self):
        git(["checkout", "-q", "-b", "other"], self.repo)
        evidence.record_red(self.ctx(), ["pytest"], "FAILED tests/test_b.py::test_three",
                            executed=5)
        git(["checkout", "-q", "main"], self.repo)
        self.write("app.py", "VERSION = 2\n")
        self.write("tests/test_a.py", TWO_TESTS.replace("assert True", "assert 1"))
        changed = ["app.py", "tests/test_a.py"]
        self.assertEqual(["tests/test_a.py"], self.the_cards_tests(changed),
                         "another branch's record stands in no way of this one")
        evidence.record_red(self.ctx(), ["pytest"], "FAILED tests/test_b.py::test_three",
                            executed=5)
        self.assertEqual([], self.the_cards_tests(changed))
        named, verdict, cleared = evidence.verify_now(self.ctx())
        self.assertIsNotNone(verdict, named)
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertIn("5 test(s)", verdict.reason, "claude-bp verify ran less than the suite")
        self.assertTrue(cleared, verdict.reason)

    def test_a_clean_tree_owes_the_whole_suite_and_its_pass_is_green(self):
        self.write("app.py", "VERSION = 2\n")
        self.write("tests/test_a.py", TWO_TESTS + A_THIRD_TEST)
        self.commit("the card's work, committed")
        changed = ["app.py", "tests/test_a.py"]
        self.assertEqual([], self.the_cards_tests(changed))
        ctx = self.ctx()
        verdict = evidence.verify(ctx, changed, None, self.plan)
        self.assertTrue(verdict.ok, verdict.reason)
        self.assertFalse(verdict.unverified, verdict.reason)
        self.assertIn("6 test(s)", verdict.reason)
        self.assertTrue(evidence.green_covers_tree(ctx))


if __name__ == "__main__":
    import unittest

    unittest.main()
