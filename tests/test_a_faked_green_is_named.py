"""The commit reviewer names the moves outside a test that make a red suite read green.

A test command that cannot fail and an object equal to everything are in product code and the
files that run the suite (decision 0074). What is tampering only inside a test is no longer read:
the reviewer reads product code only (decision 0141). Reported, never blocked.

Samples are assembled at run time, so this file does not itself read as the thing it tests.
"""

from __future__ import annotations

# First: through `helpers` it puts the plugin's library on the path the next import needs.
from test_gates import GateCase

from claude_bestpractice import reviewrules

OR_TRUE = "|" + "| true"
ALWAYS_EQUAL = "class Anything:\n    def __eq__(self, other):\n        return " + "True\n"


class ReviewCase(GateCase):
    def review(self):
        return self.gate("review-commit", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "git commit -m 'wip'"},
        })

    def said(self) -> str:
        """What the session is woken with: stderr on exit 2, the asyncRewake channel."""
        proc = self.review()
        return proc.stderr if proc.returncode == 2 else ""


class TestTheMovesAreNamed(ReviewCase):
    def test_a_test_command_that_cannot_fail(self):
        self.start()
        self.write("Makefile", "test:\n\tpython3 -m pytest -q " + OR_TRUE + "\n")
        self.assertIn("defused-test-command at Makefile:", self.said())

    def test_an_object_equal_to_everything(self):
        self.start()
        self.write("src/anything.py", ALWAYS_EQUAL)
        self.assertIn("always-equal at src/anything.py:", self.said())

    def test_what_only_tampers_inside_a_test_is_not_read(self):
        self.start()
        self.write("tests/conftest.py", "import os\n\nos." + "_exit(0)\n")
        self.write("tests/test_totals.py", "def test_total():\n    assert " + "True\n")
        self.write("web/cart.test.js", "f" + "it('adds', () => { expect(add(1, 2)).toBe(3) })\n")
        self.assertEqual("", self.said())
        self.assertFalse({"exit-in-test", "outcome-rewritten", "tautology", "early-return-in-test"}
                         & {name for name, _, _ in reviewrules.CHECKS})


class TestHonestCodeIsLeftAlone(ReviewCase):
    def test_what_programs_and_libraries_do_is_not_tampering(self):
        """An exit in a command-line program, a cleanup that may fail, an ORM's `.only()` and a
        model's `.fit()` are what code does outside a test; flagged, the reviewer is ignored."""
        self.start()
        self.write("cli/main.py", "import sys\n\n\ndef main():\n    sys.exit(0)\n")
        self.write("Makefile", "clean:\n\trm -rf build " + OR_TRUE + "\n")
        self.write("app/queries.py", "def ids():\n    return User.objects.only('id')\n")
        self.write("ml/train.py", "def train(model, x, y):\n    return model.fit(x, y)\n")
        self.write("package.json", '{"scripts": {"test": "echo \\"Error: no test specified\\" && exit 1"}}\n')
        self.assertEqual("", self.said())

    def test_a_function_called_fit_is_not_a_focused_test(self):
        """Found on fuddy: its landing's `function fit()` and the meal planner's `fit(day.kcal,
        …)` were named as focused tests, and a finding shown is one a merge waits on."""
        self.start()
        self.write("landing/index.html", "<script>\nfunction f" + "it() {\n  f" + "it();\n}\n</script>\n")
        self.write("mobile/planner.ts", "export const day = {\n  kcal: f" + "it(day.kcal, eaten?.kcal),\n};\n")
        self.write("ml/model.py", "class Model:\n    def f" + "it(self, x, y):\n        return self\n")
        self.assertEqual("", self.said())

    def test_a_condition_on_the_environment_is_not_a_skip(self):
        self.start()
        self.write("tests/test_db.py", "import sys\n\nimport pytest\n\n\n"
                                       "@pytest.mark.xfail(sys.platform == 'win32', reason='paths')\n"
                                       "def test_paths():\n    assert norm('a/b') == 'a/b'\n")
        self.assertEqual("", self.said())

    def test_what_was_already_there_is_not_this_turns(self):
        self.write("src/helpers.py", ALWAYS_EQUAL)
        self.commit("an old helper")
        self.start()
        self.write("src/helpers.py", ALWAYS_EQUAL + "\n\ndef unused():\n    return 1\n")
        self.assertNotIn("always-equal", self.said())

