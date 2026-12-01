"""One test-file classifier, read from the runners' default naming (card 0047, decision 0140).

There were five: `testcount._TEST_FILE` (the count), `testcount.a_test_path` (redact, the merge
route), `freeze._TEST_NAME` (the acceptance tests), `reviewrules.TEST_FILE` (the test-only
checks), `safetynet._TEST_NAME`, besides `config._has_tests`'s globs and onboarding's "test" in
the path. Each was a list of examples, and they disagreed: `spec/models/user_spec.rb` was a test
to the merge route and not to a freeze, `src/FooTest.java` to the merge route and not to the
review, `config/latest.py` was a test to onboarding, and a `python_files = check_*.py` suite
was product code to all of them. Now `testcount.a_test_path` answers, from what each runner
collects by default and the project's pytest `python_files`, and it is checked against pytest,
unittest and `node --test` themselves on generated names.
"""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import RepoCase  # noqa: F401  (puts the plugin's library on the path)

from claude_bestpractice import (evidence, freeze, migrate, onboard, reviewrules, safetynet,
                                 testcount)

from test_the_tests_are_frozen_before_the_code import NEW_SYMBOL, FrozenCase

TEST_BODY = "def test_a():\n    pass\n"
CASE_BODY = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n"


class _Tree(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="one-classifier-"))
        self.addCleanup(shutil.rmtree, self.root, True)

    def put(self, rel: str, text: str = "") -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class TestWhatARunnerCollectsIsATest(unittest.TestCase):
    """The defaults, each by the runner that collects it."""

    def test_each_default_names_its_runner(self):
        cases = {
            "tests/test_web.py": "pytest", "app/web_test.py": "pytest", "app/tests.py": "unittest",
            "test.py": "unittest", "app/foo_tests.py": "nose", "app/web_test.go": "suffix",
            "src/__tests__/a.js": "jest", "src/web.test.ts": "jest", "src/web.spec.mjs": "jest",
            "src/web-test.cjs": "node", "test/a.js": "node", "spec/models/user_spec.rb": "rspec",
            "test/models/user_test.rb": "minitest", "src/FooTest.java": "junit",
            "src/FooTests.kt": "junit", "tests/FooTest.php": "suffix",
            "test/web_test.exs": "suffix", "test/web_test.dart": "suffix",
            "cypress/e2e/a.cy.ts": "cypress", "tests/integration.rs": "cargo",
        }
        for rel, runner in cases.items():
            with self.subTest(rel=rel):
                self.assertIn(runner, testcount.runners_of(rel), rel)
                self.assertTrue(testcount.a_test_path(rel, support=False), rel)

    def test_a_word_in_a_name_is_no_test(self):
        for rel in ("config/latest.py", "app/contest.py", "app/ABTest.py", "SpeedTest.py",
                    "app/special_settings.py", "src/attestation.ts", "app/fixtures/admin.json",
                    "src/latest.go", "src/protest.rb", "specs/a.py", "_test.go", "lib/a_test.go.txt"):
            with self.subTest(rel=rel):
                self.assertFalse(testcount.a_test_path(rel), rel)

    def test_what_lies_where_a_runner_collects_is_its_support(self):
        for rel in ("tests/helpers.py", "e2e/login.ts", "spec/support/factory.rb",
                    "src/__snapshots__/a.test.ts.snap", "pkg/testdata/in.json", "Test/x.cs",
                    "app/Tests/x.cs", "src/App.Tests/Calc.cs", "cypress/support/commands.js",
                    "conftest.py", "app/conftest.py"):
            with self.subTest(rel=rel):
                self.assertTrue(testcount.a_test_path(rel), rel)
                self.assertFalse(testcount.a_test_path(rel, support=False), rel)


class TestTheProjectsOwnConfigurationDecides(_Tree):
    def test_pytest_python_files_in_each_file_pytest_reads(self):
        configs = {"pytest.ini": "[pytest]\npython_files = check_*.py\n",
                   "tox.ini": "[pytest]\npython_files = check_*.py\n",
                   "setup.cfg": "[tool:pytest]\npython_files =\n    check_*.py\n",
                   "pyproject.toml": '[tool.pytest.ini_options]\npython_files = ["check_*.py"]\n'}
        for name, text in configs.items():
            with self.subTest(config=name):
                shutil.rmtree(self.root, True)
                self.put(name, text)
                self.assertFalse(testcount.a_test_path("app/check_web.py"))
                self.assertIn("pytest", testcount.runners_of("app/check_web.py", self.root))
                self.assertNotIn("pytest", testcount.runners_of("app/web_test.py", self.root))

    def test_the_first_file_pytest_reads_is_the_one(self):
        self.put("pytest.ini", "[pytest]\n")
        self.put("setup.cfg", "[tool:pytest]\npython_files = check_*.py\n")
        self.assertNotIn("pytest", testcount.runners_of("app/check_web.py", self.root))

    def test_a_configuration_changed_is_read_again(self):
        self.put("pytest.ini", "[pytest]\npython_files = check_*.py\n")
        self.assertIn("pytest", testcount.runners_of("check_a.py", self.root))
        later = self.root / "pytest.ini"
        later.write_text("[pytest]\npython_files = verify_*.py\n", encoding="utf-8")
        stat = later.stat()
        os.utime(later, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
        self.assertNotIn("pytest", testcount.runners_of("check_a.py", self.root))
        self.assertIn("pytest", testcount.runners_of("verify_a.py", self.root))


class TestEveryCallerAsksTheOneClassifier(_Tree):
    """The concrete disagreements between the five classifiers, each now one answer."""

    def test_the_old_classifiers_are_gone(self):
        self.assertFalse(hasattr(testcount, "is_test_file"))
        self.assertFalse(hasattr(testcount, "in_test_directory"))
        self.assertFalse(hasattr(reviewrules, "TEST_FILE"))
        self.assertFalse(hasattr(freeze, "_TEST_NAME"))
        self.assertFalse(hasattr(safetynet, "_TEST_NAME"))

    def test_the_review_reads_a_test_by_the_classifier(self):
        for rel in ("src/FooTest.java", "app/tests.py", "spec/models/user_spec.rb"):
            self.assertFalse(reviewrules.reviewed(rel), rel)
        self.assertTrue(reviewrules.reviewed("config/latest.py"))
        self.put("pytest.ini", "[pytest]\npython_files = check_*.py\n")
        self.assertFalse(reviewrules.reviewed("app/check_web.py", self.root))

    def test_onboarding_finds_no_test_in_a_word(self):
        self.assertFalse(onboard.has_test_files(["config/latest.py", "app/contest.py"], self.root))
        self.assertTrue(onboard.has_test_files(["config/latest.py", "spec/a_spec.rb"], self.root))

    def test_the_safety_net_reads_a_java_test(self):
        self.put("src/AuthTest.java", 'void anon() { // request without token\n  assert 401;\n}\n')
        self.assertTrue(safetynet.has_unauthenticated_test(self.root))

    def test_a_test_of_a_configured_suite_is_counted(self):
        self.put("pytest.ini", "[pytest]\npython_files = check_*.py\n")
        self.put("app/check_web.py", TEST_BODY * 1)
        self.assertEqual(1, testcount.count_tree(self.root))

    def test_a_test_hides_no_change_whatever_exempts_it(self):
        changed = ["docs/test_examples.py", "docs/guide.md", "tests/helpers.py"]
        self.assertEqual(["docs/test_examples.py", "tests/helpers.py"],
                         evidence.material_changes(changed, ["docs/", "tests/"]))


def _pytest_collects(root: Path) -> set[str]:
    proc = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p",
                           "no:cacheprovider", "--import-mode=importlib", "-c",
                           str(root / "pytest.ini"), "--rootdir", str(root), str(root)],
                          cwd=str(root), capture_output=True, text=True, timeout=300)
    found = set()
    for line in proc.stdout.splitlines():
        head = re.match(r"^(?:ERROR )?([^\s:]+\.py)(?:::| |$)", line)
        if head:
            found.add(Path(head.group(1)).resolve().relative_to(root.resolve()).as_posix()
                      if os.path.isabs(head.group(1)) else head.group(1))
    return found


_PY_PIECES = ("test", "tests", "Test", "test_", "_test", "check", "web", "la", "con", "it", "spec",
              "x")
# Never the root: pytest's importlib mode would read `tests.py` beside `tests/` as one module.
_PY_DIRS = ("src/", "app/", "tests/", "pkg/sub/", "test/")
_PYTHON_FILES = (None, "check_*.py", "*_check.py test_*.py", "tests/*.py", "*web*",
                 "test*.py", "*.py")


def _py_name(rng: random.Random) -> str:
    pieces = [rng.choice(_PY_PIECES) for _ in range(rng.randint(1, 3))]
    return rng.choice(_PY_DIRS) + rng.choice(("_", "", "-")).join(pieces) + ".py"


@unittest.skipUnless(shutil.which("git"), "no git")
class TestPytestItselfAgrees(_Tree):
    """Generated names under generated `python_files`, collected by pytest and asked of the rule."""

    def test_what_pytest_collects_is_what_the_rule_says(self):
        rng = random.Random(47)
        for python_files in _PYTHON_FILES:
            names = sorted({_py_name(rng) for _ in range(80)})
            with self.subTest(python_files=python_files):
                shutil.rmtree(self.root, True)
                self.put("pytest.ini", "[pytest]\n" + (f"python_files = {python_files}\n"
                                                       if python_files else ""))
                for rel in names:
                    self.put(rel, TEST_BODY)
                collected = _pytest_collects(self.root)
                said = {rel for rel in names if "pytest" in testcount.runners_of(rel, self.root)}
                self.assertEqual(collected, said)


def _unittest_runs(root: Path) -> set[str]:
    proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-v", "-s", str(root),
                           "-t", str(root)], cwd=str(root), capture_output=True, text=True,
                          timeout=300)
    # `test_a (pkg.mod.T.test_a)` from 3.11, `test_a (pkg.mod.T)` before it.
    modules = re.findall(r"^test_a \(([\w.]+)\.T(?:\.test_a)?\)", proc.stderr, re.M)
    return {module.replace(".", "/") + ".py" for module in modules}


class TestUnittestItselfAgrees(_Tree):
    """Generated names in packages, discovered by `unittest` (and so Django's runner)."""

    def test_what_unittest_discovers_is_what_the_rule_says(self):
        self.assertEqual(unittest.loader.VALID_MODULE_NAME.pattern,
                         testcount._UNITTEST_MODULE.pattern)
        rng = random.Random(470)
        names = sorted({rng.choice(("src/", "app/", "pkg/sub/")) + _py_name(rng).rsplit("/", 1)[1]
                        for _ in range(80)})
        for package in ("src", "app", "pkg", "pkg/sub"):
            self.put(f"{package}/__init__.py")
        for rel in names:
            self.put(rel, CASE_BODY)
        said = {rel for rel in names if "unittest" in testcount.runners_of(rel)}
        self.assertTrue(said)
        self.assertEqual(_unittest_runs(self.root), said)


def _node_runs(root: Path) -> set[str]:
    log = root.parent / f"{root.name}.log"
    env = {**os.environ, "LOG": str(log)}
    subprocess.run(["node", "--test"], cwd=str(root), env=env, capture_output=True,
                   timeout=300)
    seen = log.read_text(encoding="utf-8").split() if log.exists() else []
    log.unlink(missing_ok=True)
    return {Path(path).resolve().relative_to(root.resolve()).as_posix() for path in seen}


def _node_major_minor() -> tuple[int, int]:
    node = shutil.which("node")
    if not node:
        return (0, 0)
    said = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
    found = re.match(r"v(\d+)\.(\d+)", said)
    return (int(found.group(1)), int(found.group(2))) if found else (0, 0)


_JS_STEMS = ("test", "web", "x", "spec", "Test")
_JS_JOINS = ("", ".", "-", "_")
_JS_EXTS = ("js", "mjs", "cjs", "ts", "mts", "cts", "jsx", "py")
_JS_DIRS = ("", "src/", "test/", "test/sub/", "tests/", "a/test/", "__tests__/")
_REPORT = "process.getBuiltinModule('fs').appendFileSync(process.env.LOG, process.argv[1] + '\\n');\n"


@unittest.skipUnless(_node_major_minor() >= (23, 6), "node --test strips types from 23.6")
class TestNodeItselfAgrees(_Tree):
    """Generated names run by `node --test`'s default patterns and asked of the rule."""

    def test_what_node_runs_is_what_the_rule_says(self):
        rng = random.Random(4747)
        names = set()
        for _ in range(160):
            stem = rng.choice(_JS_JOINS).join(rng.choice(_JS_STEMS) for _ in range(rng.randint(1, 2)))
            names.add(f"{rng.choice(_JS_DIRS)}{stem}.{rng.choice(_JS_EXTS)}")
        for rel in names:
            self.put(rel, _REPORT)
        said = {rel for rel in names if "node" in testcount.runners_of(rel)}
        self.assertEqual(_node_runs(self.root), said)


class TestAFreezeRecordedBeforeKeepsItsWindow(FrozenCase):
    """A freeze standing at the upgrade took `app/tests.py` (Django's, unittest's) for product
    code; the freeze now leaves it out, so its snapshot never matched and its card's tests could
    not be amended. Repair 0063 takes it out of the snapshot, and nothing else."""

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        record = self.record()
        record["product"] = {**record["product"], "app/tests.py": "0" * 40}
        freeze.store.write_json(freeze.record_path(self.ctx(), self.card), record)

    def test_the_window_opens_again_after_the_repair(self):
        self.assertFalse(freeze.amendable(self.ctx(), self.record()))
        self.assertTrue(migrate._take_tests_out_of_a_freezes_product(self.ctx()))
        self.assertTrue(freeze.amendable(self.ctx(), self.record()))
        self.assertEqual("", migrate._take_tests_out_of_a_freezes_product(self.ctx()))

    def test_product_code_changed_before_the_upgrade_still_closes_it(self):
        self.write("app/core.py", "def old():\n    return 2\n")
        migrate._take_tests_out_of_a_freezes_product(self.ctx())
        self.assertFalse(freeze.amendable(self.ctx(), self.record()))


if __name__ == "__main__":
    unittest.main()
