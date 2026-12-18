"""How many tests the SOURCE TREE contains, counted by this gate rather than reported.

Six rounds of adversarial verification defeated the evidence gate the same way each time,
one level lower every round:

    round 1   it trusted an artifact file          hand-written XML
    round 4   it trusted the exit code             `-` before a Makefile recipe
    round 5   it trusted the words "N failed"      stop printing them
    round 6   it trusted the count "N passed"      `@echo '2 passed in 0.03s'`

The pattern is not a sequence of oversights, it is one mistake made four times: every
signal above is written to stdout by a process whose command, whose recipe, and whose
source the agent controls. Reading that stream harder cannot fix it. The cheapest known
forgery is now a single shell word, and there is no fifth level that is any safer.

So this module counts tests the one way the gated party does not author: by reading the
test files and counting test declarations. It is not a runner and never executes
anything. Its only claim is arithmetic — "this tree declares 47 tests" — and the gate
compares that against what the run said it executed.

That is not a proof of correctness and is not sold as one. It closes the specific gap
that a run reporting far fewer tests than exist, or a tree that shed its tests between a
red record and a green one, now has to survive a comparison against a number the agent
would have to write real test declarations to move. Deleting the failing test and echoing
a passing summary both become visible; writing forty genuine tests to hide one failure is
a cost this plugin is content to impose.

Deliberately structural and deliberately dumb: regex over declarations, no imports, no
execution, no parsing of anything that could run. A wrong count costs a warning, and
executing a repository's code to count its tests would be a far worse trade.
"""

from __future__ import annotations

import ast
import configparser
import fnmatch
import os
import re
import shlex
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import hostos

# One pattern per ecosystem, matched against declarations rather than call sites. Each is
# anchored to the start of a line (allowing indentation) so that a string mentioning
# "def test_" inside a docstring does not inflate the count.
_PATTERNS: list[tuple[tuple[str, ...], re.Pattern]] = [
    ((".py",), re.compile(r"(?m)^\s*(?:async\s+)?def\s+test\w*\s*\(")),
    ((".go",), re.compile(r"(?m)^\s*func\s+(?:Test|Fuzz|Benchmark)\w*\s*\(")),
    ((".rs",), re.compile(r"(?m)^\s*#\[(?:test|tokio::test|rstest)\]")),
    ((".java", ".kt", ".kts"), re.compile(r"(?m)^\s*@Test\b")),
    ((".rb",), re.compile(r"(?m)^\s*(?:it|specify)\s+['\"]|^\s*def\s+test_\w+")),
    ((".php",), re.compile(r"(?m)^\s*public\s+function\s+test\w*\s*\(")),
    ((".cs",), re.compile(r"(?m)^\s*\[(?:Test|Fact|Theory)\]")),
    (
        (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"),
        # `it.each`, `test.concurrent` and `it.only` are still one declaration each;
        # `describe` is a grouping and is deliberately not counted.
        re.compile(r"(?m)^\s*(?:it|test)(?:\.\w+)*\s*(?:\(|`)"),
    ),
]

# Languages whose tests live INSIDE the source file rather than in a parallel test tree.
# Rust's `#[test]` in a `mod tests` block at the bottom of the module is the idiom, not the
# exception, so requiring a test-shaped path would count zero tests in most Rust projects
# — and a floor of zero guards nothing.
_INLINE_TEST_SUFFIXES = {".rs"}

_SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "vendor", "target",
    "dist", "build", ".tox", ".mypy_cache", ".pytest_cache", ".gradle",
}

MAX_FILES = 4_000
MAX_BYTES = 400_000


def count_in_text(text: str, suffix: str) -> int:
    for suffixes, pattern in _PATTERNS:
        if suffix in suffixes:
            return len(pattern.findall(text))
    return 0


def _clean(skip: list[str] | None) -> tuple[str, ...]:
    """The exclusion list, normalised. Empty for anything that is not a usable path."""
    return tuple(
        name.strip("/") for name in (skip or [])
        if isinstance(name, str) and name.strip()
    )


def _is_skipped(rel: str, skipped: tuple[str, ...]) -> bool:
    """A path the founder excluded, or a file underneath one."""
    return any(rel == name or rel.startswith(f"{name}/") for name in skipped)


def _pruned(parent: Path, name: str) -> bool:
    """A directory whose contents are never this tree's tests.

    Vendored and generated trees, anything hidden, and a nested checkout. Hidden is what
    covers the worktrees this plugin provisions under `.claude/worktrees/` — INSIDE the main
    checkout, so from there every sibling session's copy of the suite was counted as this
    tree's own, and one open tree was enough for the main checkout to "declare" twice the
    tests its runner executed: a narrowed run, by the arithmetic below. pytest leaves
    dot-directories alone by default for the same reason.
    """
    return name in _SKIP_DIRS or name.startswith(".") or hostos.exists(parent / name / ".git")


def _test_files(root: Path, skipped: tuple[str, ...], suffixes: set[str] | None = None):
    """Every file under `root` whose declarations count, in a stable order, bounded.

    A pruned walk, and every judgement made on the path RELATIVE to `root`. The loop it
    replaces enumerated and sorted the whole of `node_modules` before discarding it, and
    tested the absolute path's parts against the vendored names — so a repository cloned
    anywhere under a directory called `build` or `vendor` counted zero tests, and a floor of
    zero guards nothing.
    """
    wanted = suffixes or _ALL_SUFFIXES
    patterns = _python_files(root)
    seen = 0
    for path in _project_files(root):
        if not _counts(path, root, wanted, skipped, patterns):
            continue
        if seen >= MAX_FILES:
            return
        seen += 1
        yield path


def _project_files(root: Path):
    for current, dirs, files in os.walk(root):
        here = Path(current)
        dirs[:] = sorted(name for name in dirs if not _pruned(here, name))
        for name in sorted(files):
            yield here / name


def _counts(path: Path, root: Path, wanted: set[str], skipped: tuple[str, ...],
            patterns: tuple[str, ...]) -> bool:
    """A test file or its support (`a_test_path`, by the tree's `python_files` read once for the
    walk),
    of a language asked about, that the founder did not exclude."""
    if path.suffix not in wanted or not hostos.is_file(path):
        return False
    rel = path.relative_to(root).as_posix()
    if not _a_test(rel, patterns, True) and path.suffix not in _INLINE_TEST_SUFFIXES:
        return False
    return not _is_skipped(rel, skipped)


def _declarations(path: Path) -> int:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")[:MAX_BYTES]
    except OSError:
        return 0
    return count_in_text(text, path.suffix)


def count_tree(root: Path, skip: list[str] | None = None,
               suffixes: set[str] | None = None) -> int:
    """Test declarations under `root`. Zero when there are none, never an exception.

    Bounded on both file count and file size: this runs inside a Stop gate, and a gate
    that takes ten seconds on a large repository is a gate the founder switches off.

    `skip` is what the founder told the gate not to run. Without it, `witness_exclude`
    defeated itself: the run really did execute fewer tests than the tree declares, so the
    guard against a NARROWED run fired and every finish came back "something narrowed the
    run — not a witnessed pass". The guard is right in general and wrong here, because the
    narrowing was authored in a file the session cannot write (#158).

    `suffixes` counts those languages alone, every language without it. A run of one runner
    is held to the tests that runner runs: counted over every language, 27 pytest tests
    passing in a tree that also held 1,338 Vitest tests read as a run narrowed to a fiftieth
    of the suite, and its pass could clear nothing (#290).
    """
    return sum(_declarations(path) for path in _test_files(root, _clean(skip), suffixes))


def declared_in(paths: list[Path]) -> int:
    """Test declarations in these files alone: what a run of the card's tests is held to."""
    return sum(_declarations(path) for path in paths)


def per_suffix(root: Path, skip: list[str] | None = None) -> dict[str, int]:
    """Test declarations under `root` by the suffix of the file declaring them, from the walk
    `count_tree` makes: which languages a tree's tests are written in, and how many of each."""
    found: dict[str, int] = {}
    for path in _test_files(root, _clean(skip)):
        declared = _declarations(path)
        if declared:
            found[path.suffix] = found.get(path.suffix, 0) + declared
    return found


def declares(root: Path, suffix: str) -> bool:
    """Whether any test file under `root` declares a test in the language of `suffix`.

    Stops at the first one: this is asked before a runner is chosen, on every Stop.
    """
    return any(_declarations(path) for path in _test_files(root, (), {suffix}))


def files(root: Path, suffix: str = "", skip: list[str] | None = None) -> list[Path]:
    """The test files under `root` in the language of `suffix`, every language without one,
    from the walk the count makes.

    The same pruning and the same bound, so the files a run is planned around are the files
    its count is judged against.
    """
    return list(_test_files(root, _clean(skip), {suffix} if suffix else None))


_ALL_SUFFIXES = {suffix for suffixes, _ in _PATTERNS for suffix in suffixes}


_CASES = {"TestCase", "IsolatedAsyncioTestCase"}


def _stdlib_import(node: ast.AST) -> bool:
    return isinstance(node, ast.ImportFrom) and not node.level and node.module == "unittest"


def _case_bases(module: ast.Module) -> set[str]:
    names = set()
    for node in module.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "unittest":
                    prefix = alias.asname or "unittest"
                    names.add(f"{prefix}.TestCase")
                    names.add(f"{prefix}.IsolatedAsyncioTestCase")
        elif _stdlib_import(node):
            names.update(alias.asname or alias.name for alias in node.names if alias.name in _CASES)
    return names


_COLLECTION_HOOKS = {"load_tests", "pytest_plugins", "setup_module", "teardown_module", "setup_class",
                     "teardown_class", "setup_method", "teardown_method", "setup_function",
                     "teardown_function"}


def _binding_name(node: ast.AST) -> str:
    if isinstance(node, ast.alias):
        return node.asname or node.name
    if isinstance(node, ast.ClassDef):
        # An unknown base can supply tests or setup hooks regardless of the
        # subclass name and even when its own body is empty.
        if node.bases or node.keywords:
            raise ValueError("Unverified test class hierarchy")
        return node.name
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        return node.id
    return ""


def _ordinary_data(node: ast.AST) -> bool:
    if _stdlib_import(node):
        return all(alias.name != "*" and not alias.asname for alias in node.names)
    if isinstance(node, ast.AnnAssign):
        target = node.target
    elif isinstance(node, ast.Assign) and len(node.targets) == 1:
        target = node.targets[0]
    else:
        return False
    if isinstance(target, ast.Name) and target.id not in _COLLECTION_HOOKS:
        return isinstance(node.value, (ast.Constant, ast.List, ast.Dict, ast.Set, ast.Tuple))
    return False


def _plain_collection(module: ast.Module, cases: set[ast.ClassDef]) -> bool:
    # A test may be imported, assigned or inherited without a local def.
    pending = list(module.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in _COLLECTION_HOOKS:
                return False
            continue
        if _ordinary_data(node):
            continue
        name = "" if node in cases else _binding_name(node)
        if name in _COLLECTION_HOOKS or name == "*":
            return False
        if name.startswith(("test", "Test")):
            return False
        pending.extend(ast.iter_child_nodes(node))
    return True


def _test_module(source: str) -> ast.Module:
    from .discipline import parse_quietly

    try:
        module = parse_quietly(source)
    except RecursionError as exc:
        raise ValueError("Excessive nesting in test source") from exc
    for node in ast.walk(module):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "pytest":
            raise ValueError("Uses pytest")
        if isinstance(node, ast.alias) and node.name.split(".")[0] == "pytest":
            raise ValueError("Uses pytest")
    return module


def _only_cases(source: str, count: int) -> bool:
    """Every declaration must be a method on a discoverable unittest class."""
    if "unittest" not in source:
        return False
    module = _test_module(source)
    bases = _case_bases(module)
    cases = {node for node in module.body if isinstance(node, ast.ClassDef)
             and len(node.bases) == 1 and not node.keywords and _base_name(node.bases[0]) in bases}
    if not _plain_collection(module, cases):
        return False
    methods = sum(isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                  and item.name.startswith("test") for case in cases for item in case.body)
    return methods == count


def _base_name(base: ast.expr) -> str:
    if isinstance(base, ast.Name):
        return base.id
    if isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name):
        return f"{base.value.id}.{base.attr}"
    return ""


def _discovery_root(root: Path, path: Path, checked: set[Path]) -> str | None:
    if "unittest" not in runners_of(path.relative_to(root).as_posix(), root):
        return None
    directory = path.parent
    while directory != root:
        if not hostos.is_file(directory / "__init__.py"):
            if directory.parent == root and directory.name in ("test", "tests"):
                return directory.name
            return None
        if directory not in checked:
            _case_file(directory / "__init__.py")
            checked.add(directory)
        directory = directory.parent
    return ""


def _case_file(path: Path) -> str:
    if path.name == "conftest.py" or hostos.is_symlink(path):
        raise ValueError("Cannot assume unittest discovery")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Test source exceeds the scan limit")
    source = data.decode("utf-8-sig")
    if path.name == "__init__.py" and source and not _plain_collection(_test_module(source), set()):
        raise ValueError("Custom package collection")
    return source


def _case_sources(root: Path):
    # Configuration is loaded by tool hooks too. Bound the total parsed text.
    remaining = 4_000_000
    sources = (path for path in _project_files(root) if path.suffix == ".py" and hostos.is_file(path))
    for index, path in enumerate(sources, 1):
        source = _case_file(path)
        remaining -= len(source)
        if index == MAX_FILES or remaining < 0:
            raise ValueError("Incomplete test scan")
        # A TestCase can import an autouse fixture from any local module.
        # Inspect the import, without importing the module or counting its helpers.
        rel = path.relative_to(root).as_posix()
        count = count_in_text(source, ".py") if _a_test(rel, _PYTEST_DEFAULT, True) else 0
        if count or _pytest(rel, path.name, _PYTEST_DEFAULT):
            yield path, source, count
        elif "pytest" in source:
            _test_module(source)


def unittest_discovery(root: Path) -> list[str] | None:
    """Arguments for one stdlib run covering every Python test, or None if uncertain."""
    starts = set()
    checked: set[Path] = set()
    try:
        for path, source, count in _case_sources(root):
            if not count or not _only_cases(source, count):
                return None
            starts.add(_discovery_root(root, path, checked))
    except (OSError, ValueError, SyntaxError):
        return None
    if len(starts) != 1:
        return None
    start = starts.pop()
    if start is None:
        return None
    return ["-s", start] if start else []


def shortfall(declared: int, executed: int) -> float:
    """How much of the tree the run left untouched, 0.0 to 1.0.

    Zero when the run covered at least as much as the tree declares, which is the normal
    case — runners report parametrised cases individually, so `executed` routinely
    exceeds `declared` and that is not suspicious.
    """
    if declared <= 0 or executed < 0:
        return 0.0
    return max(0.0, (declared - executed) / declared)


# How much of the declared suite a run may miss before it stops counting as a witnessed
# green. Loose on purpose: parametrisation, generated cases and language-specific
# idioms all make the structural count approximate, and a false accusation here costs
# the founder a finish. Half the suite going missing is not approximation.
NARROW_RUN_SHORTFALL = 0.5

# How far above the declared count a run may report before it stops looking like the same
# suite. Parametrisation genuinely multiplies cases — one `@pytest.mark.parametrize` over
# twenty inputs is twenty reported tests from one declaration — so the ceiling has to be
# generous. It just cannot be infinite, which is what it was.
OVERCOUNT_CEILING = 30


def plausible(declared: int, executed: int) -> bool:
    """Whether a reported count could belong to this tree, bounded on BOTH sides.

    The first version of this comparison was one-sided: it caught a run that reported far
    FEWER tests than the tree declares, and blessed any number above. The two values have
    different authors — `declared` is counted here from the files, `executed` is parsed
    from the gated party's own stdout — so a one-sided bound is an open door on the side
    it does not check. The round-six forgery `@echo '2 passed'` needed one character to
    become `@echo '9999 passed'`, and that cleared any tree under twenty thousand tests.

    This does not make the number trustworthy. It makes a forged one have to be close to
    right, which means knowing the tree, which is strictly more work than typing 9999.
    """
    if declared <= 0 or executed < 0:
        return True
    if shortfall(declared, executed) >= NARROW_RUN_SHORTFALL:
        return False
    return executed <= declared * OVERCOUNT_CEILING


# ---------------------------------------------------------------------------------------------
# What a test is: a file a runner collects by its default naming (decision 0140), pytest's by the
# project's own `python_files` where it sets one. One classifier for every gate that asks, read
# on whole path components, never a word inside a name.

# pytest's `python_files` default.
_PYTEST_DEFAULT = ("test_*.py", "*_test.py")
# `unittest.loader.VALID_MODULE_NAME` and `discover`'s default `test*.py`, which Django's runner
# uses: so `tests.py` and `test.py`.
_UNITTEST_MODULE = re.compile(r"[_a-z]\w*\.py$", re.IGNORECASE)
# nose's default `testMatch` (`foo_tests.py`); the `\b` inside its class is a backspace. It skips
# a name starting with `.` or `_`, and `setup.py`.
_NOSE_MATCH = re.compile(r"(?:^|[\b_./-])[Tt]est")
_NOSE_IGNORED = re.compile(r"^[._]|^setup\.py$")
# Jest's and Vitest's script extensions, `?([mc])[jt]s?(x)`; `node --test` runs the plain ones.
_SCRIPT = re.compile(r"\.[mc]?[jt]sx?$")
_NODE_SCRIPT = re.compile(r"\.[mc]?[jt]s$")
# Jest's `**/?(*.)+(spec|test).ext`: the last dotted part of the stem is `test`s and `spec`s.
_JEST_STEM = re.compile(r"(?:^|\.)(?:spec|test)+$")
# `node --test`'s default names: `*.test`, `*-test`, `*_test`, `test-*`, `test`.
_NODE_STEM = re.compile(r"[.\-_]test$|^test-|^test$")
# Maven Surefire's default includes, over the classes of any JVM language.
_JUNIT = re.compile(r"(?:^Test\w*|\w*(?:Test|Tests|TestCase))\.(?:java|kt|groovy|scala)$")
# The suffix a language's own runner names its tests by: the go tool (not a name starting with
# `_` or `.`), PHPUnit, ExUnit, dart.
_SUFFIXES = re.compile(r"^[^._].*_test\.go$|Test\.php$|_test\.exs$|_test\.dart$")

# A directory a runner collects from: what lies there is its tests' support whatever it is
# called — a helper, a fixture, a snapshot. Each by the runner that gives it that role.
_SUPPORT_DIRS = frozenset({
    "tests",          # Cargo's integration tests; Playwright's scaffolded testDir; pytest's layout
    "test",           # node --test, mocha, minitest, ExUnit, dart, Maven's and Gradle's src/test
    "spec",           # RSpec, Jasmine
    "__tests__", "__snapshots__", "__mocks__",   # Jest's own names
    "e2e",            # Playwright's other scaffolded testDir, Cypress's `cypress/e2e`
    "cypress",        # Cypress's project folder: e2e, support, fixtures
    "testdata",       # the go tool, which builds nothing in it
    "Tests",          # SwiftPM's test targets; a .NET test project
    "Test",           # a .NET test project
})
# A .NET test project's directory by its templates' name, `App.Tests`: `dotnet test` runs a
# project the Test SDK marks, which only its `.csproj` says.
_DOTNET_TEST_PROJECT = (".Tests", ".Test")


def a_test_path(relpath: str, ctx: Any = None, *, support: bool = True) -> bool:
    """Is `relpath` a test's file: one a runner collects as tests (`runners_of`), or with
    `support` a file that serves them where a runner collects (a conftest, a fixture, a helper)?

    `ctx` (a `GitContext`, or a tree's root) reads the tree's pytest `python_files`; without it
    every runner's default answers. The one classifier: the count, the freeze, the review's
    test-only checks, the merge's route, the safety net, onboarding, the evidence gate's
    exemptions and the credential scan ask it."""
    return _a_test(_relative(relpath), _python_files(_root_of(ctx)), support)


def runners_of(relpath: str, ctx: Any = None) -> frozenset[str]:
    """The runners whose default naming, or the tree's `python_files`, collects `relpath`."""
    rel = _relative(relpath)
    *dirs, name = rel.split("/")
    patterns = _python_files(_root_of(ctx))
    return frozenset(runner for runner, collects in _RULES.items()
                     if collects(rel, dirs, name, patterns))


def _a_test(rel: str, patterns: tuple[str, ...], support: bool) -> bool:
    *dirs, name = rel.split("/")
    return any(collects(rel, dirs, name, patterns) for collects in _RULES.values()) or (
        support and (name == "conftest.py" or any(
            part in _SUPPORT_DIRS or part.endswith(_DOTNET_TEST_PROJECT) for part in dirs)))


def _relative(relpath: str) -> str:
    rel = str(relpath).replace("\\", "/")
    return rel[2:] if rel.startswith("./") else rel


def _root_of(ctx: Any) -> Path | None:
    return None if ctx is None else Path(getattr(ctx, "worktree_root", ctx))


def _pytest(rel: str, name: str, patterns: tuple[str, ...]) -> bool:
    """A `.py` file `python_files` matches as pytest's `fnmatch_ex` does: the name for a pattern
    with no `/`, else the path, below any directory."""
    return name.endswith(".py") and any(
        fnmatch.fnmatch(name, pattern) if "/" not in pattern
        else fnmatch.fnmatch("/" + rel, "*/" + pattern) for pattern in patterns)


def _stem(name: str) -> str:
    return name.rsplit(".", 1)[0]


_RULES: dict[str, Callable[[str, list[str], str, tuple[str, ...]], bool]] = {
    "pytest": lambda rel, dirs, name, patterns: _pytest(rel, name, patterns),
    "unittest": lambda rel, dirs, name, _: (bool(_UNITTEST_MODULE.match(name))
                                            and fnmatch.fnmatch(name, "test*.py")),
    "nose": lambda rel, dirs, name, _: (name.endswith(".py") and not _NOSE_IGNORED.search(name)
                                        and bool(_NOSE_MATCH.search(name))),
    "jest": lambda rel, dirs, name, _: bool(_SCRIPT.search(name)) and (
        "__tests__" in dirs or bool(_JEST_STEM.search(_stem(name)))),
    "node": lambda rel, dirs, name, _: bool(_NODE_SCRIPT.search(name)) and (
        "test" in dirs or bool(_NODE_STEM.search(_stem(name)))),
    "cypress": lambda rel, dirs, name, _: bool(re.search(r"\.cy\.[jt]sx?$", name)),
    "rspec": lambda rel, dirs, name, _: name.endswith("_spec.rb") and "spec" in dirs,
    "minitest": lambda rel, dirs, name, _: name.endswith("_test.rb") and "test" in dirs,
    "cargo": lambda rel, dirs, name, _: (dirs[-1:] == ["tests"] and name.endswith(".rs")
                                         or dirs[-2:-1] == ["tests"] and name == "main.rs"),
    "junit": lambda rel, dirs, name, _: bool(_JUNIT.match(name)),
    "suffix": lambda rel, dirs, name, _: bool(_SUFFIXES.search(name)),
}


# pytest's configuration files in the order it takes the first, each with the section that makes
# the file pytest's (as `witness._PYTEST_SECTIONS`); the first four are pytest's by name alone.
_PYTEST_CONFIGS = (("pytest.toml", "pytest"), (".pytest.toml", "pytest"), ("pytest.ini", "pytest"),
                   (".pytest.ini", "pytest"), ("pyproject.toml", "tool.pytest"),
                   ("tox.ini", "pytest"), ("setup.cfg", "tool:pytest"))
_READ: dict[str, tuple[tuple, tuple[str, ...]]] = {}


def _python_files(root: Path | None) -> tuple[str, ...]:
    """The tree's `python_files`, read again when a config file moves; the default without one."""
    if root is None:
        return _PYTEST_DEFAULT
    stamp = tuple(_stamp(root / name) for name, _ in _PYTEST_CONFIGS)
    kept = _READ.get(str(root))
    if kept is None or kept[0] != stamp:
        kept = (stamp, _configured_python_files(root) or _PYTEST_DEFAULT)
        _READ[str(root)] = kept
    return kept[1]


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def pytest_section(name: str, text: str, section: str) -> Any:
    """`section` of pytest's config file `name`, as `freeze.runner_section` reads it, and a TOML
    file below Python 3.11, which has no `tomllib`, by the plugin's own `manifests.toml`.

    What a project configures pytest to do is read the same on every Python: on 3.10 its
    `python_files` and `-n` in `pyproject.toml` went unread. A freeze's stamp still hashes such a
    file whole there (`freeze.section_hash`, decision 0135): stricter, which a stamp may be.
    Imported lazily, since `freeze` imports this module. Raises what the readers raise."""
    from . import freeze, manifests

    if name.endswith(".toml") and freeze.tomllib is None:
        return freeze._dotted(manifests.toml(text), section)
    return freeze.runner_section(name, text, section)


def _configured_python_files(root: Path) -> tuple[str, ...] | None:
    """`python_files` from the file pytest takes, read by `pytest_section`. A string is split as
    pytest splits an `args` option; `[tool.pytest]` holds it natively or under `ini_options`.
    Unreadable, it is the default."""
    for at, (name, section) in enumerate(_PYTEST_CONFIGS):
        try:
            part = pytest_section(name, (root / name).read_text(encoding="utf-8"), section)
        except (OSError, UnicodeDecodeError, ValueError, configparser.Error):
            continue
        if part is None and at >= 4:
            continue
        return _patterns(part if isinstance(part, dict) else {})
    return None


def _patterns(part: dict) -> tuple[str, ...] | None:
    value = part.get("python_files", (part.get("ini_options") or {}).get("python_files"))
    value = shlex.split(value) if isinstance(value, str) else value
    return tuple(value) if isinstance(value, list) and all(isinstance(v, str) for v in value) else None
