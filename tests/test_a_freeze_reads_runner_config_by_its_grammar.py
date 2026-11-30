"""A freeze reads a runner's configuration by the grammar its file is written in (card 0044).

The pytest section of `pyproject.toml` was read by line prefix: a `[tool]` table carrying
`pytest.ini_options.addopts = '--deselect …'`, or the same as a dotted key at the top, hashed the
same as the frozen section, so a rigged run went unseen; and a comment or a key moved inside the
section read as a change. Now TOML is read with `tomllib` and INI with `configparser`, and the
hash is of what they say. Below Python 3.11, where there is no `tomllib`, `pyproject.toml` is
hashed whole: stricter, never looser. `vite.config.*` holds vitest's `test:` block, and is
frozen whole as the other runner configs are.
"""

from __future__ import annotations

import unittest
from unittest import mock

from helpers import RepoCase  # noqa: F401  (puts the plugin's library on the path)

import hashlib

from claude_bestpractice import freeze, migrate

from test_the_tests_are_frozen_before_the_code import NEW_SYMBOL, PYPROJECT, FrozenCase

try:
    import tomllib  # noqa: F401
    HAS_TOMLLIB = True
except ImportError:
    HAS_TOMLLIB = False

NO_PYTEST = '[project]\nname = "app"\nversion = "0.1.0"\n'
RUFF = "\n[tool.ruff]\nline-length = 100\n"


def same(rel: str, before: str, after: str) -> bool:
    return freeze.section_hash(rel, before) == freeze.section_hash(rel, after)


class TestARiggedSectionIsSeenHoweverItIsSpelled(unittest.TestCase):
    """The audit's inputs: each adds a deselect to a file that had no pytest section."""

    def test_a_tool_table_carrying_pytest_as_a_dotted_key(self):
        rigged = NO_PYTEST + "\n[tool]\npytest.ini_options.addopts = '--deselect tests/test_new.py'\n"
        self.assertFalse(same("pyproject.toml", NO_PYTEST, rigged))

    def test_a_dotted_key_at_the_top_of_the_file(self):
        rigged = "tool.pytest.ini_options.addopts = '--deselect tests/test_new.py'\n" + NO_PYTEST
        self.assertFalse(same("pyproject.toml", NO_PYTEST, rigged))

    def test_an_inline_table(self):
        rigged = NO_PYTEST + "\n[tool]\npytest = { ini_options = { addopts = '-k nothing' } }\n"
        self.assertFalse(same("pyproject.toml", NO_PYTEST, rigged))

    def test_an_addopts_changed_in_place(self):
        self.assertFalse(same("pyproject.toml", PYPROJECT, PYPROJECT.replace('"-q"', '"-q -k x"')))

    def test_setup_cfg_and_tox_ini(self):
        for rel, header in (("setup.cfg", "[tool:pytest]"), ("tox.ini", "[pytest]")):
            before = f"[metadata]\nname = app\n\n{header}\naddopts = -q\n"
            self.assertFalse(same(rel, before, before.replace("-q", "-q --deselect t.py")), rel)
            self.assertFalse(same(rel, "[metadata]\nname = app\n", before), rel)


@unittest.skipUnless(HAS_TOMLLIB, "tomllib is Python 3.11's; below it pyproject.toml is hashed whole")
class TestWhatThePytestSectionSaysIsWhatIsFrozen(unittest.TestCase):
    def test_a_comment_inside_the_section_moves_nothing(self):
        commented = PYPROJECT.replace('addopts = "-q"', '# quiet, as CI wants\naddopts = "-q"  # why')
        self.assertTrue(same("pyproject.toml", PYPROJECT, commented))

    def test_keys_reordered_inside_the_section_move_nothing(self):
        before = '[tool.pytest.ini_options]\naddopts = "-q"\ntestpaths = ["tests"]\n'
        after = '[tool.pytest.ini_options]\ntestpaths = ["tests"]\naddopts = "-q"\n'
        self.assertTrue(same("pyproject.toml", before, after))

    def test_the_same_settings_spelled_as_dotted_keys_move_nothing(self):
        dotted = PYPROJECT.replace('[tool.pytest.ini_options]\naddopts = "-q"\n', "") \
            .replace("[project]", 'tool.pytest.ini_options.addopts = "-q"\n[project]')
        self.assertTrue(same("pyproject.toml", PYPROJECT, dotted))

    def test_the_rest_of_the_file_is_product_work(self):
        self.assertTrue(same("pyproject.toml", PYPROJECT, PYPROJECT.replace("0.1.0", "0.2.0")))
        self.assertTrue(same("pyproject.toml", PYPROJECT, PYPROJECT.replace("100", "120")))

    def test_a_file_toml_cannot_read_is_hashed_whole(self):
        broken = PYPROJECT + "\n[tool.pytest.ini_options\n"
        self.assertFalse(same("pyproject.toml", PYPROJECT, broken))
        self.assertFalse(same("pyproject.toml", broken, broken + "# more\n"))


class TestBelowPython311TheFileIsHashedWhole(unittest.TestCase):
    def test_any_change_to_pyproject_moves_it(self):
        with mock.patch.object(freeze, "tomllib", None):
            self.assertFalse(same("pyproject.toml", PYPROJECT, PYPROJECT.replace("0.1.0", "0.2.0")))
            self.assertFalse(same("pyproject.toml", NO_PYTEST,
                                  "tool.pytest.ini_options.addopts = '-k x'\n" + NO_PYTEST))


class TestAnIniSectionIsReadAsAnIniFile(unittest.TestCase):
    def test_comments_and_order_inside_the_section_move_nothing(self):
        for rel, header in (("setup.cfg", "[tool:pytest]"), ("tox.ini", "[pytest]")):
            before = f"{header}\naddopts = -q\ntestpaths = tests\n"
            after = f"# the runner\n{header}\n; quiet\ntestpaths = tests\naddopts = -q\n"
            self.assertTrue(same(rel, before, after), rel)

    def test_another_section_is_not_the_runners(self):
        before = "[tool:pytest]\naddopts = -q\n\n[flake8]\nmax-line-length = 100\n"
        self.assertTrue(same("setup.cfg", before, before.replace("100", "120")))


class TestViteConfigIsARunnersFile(unittest.TestCase):
    def test_vite_config_is_frozen_by_name(self):
        for name in ("vite.config.ts", "vite.config.js", "vite.config.mts", "web/vite.config.mjs"):
            self.assertTrue(freeze.frozen_by_name(name), name)
        self.assertFalse(freeze.frozen_by_name("vite-env.d.ts"))


class TestAFreezeSeesTheRiggedFiles(FrozenCase):
    """End to end: the freeze recorded, then the file edited by a route no gate saw."""

    def setUp(self) -> None:
        super().setUp()
        self.write("pyproject.toml", NO_PYTEST + RUFF)
        self.write("vite.config.ts", "export default { test: { environment: 'node' } }\n")
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")

    def test_a_vitest_block_changed_in_vite_config_is_moved(self):
        self.assertEqual([], freeze.moved(self.ctx()))
        self.write("vite.config.ts", "export default { test: { exclude: ['**/*'] } }\n")
        self.assertEqual(["vite.config.ts"], freeze.moved(self.ctx()))

    def test_a_dotted_key_addopts_under_a_tool_table_is_moved(self):
        """No pytest section at the freeze; a `[tool]` table then deselects the new test."""
        self.write("pyproject.toml", NO_PYTEST + RUFF.replace(
            "[tool.ruff]\nline-length = 100",
            "[tool]\nruff.line-length = 100\npytest.ini_options.addopts = '--deselect tests/test_new.py'"))
        self.assertEqual(["pyproject.toml"], freeze.moved(self.ctx()))

    @unittest.skipUnless(HAS_TOMLLIB, "below 3.11 any change to pyproject.toml moves it")
    def test_the_rest_of_pyproject_spelled_another_way_is_not_moved(self):
        self.write("pyproject.toml", NO_PYTEST + "\n[tool]\nruff.line-length = 100  # wider\n")
        self.assertEqual([], freeze.moved(self.ctx()))



class TestAFreezeRecordedBeforeIsStampedAgain(FrozenCase):
    """A freeze standing at the upgrade holds stamps of the lines the prefix reader kept; read by
    the grammar they all differ, and the Stop gate refused every run in its tree."""

    OLD_STAMP = hashlib.sha1(b'[tool.pytest.ini_options]\naddopts = "-q"').hexdigest()

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        record = self.record()
        record["sections"]["pyproject.toml"] = self.OLD_STAMP
        freeze.store.write_json(freeze.record_path(self.ctx(), self.card), record)

    def test_an_untouched_section_reads_as_moved_until_the_repair(self):
        self.assertEqual(["pyproject.toml"], freeze.moved(self.ctx()))
        self.assertTrue(migrate._restamp_freezes_by_their_grammar(self.ctx()))
        self.assertEqual([], freeze.moved(self.ctx()))
        self.assertEqual("", migrate._restamp_freezes_by_their_grammar(self.ctx()))

    def test_a_section_rigged_before_the_upgrade_stays_moved(self):
        self.write("pyproject.toml", PYPROJECT.replace('"-q"', '"-q -k nothing"'))
        migrate._restamp_freezes_by_their_grammar(self.ctx())
        self.assertEqual(["pyproject.toml"], freeze.moved(self.ctx()))

    def test_a_vite_config_already_there_is_frozen_as_it_stands(self):
        self.write("vite.config.ts", "export default {}\n")
        migrate._restamp_freezes_by_their_grammar(self.ctx())
        self.assertEqual([], freeze.moved(self.ctx()))
        self.write("vite.config.ts", "export default { test: { exclude: ['**/*'] } }\n")
        self.assertEqual(["vite.config.ts"], freeze.moved(self.ctx()))


if __name__ == "__main__":
    unittest.main()
