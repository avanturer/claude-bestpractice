"""The review of #455's fix. A freeze holds what its tests reach, and a reference is resolved the
way the code that holds it would open it: a path from the test's directory or one above it, up to
the project root; a bare file name in the test's own directory or the fixtures/testdata directory
beside it. "Any file ending with this path" froze card B's `tests/b/fixtures/data.json` for card A,
which is #455 again. Then what the narrower set dropped against the directory sweep: aliased
TypeScript imports, snapshots and goldens by convention, a directory or glob a test names, bare
module names in `pytest_plugins` and `import_module`, a test file imported as a base, and a path
built at run time, which holds the test's own directory tree.
"""

from __future__ import annotations

import sys
import time

from pathlib import Path

from helpers import RepoCase

from claude_bestpractice import freeze, migrate

from test_a_freeze_holds_what_its_tests_reach import TEST_A1, TwoPlannersCase


class HeldCase(RepoCase):
    def held(self, *acceptance: str) -> set[str]:
        ctx = self.ctx()
        return set(freeze._frozen_set(ctx, list(acceptance), freeze._listed(ctx)))

    def assertHolds(self, held: set[str], *rels: str) -> None:
        for rel in rels:
            self.assertIn(rel, held)

    def assertLeaves(self, held: set[str], *rels: str) -> None:
        for rel in rels:
            self.assertNotIn(rel, held)


class TestAPathIsResolvedWhereTheCodeWouldOpenIt(HeldCase):
    def setUp(self) -> None:
        super().setUp()
        for card in ("a", "b"):
            self.write(f"tests/{card}/fixtures/data.json", "{}\n")
            self.write(f"tests/{card}/expected.json", "{}\n")

    def test_the_reviews_probe(self):
        files = set(freeze._listed(self.ctx()))
        self.assertEqual({"tests/a/fixtures/data.json"},
                         freeze._named_by("tests/a", "fixtures/data.json", files))
        self.assertEqual({"tests/a/expected.json"},
                         freeze._named_by("tests/a", "expected.json", files))
        self.assertEqual(set(), freeze._named_by("tests/c", "expected.json", files))

    def test_another_cards_file_of_the_same_path_or_name_is_not_held(self):
        self.write("tests/a/test_a.py", "DATA = 'fixtures/data.json'\nWANT = 'expected.json'\n"
                   "def test_a():\n    pass\n")
        held = self.held("tests/a/test_a.py")
        self.assertHolds(held, "tests/a/fixtures/data.json", "tests/a/expected.json")
        self.assertLeaves(held, "tests/b/fixtures/data.json", "tests/b/expected.json")

    def test_a_path_from_a_directory_above_or_the_root_is_held(self):
        self.write("tests/shared/rows.json", "{}\n")
        self.write("tests/a/test_a.py",
                   "ROWS = 'tests/shared/rows.json'\nUP = 'shared/rows.json'\n")
        self.assertHolds(self.held("tests/a/test_a.py"), "tests/shared/rows.json")

    def test_a_bare_name_is_looked_for_beside_the_test_and_in_its_fixtures(self):
        self.write("tests/a/fixtures/rows.json", "{}\n")
        self.write("tests/b/fixtures/rows.json", "{}\n")
        self.write("tests/a/test_a.py", "ROWS = 'rows.json'\n")
        held = self.held("tests/a/test_a.py")
        self.assertHolds(held, "tests/a/fixtures/rows.json")
        self.assertLeaves(held, "tests/b/fixtures/rows.json")


class TestAnAliasedImportIsResolvedByTheProjectsOwnConfig(HeldCase):
    def test_tsconfig_paths_and_base_url_with_comments_and_trailing_commas(self):
        self.write("tsconfig.json", '{\n  // the aliases\n  "compilerOptions": {\n'
                   '    "baseUrl": ".", /* from the root */\n'
                   '    "paths": {"@/*": ["./*"], "#kit": ["tests/kit/index.ts"],},\n  },\n}\n')
        self.write("tests/helpers.ts", "export const h = 1;\n")
        self.write("tests/kit/index.ts", "export const k = 1;\n")
        self.write("tests/base/rows.ts", "export const r = 1;\n")
        self.write("tests/other.ts", "export const o = 1;\n")
        self.write("tests/a.test.ts", "import { h } from '@/tests/helpers';\n"
                   "import { k } from '#kit';\nimport { r } from 'tests/base/rows';\n")
        held = self.held("tests/a.test.ts")
        self.assertHolds(held, "tests/helpers.ts", "tests/kit/index.ts", "tests/base/rows.ts")
        self.assertLeaves(held, "tests/other.ts")

    def test_a_comment_or_a_comma_inside_a_tsconfig_string_is_kept(self):
        self.write("tsconfig.json", '{"compilerOptions": {"baseUrl": "./", "about": "a,}", '
                   '"paths": {"@/*": ["tests//kit,}/*"]}}, "x": "/* not a comment */"}\n')
        self.write("tests/kit,}/kit.ts", "export const k = 1;\n")
        self.write("tests/a.test.ts", "import { k } from '@/kit';\n")
        self.assertHolds(self.held("tests/a.test.ts"), "tests/kit,}/kit.ts")

    def test_jest_module_name_mapper_in_package_json(self):
        self.write("package.json", '{"jest": {"moduleNameMapper": '
                   '{"^~kit/(.*)$": "<rootDir>/tests/kit/$1"}}}\n')
        self.write("tests/kit/rows.js", "module.exports = 1;\n")
        self.write("tests/kit/other.js", "module.exports = 2;\n")
        self.write("tests/a.test.js", "const rows = require('~kit/rows');\n")
        held = self.held("tests/a.test.js")
        self.assertHolds(held, "tests/kit/rows.js")
        self.assertLeaves(held, "tests/kit/other.js")

    def test_with_no_config_a_path_like_import_is_resolved_from_the_tests_and_above(self):
        self.write("tests/kit.ts", "export const k = 1;\n")
        self.write("tests/a.test.ts", "import { k } from 'tests/kit';\n"
                   "import { h } from '@/tests/kit';\n")
        self.assertHolds(self.held("tests/a.test.ts"), "tests/kit.ts")

    def test_an_alias_nothing_maps_reaches_nothing_beyond_its_path_form(self):
        self.write("tests/a/a.test.ts", "import { x } from '~/gone/x';\n")
        self.write("tests/a/lib/util.ts", "export const u = 1;\n")
        self.write("tests/a/stand.ts", "export const s = 1;\n")
        self.assertLeaves(self.held("tests/a/a.test.ts"), "tests/a/lib/util.ts", "tests/a/stand.ts")


class TestWhatATestOwnsByConventionIsHeld(HeldCase):
    def test_jest_and_syrupy_snapshots_of_the_frozen_tests_only(self):
        self.write("tests/a.test.js", "test('a', () => {});\n")
        self.write("tests/b.test.js", "test('b', () => {});\n")
        self.write("tests/__snapshots__/a.test.js.snap", "exports[`a 1`] = `1`;\n")
        self.write("tests/__snapshots__/b.test.js.snap", "exports[`b 1`] = `1`;\n")
        self.write("tests/test_a1.py", "def test_a1(snapshot):\n    assert 1 == snapshot\n")
        self.write("tests/__snapshots__/test_a1.ambr", "# serializer version: 1\n")
        self.write("tests/__snapshots__/test_a1/test_a1.raw", "1\n")
        self.write("tests/__snapshots__/test_b1.ambr", "# serializer version: 1\n")
        held = self.held("tests/a.test.js", "tests/test_a1.py")
        self.assertHolds(held, "tests/__snapshots__/a.test.js.snap",
                         "tests/__snapshots__/test_a1.ambr",
                         "tests/__snapshots__/test_a1/test_a1.raw")
        self.assertLeaves(held, "tests/__snapshots__/b.test.js.snap",
                          "tests/__snapshots__/test_b1.ambr")

    def test_go_testdata_beside_a_test_and_golden_files_by_the_tests_name(self):
        self.write("pkg/parse/parse_test.go", "package parse\n")
        self.write("pkg/parse/testdata/in.txt", "x\n")
        self.write("pkg/other/testdata/in.txt", "y\n")
        self.write("tests/test_render.py", "def test_render():\n    pass\n")
        self.write("tests/render_ok.golden", "ok\n")
        self.write("tests/parse_ok.golden", "ok\n")
        held = self.held("pkg/parse/parse_test.go", "tests/test_render.py")
        self.assertHolds(held, "pkg/parse/testdata/in.txt", "tests/render_ok.golden")
        self.assertLeaves(held, "pkg/other/testdata/in.txt", "tests/parse_ok.golden")

    def test_a_directory_a_test_names_is_held_whole_and_a_glob_by_what_it_matches(self):
        self.write("tests/cases/one.json", "{}\n")
        self.write("tests/cases/two.json", "{}\n")
        self.write("tests/data/rows.json", "{}\n")
        self.write("tests/data/notes.txt", "x\n")
        self.write("tests/test_a1.py", "import pathlib\nHERE = pathlib.Path(__file__).parent\n"
                   "CASES = sorted((HERE / 'cases').iterdir())\n"
                   "ROWS = sorted((HERE / 'data').glob('*.json'))\n")
        held = self.held("tests/test_a1.py")
        self.assertHolds(held, "tests/cases/one.json", "tests/cases/two.json",
                         "tests/data/rows.json")
        self.assertLeaves(held, "tests/data/notes.txt")

    def test_a_named_directory_beside_another_test_or_outside_the_tests_tree_is_not_held(self):
        self.write("tests/a/cases/one.json", "{}\n")
        self.write("tests/a/cases/test_b.py", "def test_b():\n    pass\n")
        self.write("tests/shared/one.json", "{}\n")
        self.write("tests/a/test_a.py", "import pathlib\nHERE = pathlib.Path(__file__).parent\n"
                   "CASES = HERE / 'cases'\nSHARED = HERE.parent / 'shared'\n")
        held = self.held("tests/a/test_a.py")
        self.assertLeaves(held, "tests/a/cases/one.json", "tests/shared/one.json")


class TestABareModuleNameIsResolvedAsPythonWould(HeldCase):
    def test_pytest_plugins_and_import_module(self):
        self.write("tests/fx_db.py", "import pytest\n")
        self.write("tests/stand.py", "ROWS = 1\n")
        self.write("tests/unused.py", "X = 1\n")
        self.write("tests/test_a1.py", "import importlib\npytest_plugins = ['fx_db']\n"
                   "STAND = importlib.import_module('stand')\n")
        held = self.held("tests/test_a1.py")
        self.assertHolds(held, "tests/fx_db.py", "tests/stand.py")
        self.assertLeaves(held, "tests/unused.py")

    def test_a_module_named_at_run_time_holds_no_tree(self):
        self.write("tests/a/stand.py", "ROWS = 1\n")
        self.write("tests/b/b_stand.py", "ROWS = 1\n")
        self.write("tests/a/test_a.py", "import importlib, os\n"
                   "STAND = importlib.import_module(os.environ['STAND'])\n")
        self.assertLeaves(self.held("tests/a/test_a.py"), "tests/a/stand.py", "tests/b/b_stand.py")

    def test_a_path_built_at_run_time_holds_what_the_tests_name_in_its_directory(self):
        self.write("tests/a/cases/one.json", "{}\n")
        self.write("tests/a/cases/two.json", "{}\n")
        self.write("tests/b/cases/one.json", "{}\n")
        self.write("tests/a/test_a.py", "import pathlib\nHERE = pathlib.Path(__file__).parent\n"
                   "def load(name):\n    return (HERE / 'cases' / f'{name}.json').read_text()\n"
                   "def test_a():\n    assert load('one')\n")
        held = self.held("tests/a/test_a.py")
        self.assertHolds(held, "tests/a/cases/one.json")
        self.assertLeaves(held, "tests/a/cases/two.json", "tests/b/cases/one.json")


class TestATestFileAFrozenTestImportsIsHeldAndFollowed(HeldCase):
    def test_product_code_shaped_like_a_test_is_never_held(self):
        self.write("src/__init__.py", "")
        self.write("src/test.py", "X = 1\n")
        self.write("src/tests_api.py", "X = 1\n")
        self.write("testing_utils.py", "X = 1\n")
        self.write("pkg/test_x.py", "from test_shared import S\n")
        self.write("pkg/test_shared.py", "S = 1\n")
        self.write("tests/test_a1.py", "from src import test\nimport src.tests_api\n"
                   "import testing_utils\n")
        held = self.held("tests/test_a1.py", "pkg/test_x.py")
        self.assertLeaves(held, "src/test.py", "src/tests_api.py", "testing_utils.py")
        self.assertHolds(held, "pkg/test_shared.py")

    def test_a_base_class_kept_in_a_test_file(self):
        self.write("tests/test_base.py", "from base_rows import ROWS\n\n\nclass Base:\n"
                   "    rows = ROWS\n")
        self.write("tests/base_rows.py", "ROWS = 2\n")
        self.write("tests/test_other.py", "def test_other():\n    pass\n")
        self.write("tests/test_a1.py", "from test_base import Base\n\n\n"
                   "class TestA(Base):\n    def test_a(self):\n        pass\n")
        held = self.held("tests/test_a1.py")
        self.assertHolds(held, "tests/test_base.py", "tests/base_rows.py")
        self.assertLeaves(held, "tests/test_other.py")


class TestRepair0069KeepsWhatTheRuleHolds(TwoPlannersCase):
    """The repair recomputes with the same functions as a freeze, so it lets go of another card's
    helper and keeps what a test owns by convention or imports as its base."""

    def test_a_snapshot_and_an_imported_test_file_survive_the_repair(self):
        self.write("tests/__snapshots__/test_a1.ambr", "# serializer version: 1\n")
        self.write("tests/test_base.py", "class Base:\n    pass\n")
        self.write("tests/test_a1.py", "from test_base import Base\n" + TEST_A1)
        self.frozen("tests/test_a1.py")
        record = self.record()
        self.assertHolds(set(record["paths"]), "tests/__snapshots__/test_a1.ambr",
                         "tests/test_base.py", "tests/a_stand.py")
        stray = freeze.blob_hashes(self.ctx(), ["tests/b_stand.py"])
        freeze.store.write_json(freeze.record_path(self.ctx(), self.card),
                                {**record, "paths": {**record["paths"], **stray}})
        repair = migrate._REPAIRS["0069-let-go-of-helpers-no-frozen-test-reaches"][1]
        self.assertTrue(repair(self.ctx()))
        self.assertEqual(record["paths"], self.record()["paths"])

    def assertHolds(self, held: set[str], *rels: str) -> None:
        for rel in rels:
            self.assertIn(rel, held)


class TestNoLoaderHoldsAnotherCardsFiles(HeldCase):
    """A loader that joins a name onto a directory (`FIX / name`) holds the files of that directory
    the reached files name, never the directory: card B's fixture beside card A's stays B's."""

    def test_this_repositorys_own_tests_hold_no_product_code_and_no_fixture_unnamed(self):
        from claude_bestpractice.gitctx import resolve

        ctx = resolve(Path(__file__).resolve().parent.parent)
        rel = "tests/test_a_freeze_resolves_what_its_tests_name.py"
        held = freeze.reached(ctx, [rel], freeze._listed(ctx))
        self.assertEqual([], sorted(path for path in held if not path.startswith("tests/")))
        self.assertEqual([], sorted(path for path in held if path.startswith("tests/fixtures/")))

    def test_a_helpers_module_loading_from_the_fixtures(self):
        self.write("tests/helpers.py", "from pathlib import Path\n"
                   "REPO_ROOT = Path(__file__).resolve().parent.parent\n"
                   "FIX = REPO_ROOT / 'tests' / 'fixtures'\n"
                   "def fixture(name):\n    return (FIX / name).read_text()\n")
        self.write("tests/fixtures/a.json", "{}\n")
        self.write("tests/fixtures/b.json", "{}\n")
        self.write("tests/test_a.py", "from helpers import fixture\n"
                   "def test_a():\n    assert fixture('a.json')\n")
        self.write("tests/test_b.py", "from helpers import fixture\n"
                   "def test_b():\n    assert fixture('b.json')\n")
        held = self.held("tests/test_a.py")
        self.assertHolds(held, "tests/helpers.py", "tests/fixtures/a.json")
        self.assertLeaves(held, "tests/fixtures/b.json")

    def test_a_conftest_loader_by_stem(self):
        self.write("tests/conftest.py", "import json\nfrom pathlib import Path\n"
                   "FIX = Path(__file__).parent / 'fixtures'\n"
                   "def load(name):\n    return json.loads((FIX / f'{name}.json').read_text())\n")
        self.write("tests/fixtures/a.json", "{}\n")
        self.write("tests/fixtures/b.json", "{}\n")
        self.write("tests/test_a.py", "from conftest import load\n"
                   "def test_a():\n    assert load('a') == {}\n")
        self.write("tests/test_b.py", "from conftest import load\n"
                   "def test_b():\n    assert load('b') == {}\n")
        held = self.held("tests/test_a.py")
        self.assertHolds(held, "tests/fixtures/a.json")
        self.assertLeaves(held, "tests/fixtures/b.json")

    def test_a_root_and_plugin_constant(self):
        self.write("tests/helpers.py", "from pathlib import Path\n"
                   "ROOT = Path(__file__).resolve().parent.parent\nPLUGIN = ROOT / 'plugin'\n"
                   "def tool(name):\n    return PLUGIN / 'bin' / name\n")
        self.write("plugin/bin/run", "#!/bin/sh\n")
        self.write("tests/fixtures/b.json", "{}\n")
        self.write("tests/support/b_stand.py", "B = 1\n")
        self.write("tests/test_a.py", "from helpers import tool\n"
                   "def test_a():\n    assert tool('run')\n")
        held = self.held("tests/test_a.py")
        self.assertHolds(held, "tests/helpers.py")
        self.assertLeaves(held, "plugin/bin/run", "tests/fixtures/b.json",
                          "tests/support/b_stand.py")

    def test_this_repositorys_checkup_test_holds_its_fixtures_through_an_imported_root(self):
        from claude_bestpractice.gitctx import resolve

        ctx = resolve(Path(__file__).resolve().parent.parent)
        held = freeze.reached(ctx, ["tests/test_checkup.py"], freeze._listed(ctx))
        fixtures = {f"tests/fixtures/checkup/{name}.jsonl" for name in (
            "hook-trouble", "routine-and-wrong", "state-refused", "stop-refused")}
        self.assertEqual(fixtures, {path for path in held if path.startswith("tests/fixtures/")})

    def test_a_root_imported_from_a_helper_by_name_or_through_its_module(self):
        self.write("tests/helpers.py", "from pathlib import Path\n"
                   "REPO_ROOT = Path(__file__).resolve().parent.parent\n")
        self.write("tests/kit.py", "from helpers import REPO_ROOT as ROOT\n")
        self.write("tests/fixtures/cases/a.json", "{}\n")
        self.write("tests/fixtures/cases/b.json", "{}\n")
        self.write("tests/fixtures/other/c.json", "{}\n")
        self.write("tests/fixtures/other/d.json", "{}\n")
        self.write("tests/test_a.py", "import helpers\nfrom kit import ROOT\n"
                   "FIX = ROOT / 'tests' / 'fixtures' / 'cases'\n"
                   "OTHER = helpers.REPO_ROOT / 'tests' / 'fixtures' / 'other'\n"
                   "def test_a():\n    assert (FIX / 'a.json').read_text()\n"
                   "    assert (OTHER / name()).read_text()\n"
                   "def name():\n    return 'c.json'\n")
        self.write("tests/test_b.py", "def test_b():\n    assert 'b.json' and 'd.json'\n")
        held = self.held("tests/test_a.py")
        self.assertHolds(held, "tests/fixtures/cases/a.json", "tests/fixtures/other/c.json")
        self.assertLeaves(held, "tests/fixtures/cases/b.json", "tests/fixtures/other/d.json")

    def test_a_name_the_file_binds_after_importing_it_is_its_own(self):
        self.write("tests/helpers.py", "from pathlib import Path\nHERE = Path(__file__).parent\n")
        self.write("tests/data/x.json", "{}\n")
        self.write("tests/unit/data/x.json", "{}\n")
        self.write("tests/unit/test_a.py", "from pathlib import Path\nfrom helpers import *\n"
                   "HERE = Path(__file__).parent\nDATA = HERE / 'data' / 'x.json'\n")
        held = self.held("tests/unit/test_a.py")
        self.assertHolds(held, "tests/unit/data/x.json")
        self.assertLeaves(held, "tests/data/x.json")

    def test_an_import_cycle_holds_the_same_in_any_order(self):
        self.write("tests/helpers.py", "from pathlib import Path\nimport kit\n"
                   "REPO_ROOT = Path(__file__).resolve().parent.parent\n")
        self.write("tests/kit.py", "from helpers import REPO_ROOT as ROOT\n")
        self.write("tests/data/b.json", "{}\n")
        self.write("tests/test_a.py", "import helpers\n")
        self.write("tests/test_b.py", "from kit import ROOT\n"
                   "B = ROOT / 'tests' / 'data' / 'b.json'\n")
        for tests in (["tests/test_b.py"], ["tests/test_a.py", "tests/test_b.py"],
                      ["tests/test_b.py", "tests/test_a.py"]):
            self.assertHolds(self.held(*tests), "tests/data/b.json")

    def test_a_chain_of_any_depth_holds_the_same_in_any_order(self):
        self.write("tests/h4.py", "from pathlib import Path\n"
                   "ROOT = Path(__file__).resolve().parent.parent\n")
        for upper, lower in (("h3", "h4"), ("h2", "h3"), ("h1", "h2")):
            self.write(f"tests/{upper}.py", f"from {lower} import ROOT\n")
        self.write("tests/data/a.json", "{}\n")
        self.write("tests/data/c.json", "{}\n")
        self.write("tests/test_a.py", "from h1 import ROOT\n"
                   "A = ROOT / 'tests' / 'data' / 'a.json'\n")
        self.write("tests/test_c.py", "from h4 import ROOT\n"
                   "C = ROOT / 'tests' / 'data' / 'c.json'\n")
        alone_a, alone_c = self.held("tests/test_a.py"), self.held("tests/test_c.py")
        self.assertHolds(alone_a, "tests/data/a.json")
        self.assertHolds(alone_c, "tests/data/c.json")
        for tests in (["tests/test_a.py", "tests/test_c.py"],
                      ["tests/test_c.py", "tests/test_a.py"]):
            self.assertEqual(alone_a | alone_c, self.held(*tests))

    def test_a_root_imported_under_try_or_if_keeps_its_static_path(self):
        self.write("tests/helpers.py", "from pathlib import Path\n"
                   "ROOT = Path(__file__).resolve().parent.parent\n")
        self.write("tests/data/a.json", "{}\n")
        self.write("tests/data/b.json", "{}\n")
        self.write("tests/test_a.py", "try:\n    from helpers import ROOT\n"
                   "except ImportError:\n    ROOT = None\n"
                   "A = ROOT / 'tests' / 'data' / 'a.json'\n")
        self.write("tests/test_b.py", "from pathlib import Path\nfrom helpers import ROOT\n"
                   "if ROOT is None:\n    ROOT = Path.cwd()\n"
                   "B = ROOT / 'tests' / 'data' / 'b.json'\n")
        self.assertHolds(self.held("tests/test_a.py"), "tests/data/a.json")
        self.assertHolds(self.held("tests/test_b.py"), "tests/data/b.json")

    def test_thirty_helpers_star_importing_each_other_are_read_in_time(self):
        count = 30
        for index in range(count):
            bound = "from pathlib import Path\nROOT = Path(__file__).resolve().parent.parent\n" \
                if index == 0 else ""
            self.write(f"tests/ring{index}.py", f"from ring{(index + 1) % count} import *\n{bound}")
        self.write("tests/data/c.json", "{}\n")
        self.write("tests/test_c.py", "from ring7 import *\n"
                   "C = ROOT / 'tests' / 'data' / 'c.json'\n")
        started = time.monotonic()
        held = self.held("tests/test_c.py")
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertHolds(held, "tests/data/c.json")

    def test_two_modules_extending_a_name_from_each_other_stay_bounded(self):
        """Each extends, under an `if`, the name it imports from the other: unbounded, the set of
        paths doubled on every pass, two million of them and 26 s for 26 helpers."""
        self.write("tests/a.py", "import os\nfrom b import R\nif os.environ.get('X'):\n"
                   "    R = R / 'a'\n")
        self.write("tests/b.py", "import os\nfrom pathlib import Path\ntry:\n    from a import R\n"
                   "except ImportError:\n    R = Path(__file__).parent\n"
                   "if os.environ.get('Y'):\n    R = R / 'b'\n")
        for index in range(26):
            self.write(f"tests/h{index}.py", "from a import R\n")
        self.write("tests/test_t.py", "".join(f"import h{index}\n" for index in range(26))
                   + "from a import R\nDATA = R / 'x.json'\n")
        started = time.monotonic()
        self.held("tests/test_t.py")
        self.assertLess(time.monotonic() - started, 2.0)

    def test_one_file_extending_a_name_under_many_ifs_stays_bounded(self):
        """Each `if c: R = R / 'pN'` doubled the paths within one pass: 20 made a million."""
        self.write("tests/helpers.py", "import os\nfrom pathlib import Path\nR = Path(__file__).parent\n"
                   + "".join(f"if os.environ.get('C{index}'):\n    R = R / 'p{index}'\n"
                             for index in range(24)))
        self.write("tests/test_t.py", "from helpers import R\nDATA = R / 'x.json'\n")
        started = time.monotonic()
        self.held("tests/test_t.py")
        self.assertLess(time.monotonic() - started, 2.0)

    def test_a_path_expression_thousands_deep_is_read_no_further(self):
        """`R / 'a' / 'a' …` parses at any length; read to its end it exhausted the stack."""
        self.write("tests/helpers.py", "from pathlib import Path\nR = Path(__file__).parent"
                   + " / 'a'" * 3000 + "\nS = Path(__file__).parents[10 ** 12]\n")
        self.write("tests/test_t.py", "from helpers import R, S\nDATA = R / 'x.json'\n")
        started = time.monotonic()
        self.held("tests/test_t.py")
        self.assertLess(time.monotonic() - started, 2.0)

    def test_a_file_no_reader_can_follow_is_read_in_time(self):
        """Each of these hung or crashed the freeze (#455 review): a chain `ast.parse` cannot nest
        through, a glob of a dozen stars against a long name, a line of escaped quotes left open,
        and JSON nested past the interpreter's depth."""
        self.write("tests/deep.py", "from pathlib import Path\nR = Path(__file__).parent"
                   + " / 'a'" * 60000 + "\n")
        self.write("tests/" + "a" * 120 + ".json", "{}\n")
        self.write("tests/stars.py", "from pathlib import Path\n"
                   "FOUND = list(Path(__file__).parent.glob('*a*a*a*a*a*a*a*a*a*a*a*ab'))\n")
        self.write("tests/quotes.js", '"' + '\\"' * 40000 + "\n")
        self.write("tsconfig.json", "[" * 100000 + "]" * 100000 + "\n")
        self.write("tests/test_t.py", "import deep\nimport stars\nDATA = 'quotes.js'\n")
        self.write("tests/t.test.ts", "import {h} from '@/tests/kit'\n")
        started = time.monotonic()
        self.held("tests/test_t.py")
        self.held("tests/t.test.ts")
        # Below 3.11 `ast.parse` builds the 60,000-deep chain later Pythons refuse at once, and the
        # walk over it takes about 5s unloaded on 3.9 (0.2s on 3.13): slow, not the hang this guards.
        self.assertLess(time.monotonic() - started, 5.0 if sys.version_info >= (3, 11) else 30.0)

    def test_a_quote_left_open_hides_no_other_kind_on_its_line(self):
        self.write("tests/fixtures/x.json", "{}\n")
        self.write("tests/t.test.js", "// don't read \"fixtures/x.json\" twice\n")
        self.assertHolds(self.held("tests/t.test.js"), "tests/fixtures/x.json")

    def test_many_folders_and_bare_globs_are_matched_in_time(self):
        """Every named folder times every bare glob times every file took seconds (#455 review)."""
        for folder in range(100):
            for index in range(8):
                self.write(f"tests/f{folder}/{index}.json", "{}\n")
        names = "".join(f"'f{folder}', " for folder in range(100))
        globs = "".join(f"'*{index}.json', " for index in range(160))
        self.write("tests/t.test.js", f"const a = [{names}];\nconst b = [{globs}];\n")
        started = time.monotonic()
        self.held("tests/t.test.js")
        self.assertLess(time.monotonic() - started, 2.0)

    def test_a_name_rebound_after_its_imports_settle_is_the_same_in_any_order(self):
        self.write("tests/a.py",
                   "from pathlib import Path\nROOT = Path(__file__).parent / 'adir'\n")
        self.write("tests/c.py",
                   "from pathlib import Path\nBASE = Path(__file__).parent / 'cdir'\n")
        self.write("tests/b.py", "from c import BASE\n")
        self.write("tests/adir/d.json", "{}\n")
        self.write("tests/cdir/x/d.json", "{}\n")
        self.write("tests/test_t.py", "from a import ROOT\nfrom b import BASE\n"
                   "ROOT = BASE / 'x'\nD = ROOT / 'd.json'\n")
        self.write("tests/test_u.py", "from b import BASE\n")
        for tests in (["tests/test_t.py"], ["tests/test_t.py", "tests/test_u.py"],
                      ["tests/test_u.py", "tests/test_t.py"]):
            held = self.held(*tests)
            self.assertHolds(held, "tests/cdir/x/d.json")
            self.assertLeaves(held, "tests/adir/d.json")

    def test_an_unconditional_import_replaces_what_the_name_held(self):
        self.write("tests/h.py",
                   "from pathlib import Path\nROOT = Path(__file__).parent / 'hdir'\n")
        self.write("tests/hdir/d.json", "{}\n")
        self.write("tests/own/d.json", "{}\n")
        self.write("tests/test_i.py", "from pathlib import Path\n"
                   "ROOT = Path(__file__).parent / 'own'\nfrom h import ROOT\n"
                   "D = ROOT / 'd.json'\n")
        held = self.held("tests/test_i.py")
        self.assertHolds(held, "tests/hdir/d.json")
        self.assertLeaves(held, "tests/own/d.json")

    def test_a_root_level_test(self):
        self.write("fixtures/a.json", "{}\n")
        self.write("fixtures/b.json", "{}\n")
        self.write("e2e/b_stand.py", "B = 1\n")
        self.write("test_root.py", "from pathlib import Path\nHERE = Path(__file__).parent\n"
                   "def load(name):\n    return (HERE / name).read_text()\n"
                   "def test_root():\n    assert load('fixtures/a.json')\n")
        held = self.held("test_root.py")
        self.assertHolds(held, "fixtures/a.json")
        self.assertLeaves(held, "fixtures/b.json", "e2e/b_stand.py")
