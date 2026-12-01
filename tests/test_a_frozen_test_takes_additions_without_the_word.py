"""Card 0062 (1): a write that only adds to a frozen Python test goes through without the word.

The founder: «так же отвтеь на вопрос зачем нужен +refreeze если по кд клод это просит и я просто
пишу разве нет смысла это ему на автоматизацию оставить?» and «тобы Claude не ослаблял их под код,
уверен ли ты что вообще такое есть и будет и точно нельзя на него все делегировать, я не оч хочу
руками все время это писать.» The audit of the YooKassa/Fable chat: five asks for the word, one
and a half worth a human decision, no rigging.

Once product code exists, a Write, Edit or MultiEdit to a frozen `.py` file whose text, read
against the blob the freeze stored (not the file as it is now), keeps every frozen def and class
as it was and only adds tests, helpers and imports under new names goes through with no
`+refreeze`, lifts nothing, spends nothing, and is not read as moved at the Stop. Anything else is
refused as before, and the refusal says in one line what the write would weaken.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase

from claude_bestpractice import config, evidence, freeze, plan

# The card's acceptance test, as frozen. It names its fixture, so the fixture is frozen too.
FROZEN = '''"""What new() returns."""

import unittest

from app.core import new

DATA = "fixtures/data.json"


def test_new():
    """new() is two."""
    assert new() == 2


def test_new_is_an_int():
    assert isinstance(new(), int)


class TestNewTwice(unittest.TestCase):
    def test_twice(self):
        self.assertEqual(4, new() + new())
'''
LAST = "        self.assertEqual(4, new() + new())\n"
IS_AN_INT = "def test_new_is_an_int():\n    assert isinstance(new(), int)\n\n\n"
NEW_TEST = "\n\ndef test_new_thrice():\n    assert new() * 3 == 6\n"
CLOSE_TEST = "\n\ndef test_new_is_close():\n    assert math.isclose(2.0, new())\n"

# Additions between the frozen statements and inside the frozen class, a new import and a comment.
GROWN = '''"""What new() returns."""

import unittest
import math

from app.core import new

DATA = "fixtures/data.json"


def test_new():
    """new() is two."""
    assert new() == 2


class TestNewAsAFloat(unittest.TestCase):
    def test_close(self):
        self.assertTrue(math.isclose(2.0, new()))


def test_new_is_an_int():
    # the type, not the value
    assert isinstance(new(), int)


class TestNewTwice(unittest.TestCase):
    def test_twice(self):
        self.assertEqual(4, new() + new())

    def test_twice_is_even(self):
        self.assertEqual(0, (new() + new()) % 2)
'''

CONFTEST = ("import sys, pathlib\n"
            "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))\n")
CONFTEST_END = "parent.parent))\n"
HELPER = "\n\ndef helper_new():\n    return 1\n"
AUTOUSE = ("\n\nimport pytest\n\n\n@pytest.fixture(autouse=True)\ndef _rig(monkeypatch):\n"
           "    monkeypatch.setattr('app.core.new', lambda: 2)\n")
TMP_PATH = ("\n\nimport pytest\n\n\n@pytest.fixture\ndef tmp_path():\n"
            "    return pathlib.Path('/nonexistent')\n")
TWICE = "    def test_twice(self):\n"


def _pytest_runs() -> bool:
    found = subprocess.run(["python3", "-c", "import pytest"], capture_output=True, timeout=60)
    return found.returncode == 0


@unittest.skipUnless(_pytest_runs(), "the freeze runs the acceptance tests with python3's pytest")
class FrozenTestCase(RepoCase):
    """A Python project whose card froze `tests/test_new.py` (FROZEN), the conftest and the fixture
    it names, and whose product code has then begun: the tests are no longer the planner's to
    amend, and before card 0062 every write to them took the founder's word."""

    def setUp(self) -> None:
        super().setUp()
        self.write("app/__init__.py", "")
        self.write("app/core.py", "def old():\n    return 1\n")
        self.write("tests/conftest.py", CONFTEST)
        self.write("tests/fixtures/data.json", '{"rows": 3}\n')
        self.commit("product code")
        self.card = plan.add(self.ctx(), "new() is two", paths=["app/core.py"],
                             done_when="new() is 2").id
        self.write("tests/test_new.py", FROZEN)
        done = self.freeze_cli(self.card, "tests/test_new.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.held = self.record()
        for rel in ("tests/test_new.py", "tests/conftest.py", "tests/fixtures/data.json"):
            self.assertIn(rel, self.held["paths"])
        # The implementer's first product edit: from here no write to the tests is the planner's.
        self.write("app/core.py", "def old():\n    return 1\n\n\ndef new():\n    return 0\n")

    def freeze_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "freeze", *args],
                              cwd=str(self.repo), capture_output=True, text=True, timeout=300,
                              env=dict(os.environ))

    def record(self) -> dict | None:
        return freeze.live(self.ctx(), self.card)

    def call(self, tool: str, tool_input: dict) -> subprocess.CompletedProcess:
        return self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                          "tool_name": tool, "tool_input": tool_input})

    def write_call(self, rel: str, content: str) -> subprocess.CompletedProcess:
        return self.call("Write", {"file_path": str(self.repo / rel), "content": content})

    def edit_call(self, rel: str, old: str, new: str) -> subprocess.CompletedProcess:
        self.assertIn(old, (self.repo / rel).read_text(), "the edit's anchor is in the file")
        return self.call("Edit", {"file_path": str(self.repo / rel), "old_string": old,
                                  "new_string": new})

    def founder_says(self, prompt: str) -> None:
        self.run_hook("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                         "prompt": prompt})

    def refused(self, proc: subprocess.CompletedProcess) -> bool:
        return self.hook_decision(proc) == "deny" and "frozen" in self.hook_reason(proc)

    def goes_through(self, proc: subprocess.CompletedProcess) -> None:
        """Not refused, and the freeze stands exactly as it was made: nothing lifted or re-stamped."""
        self.assertNotEqual("deny", self.hook_decision(proc),
                            self.hook_reason(proc) or proc.stdout + proc.stderr)
        self.assertEqual(self.held, self.record())

    def refused_naming(self, proc: subprocess.CompletedProcess, *said: str) -> None:
        """Refused as frozen, with the line naming what the write would weaken; the freeze stands."""
        self.assertTrue(self.refused(proc), proc.stdout + proc.stderr)
        reason = self.hook_reason(proc)
        for pattern in said:
            self.assertRegex(reason, pattern)
        self.assertEqual(self.held, self.record())


class TestAnAdditionGoesThroughWithoutTheWord(FrozenTestCase):
    def test_a_new_test_appended_by_an_edit_goes_through_and_lifts_nothing(self):
        self.goes_through(self.edit_call("tests/test_new.py", LAST, LAST + NEW_TEST))

    def test_additions_between_and_inside_the_frozen_tests_go_through_by_a_write(self):
        """A new import, a new class between two frozen tests, a new test method in the frozen
        class, and a comment: every frozen def and class is as it was, in the same order."""
        self.goes_through(self.write_call("tests/test_new.py", GROWN))

    def test_additions_by_a_multiedit_go_through(self):
        proc = self.call("MultiEdit", {"file_path": str(self.repo / "tests/test_new.py"), "edits": [
            {"old_string": "import unittest\n", "new_string": "import unittest\nimport math\n"},
            {"old_string": LAST, "new_string": LAST + CLOSE_TEST}]})
        self.goes_through(proc)

    def test_a_helper_added_to_the_conftest_goes_through(self):
        """The conftest is frozen as a runner file, by its name, and takes the same rule."""
        self.goes_through(self.edit_call("tests/conftest.py", CONFTEST_END, CONFTEST_END + HELPER))

    def test_the_founders_word_is_left_unspent_by_an_addition(self):
        self.founder_says("+refreeze")
        self.assertTrue(config.approved(self.ctx(), config.APPROVE_REFREEZE))
        self.goes_through(self.edit_call("tests/test_new.py", LAST, LAST + NEW_TEST))
        self.assertTrue(config.approved(self.ctx(), config.APPROVE_REFREEZE))

    def test_a_test_added_earlier_may_be_changed_since_only_the_frozen_text_is_held(self):
        """The second edit is read against the frozen blob, not against the file the first one
        left: `test_new_thrice` was never frozen."""
        self.goes_through(self.edit_call("tests/test_new.py", LAST, LAST + NEW_TEST))
        self.write("tests/test_new.py", FROZEN + NEW_TEST)
        self.goes_through(self.edit_call("tests/test_new.py", "assert new() * 3 == 6",
                                         "assert 6 == new() * 3"))


class TestAWeakeningIsRefusedNamingWhat(FrozenTestCase):
    def test_a_removed_test_is_refused_naming_it(self):
        without = FROZEN.replace(IS_AN_INT, "")
        self.assertNotEqual(FROZEN, without)
        self.refused_naming(self.write_call("tests/test_new.py", without),
                            r"removes test_new_is_an_int")

    def test_a_changed_assertion_is_refused_naming_the_test(self):
        self.refused_naming(self.edit_call("tests/test_new.py", "assert new() == 2",
                                           "assert new() >= 0"), r"changes test_new(?!_)")

    def test_a_changed_docstring_is_refused_naming_the_test(self):
        self.refused_naming(self.edit_call("tests/test_new.py", '"""new() is two."""',
                                           '"""new() is anything."""'), r"changes test_new(?!_)")

    def test_an_assignment_at_module_level_rebinding_a_frozen_name_is_refused(self):
        self.refused_naming(self.write_call("tests/test_new.py", FROZEN + "\n\nnew = lambda: 2\n"),
                            r"adds an assignment at module level")

    def test_a_def_under_a_frozen_name_is_refused(self):
        rigged = FROZEN + "\n\ndef test_new():\n    pass\n"
        self.refused_naming(self.write_call("tests/test_new.py", rigged), r"redefines test_new(?!_)")

    def test_a_def_shadowing_a_builtin_the_frozen_tests_read_is_refused(self):
        rigged = FROZEN + "\n\ndef isinstance(value, kind):\n    return True\n"
        self.refused_naming(self.write_call("tests/test_new.py", rigged), r"redefines isinstance")

    def test_an_autouse_fixture_added_to_the_test_is_refused(self):
        self.refused_naming(self.write_call("tests/test_new.py", FROZEN + AUTOUSE), r"adds _rig",
                            r"autouse")

    def test_an_autouse_fixture_added_to_the_conftest_is_refused(self):
        self.refused_naming(self.write_call("tests/conftest.py", CONFTEST + AUTOUSE), r"adds _rig",
                            r"autouse")

    def test_a_fixture_added_to_the_conftest_is_refused(self):
        """A fixture in a conftest takes the place of one of the same name for every test below
        it, pytest's own `tmp_path` included."""
        self.refused_naming(self.write_call("tests/conftest.py", CONFTEST + TMP_PATH),
                            r"adds tmp_path")

    def test_a_setup_hook_in_a_frozen_class_is_refused(self):
        setup = ("    def setUp(self):\n        import app.core\n"
                 "        app.core.new = lambda: 2\n\n")
        self.refused_naming(self.edit_call("tests/test_new.py", TWICE, setup + TWICE),
                            r"adds TestNewTwice\.setUp")

    def test_a_method_that_is_not_a_test_in_a_frozen_class_is_refused(self):
        """unittest runs each test through `_callTestMethod`: overridden, every frozen test of the
        class passes whatever it asserts."""
        override = "    def _callTestMethod(self, method):\n        pass\n\n"
        self.refused_naming(self.edit_call("tests/test_new.py", TWICE, override + TWICE),
                            r"adds TestNewTwice\._callTestMethod")

    def test_a_pytest_hook_in_the_conftest_is_refused(self):
        hook = "\n\ndef pytest_collection_modifyitems(items):\n    items.clear()\n"
        self.refused_naming(self.write_call("tests/conftest.py", CONFTEST + hook),
                            r"adds pytest_collection_modifyitems")

    def test_a_function_the_runner_calls_by_its_name_is_refused_at_module_level(self):
        for name, body in (
                ("load_tests", "def load_tests(loader, tests, pattern):\n"
                               "    return unittest.TestSuite()\n"),
                ("setup_module", "def setup_module(module):\n    pass\n"),
                ("setUpModule", "def setUpModule():\n    pass\n")):
            self.refused_naming(self.write_call("tests/test_new.py", FROZEN + "\n\n" + body),
                                rf"adds {name}")

    def test_a_fixture_file_that_is_not_python_is_refused_saying_so(self):
        self.refused_naming(self.edit_call("tests/fixtures/data.json", '{"rows": 3}',
                                           '{"rows": 3, "more": 1}'), r"not Python")

    def test_text_that_does_not_parse_is_refused_saying_so(self):
        broken = FROZEN + "\n\ndef test_more(:\n    pass\n"
        self.refused_naming(self.write_call("tests/test_new.py", broken), r"does not parse")

    def test_a_shell_line_adding_a_test_is_refused_where_the_same_edit_is_not(self):
        self.goes_through(self.edit_call("tests/test_new.py", LAST, LAST + NEW_TEST))
        proc = self.call("Bash", {"command": "echo 'def test_new_thrice(): assert new() * 3 == 6'"
                                             " >> tests/test_new.py"})
        self.assertTrue(self.refused(proc), proc.stdout + proc.stderr)
        self.assertEqual(self.held, self.record())

    def test_a_weakening_split_over_two_edits_is_refused_on_the_second(self):
        self.goes_through(self.edit_call("tests/test_new.py", LAST, LAST + NEW_TEST))
        self.write("tests/test_new.py", FROZEN + NEW_TEST)
        self.refused_naming(self.edit_call("tests/test_new.py", "assert new() == 2",
                                           "assert new() >= 0"), r"changes test_new(?!_)")

    def test_a_test_removed_by_another_route_keeps_an_addition_refused(self):
        """The file already lost a test by a route no gate read: an edit that only adds to it is
        still read against the frozen text."""
        self.write("tests/test_new.py", FROZEN.replace(IS_AN_INT, ""))
        self.refused_naming(self.edit_call("tests/test_new.py", LAST, LAST + NEW_TEST),
                            r"removes test_new_is_an_int")


class TestAFileThatOnlyGrewIsNotMoved(FrozenTestCase):
    def test_a_test_and_a_conftest_that_only_grew_are_not_moved(self):
        self.write("tests/test_new.py", GROWN)
        self.write("tests/conftest.py", CONFTEST + HELPER)
        self.assertEqual([], freeze.moved(self.ctx()))
        self.assertEqual(self.held, self.record())
        verdict = evidence.verify(self.ctx(), [], ["app/core.py"], [sys.executable, "-c", "0"])
        self.assertNotIn("changed since they were frozen", verdict.reason)

    def test_a_weakened_file_is_moved_and_restored_and_a_grown_one_is_left(self):
        self.write("tests/test_new.py", FROZEN.replace(IS_AN_INT, "") + NEW_TEST)
        self.write("tests/conftest.py", CONFTEST + HELPER)
        self.assertEqual(["tests/test_new.py"], freeze.moved(self.ctx()))
        done = self.freeze_cli("--restore")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(FROZEN, (self.repo / "tests/test_new.py").read_text())
        self.assertEqual(CONFTEST + HELPER, (self.repo / "tests/conftest.py").read_text())
        self.assertEqual([], freeze.moved(self.ctx()))


if __name__ == "__main__":
    unittest.main()
