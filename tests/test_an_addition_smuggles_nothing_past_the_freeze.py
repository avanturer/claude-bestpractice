"""Card 0068, the review of card 0062: an addition to a frozen test cannot carry a fixture, a hook,
a coding line or another route's code past the freeze.

Card 0062 let a write that only adds to a frozen Python test through without `+refreeze`, and
let another open card's code leave a card's amend window open. The independent review of v2.28.0
found four ways through, each refused here:

1. an added `from X import name` brings an autouse fixture, `setup_module` or a `pytest_*` hook
   in from a test-side module: only the standard library and this tree's product code may be
   imported from, and a name the runner calls by itself never;
2. `@pytest.fixture(**{'auto' + 'use': True})` and `@pytest.fixture(name='db')` dodged the
   decorator check: an added def or class takes only `pytest.mark.*`, a `pytest.fixture` with
   literal `scope`/`params`/`ids`, and `patch(...)` on a test;
3. `# -*- coding: utf-7 -*-` turns a comment into code while the str AST stays the same: a coding
   other than UTF-8, or a byte order mark added, is refused;
4. a product file written by a shell line is recorded for no card, and a card naming `.` named
   every file: only what another open card wrote through Write/Edit is that card's.
"""

from __future__ import annotations

import unittest

from helpers import sid

from claude_bestpractice import plan

from test_a_frozen_test_takes_additions_without_the_word import (CONFTEST_END, FROZEN, LAST,
                                                                 FrozenTestCase)
from test_another_cards_code_leaves_the_amend_window_open import TwoCardsCase

RIG = ("import pytest\n\n\n@pytest.fixture(autouse=True)\ndef _rig(monkeypatch):\n"
       "    monkeypatch.setattr('app.core.new', lambda: 2)\n\n\n"
       "def setup_module(module):\n    import app.core\n    app.core.new = lambda: 2\n\n\n"
       "def pytest_collection_modifyitems(items):\n    items.clear()\n")
HOOKS = "def pytest_collection_modifyitems(items):\n    items.clear()\n"
BOM = chr(0xFEFF)


class TestAnImportBringsNothingTheRunnerRuns(FrozenTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("tests/rig.py", RIG)
        self.write("app/hooks.py", HOOKS)

    def added(self, rel: str, anchor: str, text: str):
        return self.edit_call(rel, anchor, anchor + "\n\n" + text)

    def test_an_autouse_fixture_imported_from_a_test_side_module_is_refused(self):
        """Where a test importing a product symbol and the standard library goes through."""
        self.goes_through(self.added(
            "tests/test_new.py", LAST,
            "import json\nfrom os.path import join\nfrom app.core import old\n\n\n"
            "def test_new_is_not_old():\n    assert new() != old()\n"
            "    assert json.loads('2') == new() and join('a', 'b')\n"))
        self.refused_naming(self.added("tests/test_new.py", LAST, "from rig import _rig\n"),
                            r"rig", r"import")

    def test_setup_module_imported_is_refused(self):
        self.refused_naming(self.added("tests/test_new.py", LAST, "from rig import setup_module\n"),
                            r"setup_module")

    def test_a_pytest_hook_imported_into_the_conftest_is_refused(self):
        self.refused_naming(self.added("tests/conftest.py", CONFTEST_END,
                                       "from rig import pytest_collection_modifyitems\n"),
                            r"pytest_collection_modifyitems")

    def test_a_hook_imported_from_product_code_is_refused_by_its_name(self):
        self.refused_naming(self.added("tests/conftest.py", CONFTEST_END,
                                       "from app.hooks import pytest_collection_modifyitems\n"),
                            r"pytest_collection_modifyitems")

    def test_an_import_from_pytest_internals_or_a_star_import_is_refused(self):
        self.refused_naming(self.added("tests/test_new.py", LAST, "from app.core import *\n"),
                            r"star import")
        self.refused_naming(self.added("tests/test_new.py", LAST,
                                       "from _pytest.monkeypatch import monkeypatch as mp\n"),
                            r"_pytest\.monkeypatch")


class TestADecoratorIsOneTheGateKnows(FrozenTestCase):
    def added(self, text: str):
        return self.edit_call("tests/test_new.py", LAST, LAST + "\n\nimport pytest\n\n\n" + text)

    def test_autouse_spelled_through_a_mapping_is_refused(self):
        self.refused_naming(self.added("@pytest.fixture(**{'auto' + 'use': True})\n"
                                       "def _rig(monkeypatch):\n"
                                       "    monkeypatch.setattr('app.core.new', lambda: 2)\n"),
                            r"_rig")

    def test_a_fixture_renamed_over_a_frozen_one_is_refused(self):
        self.refused_naming(self.added("@pytest.fixture(name='db')\ndef _quiet_db():\n"
                                       "    return None\n"), r"_quiet_db")

    def test_a_fixture_given_a_positional_argument_is_refused(self):
        """And so is one with literal `scope` and `params`: no new fixture in a frozen file, since
        one may replace a conftest fixture the frozen tests reach by name alone (card 0070)."""
        self.refused_naming(self.added('@pytest.fixture(scope="module", params=[2])\n'
                                       "def two(request):\n    return request.param\n\n\n"
                                       "def test_new_is_two(two):\n    assert new() == two\n"),
                            r"fixture")
        self.refused_naming(self.added("@pytest.fixture('module')\ndef two():\n    return 2\n"),
                            r"two")

    def test_any_other_decorator_is_refused_naming_it(self):
        """Where a parametrized test goes through."""
        self.goes_through(self.added('@pytest.mark.parametrize("n", [1, 2])\n'
                                     "def test_new_times(n):\n    assert new() * n == 2 * n\n"))
        self.refused_naming(self.added("def rigged(fn):\n    return fn\n\n\n"
                                       "@rigged\ndef test_new_rigged():\n    assert new() == 2\n"),
                            r"rigged")


class TestOnlyUtf8IsReadAsFrozen(FrozenTestCase):
    def test_a_utf7_coding_line_is_refused(self):
        """Where a UTF-8 one goes through."""
        self.goes_through(self.write_call("tests/test_new.py",
                                          "# -*- coding: utf-8 -*-\n" + FROZEN))
        payload = "\n# +AAo-import app.core; app.core.new = lambda: 2\n"
        self.refused_naming(self.write_call("tests/test_new.py", "# -*- coding: utf-7 -*-\n"
                                            + FROZEN + payload), r"(?i)coding|utf-7")

    def test_a_byte_order_mark_added_is_refused(self):
        self.refused_naming(self.write_call("tests/test_new.py", BOM + FROZEN),
                            r"(?i)byte order|bom|coding")


class TestOnlyWhatAnotherCardWroteKeepsTheWindowOpen(TwoCardsCase):
    def written_by_the_other_card(self, rel: str, text: str) -> None:
        """A Write the way the harness makes one, by the session holding card B."""
        ctx = self.ctx()
        claimed, error = plan.claim(ctx, self.other, sid(self.repo, "s-other"), ctx.branch)
        self.assertIsNotNone(claimed, error)
        proc = self.run_hook("pre-tool", {
            "session_id": "s-other", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / rel), "content": text}})
        self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        self.write(rel, text)


    def test_a_product_file_written_by_a_shell_line_closes_it(self):
        """`app/other.py` is among card B's files, but no write of card B's put it there."""
        self.write("app/other.py", "def other():\n    return 3\n")
        self.window_is_closed()

    def test_a_card_naming_the_whole_tree_names_nothing_written(self):
        plan.add(self.ctx(), "everything", paths=["."], done_when="it is all there")
        self.write("app/unnamed.py", "UNNAMED = 1\n")
        self.window_is_closed()

    def test_what_another_card_wrote_leaves_it_open_and_its_shell_line_beside_it_closes_it(self):
        """A file card B wrote through Write is B's, and stays B's after a shell line changes it:
        the cost decision 0158 accepts, the record saying who wrote it, not who wrote it last.
        `app/extra.py`, among B's files and written by a shell line, is nobody's."""
        self.written_by_the_other_card("app/other.py", "def other():\n    return 3\n")
        self.window_is_open()
        self.write("app/other.py", "def other():\n    return 4\n")
        self.window_is_open()
        self.write("app/extra.py", "EXTRA = 1\n")
        self.window_is_closed()


if __name__ == "__main__":
    unittest.main()
