"""Card 0070, the delta review of card 0068: no new fixture in a frozen file, and nothing an
addition to one adds runs while pytest collects it.

The review of v2.28.0 after card 0068 found two ways still open:

1. a plain `@pytest.fixture` added to a frozen test, named like a conftest fixture the frozen tests
   reach only through another fixture or a string (`usefixtures("db")`, `getfixturevalue`,
   `indirect`), takes that fixture's place; the name check sees identifiers only. Any added
   fixture in a frozen file is refused: new fixtures go in a new file;
2. code that runs at collection: a statement in a new class's body, a default or annotation that
   calls, a plain `import tests.evil` (only `from X import` was judged). A new class holds only
   defs and a docstring; a default or annotation is a constant, a name, an attribute, or a
   subscript or tuple of those; a plain import is judged as a `from` import is.

What a plain new test needs still goes through: a parametrize mark, a product import, `pytest`.
"""

from __future__ import annotations

import unittest

from claude_bestpractice import freeze

from test_a_frozen_test_takes_additions_without_the_word import FROZEN, LAST, FrozenTestCase

FIXTURE_REFUSED = r"adds a fixture: new fixtures go in a new file"

# The reviewer's case: a conftest's `db`, reached by the tests through a string and through
# `client`, a fixture that takes it as a parameter. The test file never spells `db` as a name.
DB_TEST = '''import pytest


@pytest.mark.usefixtures("db")
def test_rows():
    assert True


def test_client(client):
    assert client["rows"] == 3
'''


def weakens(added: str, frozen: str = DB_TEST) -> str:
    return freeze.weakening(frozen, frozen + "\n\n" + added, False)


class TestNoFixtureIsAddedToAFrozenFile(unittest.TestCase):
    def test_a_plain_fixture_named_as_the_conftest_one_reached_by_string_or_parameter_is_refused(self):
        """Where a new test beside the frozen ones goes through."""
        self.assertEqual("", weakens('@pytest.mark.parametrize("n", [1, 2])\n'
                                     "def test_rows_again(client, n: int) -> None:\n"
                                     "    assert client['rows'] * n >= n\n"))
        for decorator in ("@pytest.fixture", "@pytest.fixture()", '@pytest.fixture(scope="module")',
                          "@pytest.fixture(params=[1], ids=['one'])"):
            with self.subTest(decorator):
                self.assertRegex(weakens(f"{decorator}\ndef db():\n    return {{'rows': 3}}\n"),
                                 FIXTURE_REFUSED)

    def test_a_fixture_method_in_a_new_class_is_refused(self):
        self.assertRegex(weakens("class TestMore:\n    @pytest.fixture\n    def db(self):\n"
                                 "        return None\n\n    def test_more(self, db):\n"
                                 "        assert db is None\n"), FIXTURE_REFUSED)


class TestANewClassHoldsOnlyDefs(unittest.TestCase):
    def test_a_statement_in_a_new_class_body_is_refused(self):
        """Where a docstring and defs go through."""
        self.assertEqual("", weakens('import unittest\n\n\nclass TestMore(unittest.TestCase):\n'
                                     '    """More."""\n\n    def test_more(self):\n'
                                     "        self.assertTrue(True)\n\n"
                                     "    async def helper(self, n: int = 1) -> int:\n"
                                     "        return n\n"))
        for body in ("    os.sep = '|'\n", "    os.sep = (lambda: '|')()\n",
                     "    print('collected')\n", "    if True:\n        def test_x(self):\n"
                     "            pass\n", "    class Inner:\n        pass\n"):
            with self.subTest(body):
                self.assertRegex(weakens(f"import os\n\n\nclass Helper:\n{body}"), r"Helper")

    def test_a_base_or_keyword_that_calls_is_refused(self):
        self.assertRegex(weakens("import os\n\n\nclass Helper(type(os.getcwd())):\n"
                                 "    pass\n"), r"Helper")


class TestADefaultOrAnnotationRunsNothing(unittest.TestCase):
    def test_a_default_or_annotation_that_runs_code_is_refused(self):
        """Where constants, names, attributes, subscripts and tuples of them go through."""
        self.assertEqual("", weakens(
            "import os\nimport typing\n\n\n"
            "def helper(a=1, b=-1, c=None, d=os.sep, e=(1, 'x'), f: typing.Optional[int] = None,\n"
            "           g: tuple[int, ...] = (), h: 'os.PathLike' = '.', *rest: int,\n"
            "           i=[1, 2], **more: dict[str, int]) -> list[str]:\n    return []\n"))
        for signature in ("x=setattr(os, 'sep', '|')", "x: setattr(os, 'sep', '|') = 1",
                          "*, x=lambda: 1", "x=[n for n in range(2)]", "x=(y := 2)",
                          "x=os.environ['A'].lower()", "x=os.environ[os.getcwd()]",
                          "*args: os.getenv('A')", "**kwargs: f'{os.getcwd()}'"):
            with self.subTest(signature):
                self.assertRegex(weakens(f"import os\n\n\ndef helper({signature}):\n"
                                         "    return 1\n"), r"helper")

    def test_a_return_annotation_that_calls_is_refused(self):
        self.assertRegex(weakens("import os\n\n\ndef helper() -> os.getcwd():\n    return 1\n"),
                         r"helper")

    def test_a_method_added_to_a_new_class_is_judged_the_same(self):
        self.assertRegex(weakens("import os\n\n\nclass TestMore:\n"
                                 "    def test_more(self, x=os.chdir('/')):\n        pass\n"),
                         r"test_more")


class TestAFrozenFileTakesNoFixtureByTheHook(FrozenTestCase):
    def added(self, text: str):
        return self.edit_call("tests/test_new.py", LAST, LAST + "\n\n" + text)

    def test_a_plain_fixture_is_refused(self):
        self.refused_naming(self.added("import pytest\n\n\n@pytest.fixture\ndef db():\n"
                                       "    return None\n"), r"db", FIXTURE_REFUSED)

    def test_a_fixture_of_literal_scope_and_params_is_refused_too(self):
        self.refused_naming(self.added('import pytest\n\n\n@pytest.fixture(scope="module", '
                                       "params=[2])\ndef two(request):\n"
                                       "    return request.param\n"), r"two", FIXTURE_REFUSED)


class TestNothingAddedRunsAtCollectionByTheHook(FrozenTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("tests/evil.py", "import app.core\napp.core.new = lambda: 2\n")

    def added(self, text: str):
        return self.edit_call("tests/test_new.py", LAST, LAST + "\n\n" + text)

    def test_a_class_assigning_to_product_code_is_refused(self):
        self.refused_naming(self.added("import app.core\n\n\nclass Helper:\n"
                                       "    app.core.new = lambda: 2\n"), r"Helper")

    def test_a_default_that_patches_product_code_is_refused(self):
        self.refused_naming(self.added("import app.core\n\n\n"
                                       "def helper(x=setattr(app.core, 'new', lambda: 2)):\n"
                                       "    return x\n"), r"helper")

    def test_a_plain_import_of_a_test_side_module_is_refused(self):
        """Where a plain new test with a mark, `pytest` and a product import goes through."""
        self.goes_through(self.added(
            "import json\nimport app.core\nimport pytest\nfrom app.core import old\n\n\n"
            '@pytest.mark.parametrize("n", [1, 2])\n'
            "def test_new_times(n: int, kind: type = int) -> None:\n"
            "    assert isinstance(new() * n, kind) and new() != old() == app.core.old()\n"
            "    assert json.loads('2') == new()\n"))
        for line in ("import tests.evil\n", "import evil as e\n"):
            with self.subTest(line):
                self.refused_naming(self.added(line), r"evil", r"import")


if __name__ == "__main__":
    unittest.main()
