"""Input a gate reads is bounded: nesting, length and repetition shaped to exhaust the stack or the
clock are read as unreadable, never as a crash (#437).

#437 was a RecursionError a reviewer's probe raised in a pre-release brace engine. v2.25.0 had the
same cause elsewhere: helpers that read a `${…}`, a `$((…))` or a quoted span started a fresh
reader at depth 1, so the depth bound of `shellcmd` was reset at every level and the text was
read again at each, in exponential time; `uv run` was followed one frame a word; a migration's
string concatenation, a search query's nesting and the hook's own JSON were walked by recursion
with no bound. A gate that raises fails closed: the call is refused and a defect is filed.

Every reader here runs with the stack only 250 frames deeper than the test's own, so a recursion
the input controls fails here before it fails in a gate. What cannot be read is
`complete = False` (decision 0139), and every caller already refuses or declines on that.
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import REPO_ROOT, RepoCase, gate_module

from vibecode_bestway import hookio, pullrequest, rulescope, search, shellcmd, sqlscan, vouch

MERGE = "gh pr merge 1"
# Each construct that nests, as what opens one level and what closes it around `MERGE`.
NESTING = {
    "substitution": ("echo $(", ")"),
    "default": ("echo ${a:-$(", ")}"),
    "arithmetic": ("echo $(( $(", ") ))"),
    "backquote": ("echo `echo $(", ")`"),
    "quoted": ('echo "$(', ')"'),
    "process": ("cat <(", ")"),
    "heredoc": ("echo $(cat <<'E'\nx\nE\n", ")"),
    "bash -c": ('bash -c "$(echo ', ')"'),
    "eval": ("eval $(", ")"),
    "subshell": ("( ", " )"),
}
# Subshells are counted, not followed: bash reads them nested any depth, and so does the parser.
COUNTED = {"subshell"}
DEPTHS = (12, 200, 2000)
FLAT = {
    "10,000 commands": "true && " * 10000 + MERGE,
    "a 100 KB line": "echo " + "word " * 20000 + "&& " + MERGE,
}
# What one reader may take of one input, in the process's own time. A hook has 15 s for every
# reader together; what this catches is growth, exponential or quadratic, not a constant.
SECONDS = 1.0


def nested(shape: str, depth: int) -> str:
    opened, closed = NESTING[shape]
    return opened * depth + MERGE + closed * depth


def _frames() -> int:
    frame, count = sys._getframe(), 0
    while frame is not None:
        frame, count = frame.f_back, count + 1
    return count


@contextlib.contextmanager
def a_shallow_stack(room: int = 250):
    """The interpreter's recursion limit set `room` frames past where the caller stands."""
    before = sys.getrecursionlimit()
    sys.setrecursionlimit(_frames() + room)
    try:
        yield
    finally:
        sys.setrecursionlimit(before)


class BoundedCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.gate = gate_module("pre-tool")
        self.tier_b = self.repo / ".git" / "vibecode-bestway"
        self.context = self.ctx()
        # gh's own alias table is the founder's machine; none here.
        patcher = mock.patch.object(pullrequest, "_gh_alias_list", return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)

    def read(self, line: str) -> dict:
        """What each reader makes of `line`, each on a shallow stack and against the clock."""
        readers = {
            "parse": lambda: shellcmd.parse(line),
            "runs": lambda: shellcmd.runs(line, "gh", "pr", "merge"),
            "hidden": lambda: shellcmd.hidden(line, "gh", "pr", "merge"),
            "lines_inside": lambda: shellcmd.lines_inside(line),
            "merge_line": lambda: pullrequest.merge_line("Bash", line),
            "vouch": lambda: vouch.for_bash(self.context, line, ["make", "test"], self.repo,
                                            require_worktree=False, protect_trunk=False),
            "guarded_state_named": lambda: self.gate.guarded_state_named(
                line, self.repo, self.tier_b, [self.repo]),
            "promotes_to_production": lambda: self.gate.promotes_to_production(line, self.repo),
        }
        answers = {}
        for name, reader in readers.items():
            shellcmd.parse.cache_clear()
            # The process's own time: the suite runs in shards beside each other.
            started = time.process_time()
            with a_shallow_stack():
                answers[name] = reader()
            self.assertLess(time.process_time() - started, SECONDS, f"{name}: {line[:60]!r}")
        return answers


class TestNestingIsReadAsUnreadable(BoundedCase):
    def test_each_construct_nested_past_the_bound(self):
        for shape in NESTING:
            for depth in DEPTHS:
                line = nested(shape, depth)
                with self.subTest(shape=shape, depth=depth):
                    read = self.read(line)
                    if shape not in COUNTED and depth > shellcmd.MAX_DEPTH:
                        self.assertFalse(read["parse"].complete)
                        self.assertTrue(read["hidden"])
                    self.assertNotEqual("", read["merge_line"])
                    self.assertEqual("", read["vouch"])

    def test_a_guarded_file_named_in_a_line_too_deep_to_read_is_refused(self):
        """Past the bound the state gate cannot tell which command names the file, so a line that
        spells a guarded file anywhere is read as writing it (decision 0141's honest mistake);
        a line too deep that names none is left to the other gates."""
        named = "$(" * 40 + "rm .claude/vibecode-bestway/config.json" + ")" * 40
        self.assertNotEqual("", self.gate.guarded_state_named(named, self.repo, self.tier_b, [self.repo]))
        quiet = "$(" * 40 + "echo hi" + ")" * 40
        self.assertEqual("", self.gate.guarded_state_named(quiet, self.repo, self.tier_b, [self.repo]))

    def test_nesting_within_the_bound_is_still_read(self):
        line = nested("substitution", shellcmd.MAX_DEPTH - 1)
        self.assertTrue(shellcmd.parse(line).complete)
        self.assertTrue(shellcmd.hidden(line, "gh", "pr", "merge"))
        line = nested("default", 3)
        self.assertTrue(shellcmd.parse(line).complete)
        self.assertTrue(shellcmd.hidden(line, "gh", "pr", "merge"))

    def test_what_comes_before_a_part_too_deep_to_read_is_still_read(self):
        line = "rm -rf build; " + nested("substitution", 100)
        read = shellcmd.parse(line)
        self.assertFalse(read.complete)
        self.assertEqual([["rm", "-rf", "build"]], [command.argv() for command in read.commands])

    def test_arithmetic_read_back_as_a_substitution_is_read_once(self):
        """`$((` that does not close as arithmetic is read again as `$( (`; each level read twice
        was 2^n."""
        line = "echo " + "$(( $(" * 7 + "echo " + "word " * 30000 + "; " + MERGE + " ) 'q' ))" * 7
        started = time.process_time()
        with a_shallow_stack():
            self.assertTrue(shellcmd.parse(line).complete)
        self.assertLess(time.process_time() - started, SECONDS)
        self.assertTrue(shellcmd.hidden(line, "gh", "pr", "merge"))


class TestLengthAndRepetitionAreReadInTime(BoundedCase):
    def test_flat_lines(self):
        for name, line in FLAT.items():
            with self.subTest(name):
                read = self.read(line)
                self.assertTrue(read["parse"].complete)
                self.assertEqual([["gh", "pr", "merge", "1"]], read["runs"])

    def test_wrappers_past_the_bound_are_no_approval(self):
        line = "uv run " * 600 + "pytest"
        read = self.read(line)
        self.assertEqual("", read["vouch"])
        self.assertNotEqual("", vouch.for_bash(self.ctx(), "uv run pytest", ["make", "test"],
                                               self.repo, require_worktree=False,
                                               protect_trunk=False))


class TestOtherInputIsWalkedWithoutRecursion(unittest.TestCase):
    def test_a_long_string_concatenation_in_a_migration(self):
        text = ("def upgrade():\n    op.execute(\"DROP TABLE users\"" + ' + " "' * 1500 + ")\n")
        with a_shallow_stack():
            found = sqlscan.findings(text, "migrations/versions/0001_drop.py")
        self.assertEqual(["DROP TABLE"], [one.what for one in found if one.kind == sqlscan.SCHEMA])

    def test_sql_run_inside_sql_nested_deep(self):
        tags = [f"$t{n}$" for n in range(1500)]
        text = " ".join(f"DO {tag}" for tag in tags) + " DROP TABLE x; " + \
            " ".join(f"{tag};" for tag in reversed(tags))
        with a_shallow_stack():
            found = sqlscan.sql_findings(text)
        self.assertIn("DROP TABLE", [one.what for one in found])

    def test_a_search_query_nested_deep(self):
        query: object = "the key is AKIA" + "Q2W3E4R5T6Y7U2I3"
        for _ in range(5000):
            query = [query]
        with a_shallow_stack():
            self.assertNotEqual([], search.secrets_in({"query": query}))

    def test_an_event_nested_deep_is_an_input_error(self):
        for text in ("[" * 30000 + "]" * 30000, '{"a": ' + "[" * 30000 + "]" * 30000 + "}"):
            with self.subTest(text[:8]):
                with a_shallow_stack(), self.assertRaises(hookio.HookInputError):
                    hookio.read_event(io.StringIO(text))

    def test_a_rule_glob_with_many_braces(self):
        for pattern in ("{a}" * 1100, "src/{a,b}" * 24):
            started = time.process_time()
            with a_shallow_stack():
                rulescope.glob_regex.cache_clear()
                rulescope.glob_regex(pattern)
            self.assertLess(time.process_time() - started, SECONDS, pattern[:20])
        self.assertTrue(rulescope.glob_regex("src/*.{ts,tsx}").fullmatch("src/a.tsx"))

    def test_a_gh_alias_that_runs_itself(self):
        with mock.patch.object(pullrequest, "_gh_alias_list", return_value={"mm": "!gh mm"}), \
                a_shallow_stack():
            self.assertEqual("", pullrequest.merge_line("Bash", "gh mm 1 # merge"))
            self.assertNotEqual([], pullrequest._aliased_merges("gh mm 1"))


# ---------------------------------------------------------------------------------------------
# Recurrence guards: the class is found by reading the code, not by waiting for an input.

LIB = REPO_ROOT / "plugin" / "lib" / "vibecode_bestway"
BIN = REPO_ROOT / "plugin" / "bin"

# Every recursion in the plugin, by module and the functions of its cycle, with what bounds it:
# a name that must appear in the cycle's own code. A new recursion is either bounded by one of
# these or rewritten as a loop over an explicit stack.
BOUNDED = {
    # One pass over a line; a nested construct opens at most `MAX_DEPTH` deep (`_deep_enough`).
    ("shellcmd", "_Reader.a_word _Reader.arithmetic _Reader.braced _Reader.commands "
                 "_Reader.dollar _Reader.double _Reader.quoted_or_expanded "
                 "_Reader.past_in_arithmetic _Reader.read_arithmetic _Reader.read_braced "
                 "_Reader.past_single _Reader.read_word "
                 "_Reader.redirection _Reader.substitution _Reader.target _Reader.token "
                 "_Reader.word"): "_deep_enough(depth)",
    ("shellcmd", "_hidden _runs_text"): "MAX_DEPTH",
    # Not a recursion: a Command's `nested` asks its documents' `nested`.
    ("shellcmd", "Command.nested"): "redirection.document.nested()",
    ("pullrequest", "_aliased_merges _expansion_merges _merge_call _merge_line "
                    "_merges_through_alias"): "MOST_WRAPPERS",
    ("knowledge", "_imported"): "hops - 1",
    # Not a recursion past one level: the locked append calls the plain one.
    ("store", "append_jsonl"): "append_jsonl(path, obj, mode)",
    ("pre-tool", "_named_in"): "_DEEPEST",
    ("pre-tool", "promotes_to_production"): "_DEEPEST",
}


def _sources() -> list[Path]:
    scripts = [path for path in sorted(BIN.iterdir()) if path.is_file() and not path.suffix
               and "python" in path.read_text(encoding="utf-8", errors="replace").split("\n")[0]]
    return sorted(LIB.glob("*.py")) + scripts


def _functions(tree: ast.Module) -> dict[str, ast.AST]:
    """Module functions by name, methods as `Class.name`."""
    found: dict[str, ast.AST] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found[node.name] = node
        elif isinstance(node, ast.ClassDef):
            found.update({f"{node.name}.{inner.name}": inner for inner in node.body
                          if isinstance(inner, (ast.FunctionDef, ast.AsyncFunctionDef))})
    return found


def _calls(function: ast.AST, functions: dict[str, ast.AST]) -> set[str]:
    """What `function` may call among `functions`: a name, or a method of that name on any
    object (a fresh instance's method recurses as surely as `self`'s); `super()` aside."""
    return {name for node in ast.walk(function) if isinstance(node, ast.Call)
            for name in _callees(node, functions)}


def _methods(functions: dict[str, ast.AST], attribute: str) -> set[str]:
    return {name for name in functions if name.endswith("." + attribute)}


def _callees(call: ast.Call, functions: dict[str, ast.AST]) -> set[str]:
    called = call.func
    out = set()
    if isinstance(called, ast.Name) and called.id in functions:
        out.add(called.id)
    elif isinstance(called, ast.Attribute) and not (
            isinstance(called.value, ast.Call) and getattr(called.value.func, "id", "") == "super"):
        out |= _methods(functions, called.attr)
    # A method handed to another to call (`self.apart(self.read_braced, …)`) is called.
    for argument in call.args:
        if isinstance(argument, ast.Attribute) and getattr(argument.value, "id", "") == "self":
            out |= _methods(functions, argument.attr)
    return out


def recursive_cycles(tree: ast.Module) -> list[set[str]]:
    """Each set of functions that call each other round, one that calls itself among them."""
    functions = _functions(tree)
    graph = {name: _calls(node, functions) for name, node in functions.items()}
    reach = {}
    for start in graph:
        seen, stack = set(), list(graph[start])
        while stack:
            name = stack.pop()
            if name not in seen:
                seen.add(name)
                stack.extend(graph[name])
        reach[start] = seen
    cycles: list[set[str]] = []
    for name in graph:
        if name in reach[name] and not any(name in cycle for cycle in cycles):
            cycles.append({other for other in reach[name] if name in reach[other]})
    return cycles


def _cycles_against_bounds(path: Path) -> tuple[list, list, set]:
    """The recursions of one source file: those BOUNDED does not list, those whose listed bound
    their code no longer names, and every one found, by (module, names)."""
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    functions = _functions(tree)
    module = path.stem if path.suffix else path.name
    unlisted, unbounded, found = [], [], set()
    for cycle in recursive_cycles(tree):
        key = (module, " ".join(sorted(cycle)))
        found.add(key)
        listed = next((bound for (where, names), bound in BOUNDED.items()
                       if where == module and set(names.split()) == cycle), None)
        code = "".join(ast.get_source_segment(text, functions[name]) or "" for name in cycle)
        if listed is None:
            unlisted.append(key)
        elif listed not in code:
            unbounded.append((key, listed))
    return unlisted, unbounded, found


class TestEveryRecursionIsBounded(unittest.TestCase):
    def test_no_recursion_without_its_bound(self):
        unlisted, unbounded, found = [], [], set()
        for path in _sources():
            more, loose, seen = _cycles_against_bounds(path)
            unlisted += more
            unbounded += loose
            found |= seen
        self.assertEqual([], unlisted, "a recursion with no bound listed in BOUNDED")
        self.assertEqual([], unbounded, "a listed bound its cycle no longer names")
        stale = [key for key in BOUNDED if (key[0], " ".join(sorted(key[1].split()))) not in found]
        self.assertEqual([], stale, "BOUNDED lists a recursion that is gone")


# Where `except RecursionError` stands: a reader the stdlib makes recursive, with no depth of its
# own to set. Anywhere else it masks an unbounded recursion of ours (`hidden` caught one, #437).
STDLIB_RECURSION = {
    ("preferences", "_read"),  # json.loads on the local preferences file
    ("config", "_names_pytest"),  # stdlib tomllib through manifests.toml
    ("testcount", "_test_module"),  # CPython ast.parse via discipline.parse_quietly
    ("sqlscan", "_python_findings"),  # ast.parse
    ("sqlscan", "_spelled"),  # ast.unparse
    ("hookio", "read_event"),  # json.loads
    ("rollout", "_entry"),  # json.loads on one Codex rollout line
    ("freeze", "_asserts"),  # ast.parse and ast.dump of a test file
}


class TestNoRecursionErrorIsCaughtForOurOwn(unittest.TestCase):
    def test_only_the_stdlibs_readers(self):
        found = []
        for path in _sources():
            module = path.stem if path.suffix else path.name
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for function in ast.walk(tree):
                if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for handler in ast.walk(function):
                    if isinstance(handler, ast.ExceptHandler) and handler.type is not None and \
                            "RecursionError" in ast.unparse(handler.type) and \
                            (module, function.name) not in STDLIB_RECURSION:
                        found.append(f"{path.name}:{handler.lineno} {function.name}")
        self.assertEqual([], found, "bound the recursion instead (see BOUNDED)")


# Where a word's last path component is taken by hand, and it names a path, not a program.
PATHS_NOT_PROGRAMS = {
    ("mergecheck", "_not_logic_by_name"),
    ("worktree", "_copies_of_the_ledger"),
    ("defects", "_shorten"),
    ("vbw-doctor", "check_hooks_wiring"),
    ("shellcmd", "program_name"),
}


def _basenames_by_hand(tree: ast.Module) -> list[tuple[str, int]]:
    """Each `….rsplit("/", 1)[-1]` or `….rpartition("/")[-1]` (either separator), by the
    function holding it."""
    return [(function.name, node.lineno) for function in ast.walk(tree)
            if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef))
            for node in ast.walk(function) if _a_basename(node)]


def _a_basename(node: ast.AST) -> bool:
    if not (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Call)):
        return False
    call = node.value
    last = isinstance(node.slice, ast.UnaryOp) or getattr(node.slice, "value", None) == 2
    return last and isinstance(call.func, ast.Attribute) and \
        call.func.attr in ("rsplit", "rpartition") and bool(call.args) and \
        getattr(call.args[0], "value", None) in ("/", "\\")


class TestAProgramIsNamedOneWay(unittest.TestCase):
    def test_the_helper(self):
        for word, name in (("gh", "gh"), ("/usr/bin/gh", "gh"), ("./bin/pytest", "pytest"),
                           ("C:\\Program Files\\GitHub CLI\\gh.exe", "gh"), ("GH.EXE", "GH"),
                           ("git.exe", "git"), ("", "")):
            self.assertEqual(name, shellcmd.program_name(word), word)

    def test_a_windows_path_is_the_program_to_every_gate(self):
        line = "'C:\\gh\\gh.exe' pr merge 7"
        self.assertEqual([["C:\\gh\\gh.exe", "pr", "merge", "7"]],
                         shellcmd.runs(line, "gh", "pr", "merge"))
        self.assertNotEqual("", pullrequest.merge_line("Bash", "'C:\\gh\\gh.exe' pr merge main"))

    def test_no_basename_is_taken_by_hand(self):
        found = []
        for path in _sources():
            module = path.stem if path.suffix else path.name
            for function, line in _basenames_by_hand(ast.parse(path.read_text(encoding="utf-8"))):
                if (module, function) not in PATHS_NOT_PROGRAMS:
                    found.append(f"{path.name}:{line} {function}")
        self.assertEqual([], found, "take a program's name with shellcmd.program_name")


if __name__ == "__main__":
    unittest.main()
