"""Decision 0112: the project's own linter is asked about the lines the edits wrote, once the
batch they came in has resolved (#448).

The linters here are stand-ins kept where the project would keep the real ones (`.venv/bin`,
`node_modules/.bin`) and printing the JSON each real one prints: ruff 0.16's array with
`location.row`, ESLint 10's results with `messages`. The suite runs where neither is installed;
the tests marked for it ask a real ruff where there is one.

A batch is what Claude Code hands `PostToolBatch`: every call of one model reply, or every call
one Code Mode script made. A script's `edit(path, [[old, new], ...])` is one `Edit` call per
pair, each written before the next pair is applied (measured on 2.1.332, #448): a linter run
per call reads a file the batch has not finished writing. Each call in `tool_calls` carries its
input, `old_string` and `new_string` included, and its result as text, no patch (measured on
2.1.333, card 0105): the edits' lines are found by their strings in the file the batch left.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import stat
import sys
import unittest
from pathlib import Path

from helpers import REPO_ROOT, RepoCase, harness_matches

from claude_bestpractice import config, editcheck

RUFF_SAYS = [
    {"code": "F401", "message": "`os` imported but unused", "location": {"row": 1, "column": 8}},
    {"code": "E711", "message": "Comparison to `None`", "location": {"row": 3, "column": 6}},
]
ESLINT_SAYS = [{"filePath": "x", "messages": [
    {"ruleId": "no-unused-vars", "severity": 2, "message": "'a' is never used", "line": 2,
     "column": 7}]}]

# A stand-in ruff that reads the file it is handed, as the real one does: every line holding
# FLAGGED is a finding. What it says therefore depends on the file as it stands when it is run.
READS_THE_FILE = (
    "import json, sys\n"
    "rows = open(sys.argv[-1]).read().splitlines()\n"
    "print(json.dumps([{'code': 'X1', 'message': 'flagged', 'location': {'row': n, 'column': 1}}\n"
    "                  for n, row in enumerate(rows, 1) if 'FLAGGED' in row]))\n"
)


@unittest.skipIf(os.name == "nt", "the stand-in linters are POSIX scripts")
class EditLintCase(RepoCase):
    def a_linter(self, where: str, says: list | None, argv_to: str = "") -> None:
        """A program at `where` that prints `says` as JSON, or with None what the file it is
        handed holds (`READS_THE_FILE`); given `argv_to`, it appends there the arguments it
        was started with, one run a line."""
        record = (f"open({argv_to!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
                  if argv_to else "")
        body = READS_THE_FILE if says is None else f"print(json.dumps({says!r}))\n"
        script = self.write(where, f"#!{sys.executable}\nimport json, sys\n{record}{body}"
                                   "sys.exit(1)\n")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)

    def batch(self, *calls: tuple[str, str, dict], chat: str = "s1"):
        """The PostToolBatch Claude Code sends once every call of a batch has resolved, in the
        shape 2.1.333 gives it: each call's input, and its result as text, never the patch."""
        return self.run_hook("pr-opened", {
            "session_id": chat, "hook_event_name": "PostToolBatch",
            "tool_calls": [{"tool_name": tool, "tool_use_id": f"toolu_{n}",
                            "tool_response": "The file has been updated successfully.",
                            "tool_input": {"file_path": str(self.repo / relpath), **given}}
                           for n, (tool, relpath, given) in enumerate(calls)]})

    def edited(self, relpath: str, *new: str, tool: str = "Edit"):
        """One batch of edits that wrote each of `new` into the file, or with `Write` the
        whole of it as it stands: what the batch said."""
        if tool == "Write":
            return self.batch(("Write", relpath, {"content": (self.repo / relpath).read_text()}))
        return self.batch(*[(tool, relpath, {"old_string": "", "new_string": text}) for text in new])

    def context(self, proc) -> str:
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout or "{}").get("hookSpecificOutput", {}).get(
            "additionalContext", "")

    def test_the_findings_on_the_lines_the_edit_wrote_reach_the_session(self) -> None:
        self.write("pyproject.toml", "[tool.ruff]\nline-length = 100\n")
        self.write("app.py", "import os\nx = 1\nif x == None: pass\n")
        self.a_linter(".venv/bin/ruff", RUFF_SAYS)
        proc = self.edited("app.py", "import os", "if x == None: pass")
        said = self.context(proc)
        self.assertEqual("PostToolBatch", json.loads(proc.stdout)["hookSpecificOutput"][
            "hookEventName"])
        self.assertIn("ruff finds 2 problem(s) on the lines these edits wrote in app.py", said)
        self.assertIn("1:8  F401  `os` imported but unused", said)
        self.assertIn("3:6  E711", said)

    def test_a_finding_on_a_line_the_edit_did_not_write_is_not_said(self) -> None:
        self.write("ruff.toml", "")
        self.write("app.py", "import os\nx = 1\nif x == None: pass\n")
        self.a_linter(".venv/bin/ruff", RUFF_SAYS)
        said = self.context(self.edited("app.py", "if x == None: pass"))
        self.assertIn("1 problem(s)", said)
        self.assertNotIn("F401", said)

    def test_the_linter_is_asked_to_write_nothing(self) -> None:
        self.write("ruff.toml", "")
        self.write("app.py", "x = 1\n")
        argv = self.tmp / "argv.json"
        self.a_linter(".venv/bin/ruff", [], argv_to=str(argv))
        self.context(self.edited("app.py", "x = 1"))
        asked = json.loads(argv.read_text())
        self.assertEqual("check", asked[0])
        self.assertIn("--no-fix", asked)
        self.assertNotIn("--fix", asked)

    def test_eslint_is_the_projects_own_and_only_under_a_flat_config(self) -> None:
        self.write("web/eslint.config.mjs", "export default [];\n")
        self.write("web/src/a.ts", "const x = 1;\nconst a = 1;\n")
        self.a_linter("web/node_modules/.bin/eslint", ESLINT_SAYS)
        said = self.context(self.edited("web/src/a.ts", tool="Write"))
        self.assertIn("eslint finds 1 problem(s) on the lines these edits wrote in web/src/a.ts",
                      said)
        self.assertIn("2:7  no-unused-vars", said)

    def test_nothing_is_run_where_the_project_configures_no_linter(self) -> None:
        self.write("app.py", "import os\n")
        argv = self.tmp / "argv.json"
        self.a_linter(".venv/bin/ruff", RUFF_SAYS, argv_to=str(argv))
        self.assertEqual("", self.context(self.edited("app.py", "import os")))
        self.assertFalse(argv.exists())

    def test_a_linter_the_project_did_not_install_is_not_fetched(self) -> None:
        self.write("eslint.config.js", "export default [];\n")
        self.write("a.js", "const a = 1;\n")
        self.assertEqual("", self.context(self.edited("a.js", "const a = 1;")))

    def test_off_hands_the_edit_back_as_it_was(self) -> None:
        self.configure(lint_on_edit=False)
        self.write("ruff.toml", "")
        self.write("app.py", "import os\n")
        self.a_linter(".venv/bin/ruff", RUFF_SAYS)
        self.assertEqual("", self.context(self.edited("app.py", "import os")))
        self.assertEqual({"lint_on_edit": "off"}, config.switches_in("lint_on_edit off"))

    def test_a_linter_that_prints_no_json_is_silence(self) -> None:
        self.write("ruff.toml", "")
        self.write("app.py", "import os\n")
        script = self.write(".venv/bin/ruff", "#!/bin/sh\necho 'error: bad config' >&2\nexit 2\n")
        script.chmod(0o755)
        self.assertEqual("", self.context(self.edited("app.py", "import os")))

    def test_the_list_is_bounded(self) -> None:
        self.write("ruff.toml", "")
        self.write("app.py", "x = 1\n" * 40)
        many = [{"code": "E1", "message": "m", "location": {"row": row, "column": 1}}
                for row in range(1, 31)]
        self.a_linter(".venv/bin/ruff", many)
        said = self.context(self.edited("app.py", tool="Write"))
        self.assertIn("30 problem(s)", said)
        self.assertIn(f"and {30 - editcheck.MOST} more.", said)

    @unittest.skipUnless(shutil.which("ruff"), "no ruff on this machine")
    def test_a_real_ruff_is_read(self) -> None:
        self.write("pyproject.toml", "[tool.ruff.lint]\nselect = [\"F\"]\n")
        self.write("app.py", "import os\nx = 1\n")
        said = self.context(self.edited("app.py", "import os"))
        self.assertIn("F401", said)
        self.assertEqual("import os\nx = 1\n", (self.repo / "app.py").read_text())


@unittest.skipIf(os.name == "nt", "the stand-in linters are POSIX scripts")
class ABatchIsLintedAsItEndsCase(EditLintCase):
    """#448, and the guard against its return: what is said about a batch is what the linter
    finds in the file the whole batch wrote, on lines it wrote, once."""

    def pairs(self, relpath: str, *states: str) -> list[tuple[str, str, dict]]:
        """A script's batch edit as Claude Code runs it: the file starts as `states[0]` and ends
        as the last, each later state one pair's `Edit`. Its calls as the batch lists them, each
        with the lines it replaced and the lines it wrote."""
        self.write(relpath, states[-1])
        calls = []
        for before, after in zip(states, states[1:]):  # `pairwise` is 3.10's
            old, new = before.splitlines(keepends=True), after.splitlines(keepends=True)
            head = 0
            while head < min(len(old), len(new)) and old[head] == new[head]:
                head += 1
            tail = 0
            while tail < min(len(old), len(new)) - head and old[-1 - tail] == new[-1 - tail]:
                tail += 1
            calls.append(("Edit", relpath, {"old_string": "".join(old[head:len(old) - tail]),
                                            "new_string": "".join(new[head:len(new) - tail])}))
        return calls

    def test_no_finding_the_finished_file_lacks_is_said(self) -> None:
        self.write("ruff.toml", "")
        self.a_linter(".venv/bin/ruff", None)
        calls = self.pairs("app.py",
                   "a = 1\nb = FLAGGED\n",
                   "c = FLAGGED\na = 1\nb = FLAGGED\n",            # pair 1 writes a FLAGGED...
                   "c = 3\na = 1\nb = FLAGGED\n",                # ...pair 2 writes it away
                   "c = 3\na = 1\nb = FLAGGED\nd = FLAGGED\n",     # pair 3 writes one that stays
                   "e = 0\nf = 0\nc = 3\na = 1\nb = FLAGGED\nd = FLAGGED\n")  # pair 4 moves it
        said = self.context(self.batch(*calls))
        self.assertIn("1 problem(s)", said)
        self.assertIn("  6:1  X1  flagged", said)   # pair 3's line, where pair 4 left it
        self.assertNotIn("  5:1", said)           # in the file before the batch: not its own
        self.assertNotIn("  1:1", said)
        self.assertNotIn("  3:1", said)

    def test_a_batch_is_one_report_and_one_run_per_file(self) -> None:
        self.write("ruff.toml", "")
        argv = self.tmp / "argv.jsonl"
        self.a_linter(".venv/bin/ruff", None, argv_to=str(argv))
        calls = self.pairs("app.py", "a = 1\n", "a = FLAGGED\n", "a = FLAGGED\nb = FLAGGED\n",
                           "a = FLAGGED\nb = FLAGGED\nc = 1\n")
        said = self.context(self.batch(*calls))
        self.assertEqual(1, said.count("problem(s)"))
        self.assertEqual(1, said.count("  1:1  X1"))
        self.assertEqual(1, said.count("  2:1  X1"))
        self.assertEqual(1, len(argv.read_text().splitlines()))

    def test_the_next_batch_says_only_its_own_lines(self) -> None:
        self.write("ruff.toml", "")
        self.a_linter(".venv/bin/ruff", None)
        self.assertIn("1:1", self.context(self.batch(*self.pairs("app.py", "a = 1\n", "a = FLAGGED\n"))))
        said = self.context(self.batch(*self.pairs("app.py", "a = FLAGGED\n",
                                                   "a = FLAGGED\nb = FLAGGED\n")))
        self.assertIn("  2:1  X1", said)
        self.assertNotIn("  1:1", said)

    def test_a_batch_without_an_edit_says_nothing(self) -> None:
        self.write("ruff.toml", "")
        self.a_linter(".venv/bin/ruff", None)
        self.pairs("app.py", "a = 1\n", "a = FLAGGED\n")
        self.assertEqual("", self.context(self.batch(("Bash", "app.py", {"command": "true"}))))

    @unittest.skipUnless(shutil.which("ruff"), "no ruff on this machine")
    def test_a_real_ruff_is_not_told_of_a_name_a_later_pair_uses(self) -> None:
        """The issue's own repro: pair 1 imports, pair 2 uses; pair 1 calls, pair 2 defines;
        pair 1 writes a long line, pair 2 reflows it. Each pair alone is F401, F821, E501."""
        self.write("pyproject.toml", "[tool.ruff]\nline-length = 40\n"
                                     "[tool.ruff.lint]\nselect = [\"F\", \"E501\"]\n")
        long = "total = [" + ", ".join(str(n) for n in range(12)) + "]\n"
        calls = self.pairs("app.py",
                   "x = 1\n",
                   "from os import path\n\nx = 1\n",
                   "from os import path\n\nx = 1\nprint(path.sep)\n",
                   "from os import path\n\nx = 1\nprint(path.sep)\nprint(helper())\n",
                   "from os import path\n\n\ndef helper():\n    return 1\n\n\n"
                   "x = 1\nprint(path.sep)\nprint(helper())\n",
                   "from os import path\n\n\ndef helper():\n    return 1\n\n\n"
                   "x = 1\nprint(path.sep)\nprint(helper())\n" + long,
                   "from os import path\n\n\ndef helper():\n    return 1\n\n\n"
                   "x = 1\nprint(path.sep)\nprint(helper())\ntotal = [\n    1,\n    2,\n]\n")
        self.assertEqual("", self.context(self.batch(*calls)))


class WrittenLinesCase(unittest.TestCase):
    """The lines a batch's edits wrote, found by their strings in the file the batch left."""

    def setUp(self) -> None:
        import tempfile

        made = tempfile.TemporaryDirectory()
        self.addCleanup(made.cleanup)
        self.path = Path(made.name) / "app.py"
        self.path.write_text("a = 1\nb = 2\nc = 3\nd = 4\n")

    def lines(self, *calls: dict) -> set[int] | None:
        written = editcheck.written_in([{"tool_response": "", **call} for call in calls])
        return editcheck.lines_written(self.path, written[self.path])

    def an_edit(self, new: str, tool: str = "Edit") -> dict:
        return {"tool_name": tool, "tool_input": {"file_path": str(self.path), "old_string": "x",
                                                  "new_string": new}}

    def test_a_string_marks_each_line_it_spans_and_not_the_one_after_its_newline(self) -> None:
        self.assertEqual({2, 3}, self.lines(self.an_edit("b = 2\nc = 3\n")))

    def test_each_edit_of_the_batch_adds_its_lines(self) -> None:
        self.assertEqual({1, 4}, self.lines(self.an_edit("a = 1"), self.an_edit("d = 4")))
        self.assertEqual({1, 4}, self.lines({"tool_name": "MultiEdit", "tool_input": {
            "file_path": str(self.path),
            "edits": [{"old_string": "x", "new_string": "a = 1"},
                      {"old_string": "y", "new_string": "d = 4"}]}}))

    def test_a_string_written_away_and_a_deletion_mark_nothing(self) -> None:
        self.assertEqual(set(), self.lines(self.an_edit("gone = 0"), self.an_edit("")))

    def test_a_write_or_an_edit_without_its_string_is_every_line(self) -> None:
        self.assertIsNone(self.lines({"tool_name": "Write", "tool_input": {
            "file_path": str(self.path), "content": "a = 1\n"}}, self.an_edit("a = 1")))
        self.assertIsNone(self.lines({"tool_name": "Edit", "tool_input": {
            "file_path": str(self.path)}}))

    def test_a_call_of_another_tool_is_no_edit(self) -> None:
        self.assertEqual({}, editcheck.written_in([{"tool_name": "Bash", "tool_input": {
            "file_path": str(self.path)}}]))


class WiringCase(unittest.TestCase):
    HOOKS = json.loads((REPO_ROOT / "plugin" / "hooks" / "hooks.json").read_text())["hooks"]

    def test_an_edit_starts_no_process_of_pr_opened_before_its_batch_ends(self) -> None:
        """One process per batch, not one per edit (card 0105): the batch's calls say what
        each edit wrote."""
        entries = [entry for entry in self.HOOKS["PostToolUse"]
                   if any("pr-opened" in hook["command"] for hook in entry["hooks"])]
        self.assertTrue(entries)
        for tool in editcheck.EDIT_TOOLS:
            self.assertFalse(any(harness_matches(entry.get("matcher", ""), tool)
                                 for entry in entries), tool)

    def test_the_batch_reaches_pr_opened_and_claude_code_reads_no_matcher_there(self) -> None:
        entries = self.HOOKS.get("PostToolBatch", [])
        self.assertEqual(1, len(entries))
        self.assertNotIn("matcher", entries[0])
        self.assertEqual(["pr-opened"], [Path(hook["command"].strip('"')).name
                                         for hook in entries[0]["hooks"]])
        self.assertLessEqual(sum(len(listed) for listed in self.HOOKS.values()), 12)


LINTS = {"said", "findings"}


def called(call: ast.Call, in_editcheck: bool) -> str:
    """The name a call reaches the linter by: `editcheck.said(...)`, or `findings(...)` inside
    editcheck itself; "" for any other call."""
    func = call.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return func.attr if func.value.id == "editcheck" else ""
    return func.id if in_editcheck and isinstance(func, ast.Name) else ""


def lint_callers(path: Path):
    """Each function in `path` that runs the linter, as `file:function`."""
    for function in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names = {called(call, path.name == "editcheck.py") for call in ast.walk(function)
                     if isinstance(call, ast.Call)}
            if names & LINTS:
                yield f"{path.name}:{function.name}"


class OnlyTheBatchLintsCase(unittest.TestCase):
    """The recurrence guard for #448, swept over every gate and module: a linter is run from
    the PostToolBatch handler and nowhere else. Run from PostToolUse, or from anything a single
    call of a batch reaches, it reads a file the batch has not finished writing."""

    HANDLER = "_a_batch_resolved"

    def sources(self):
        for path in sorted((REPO_ROOT / "plugin" / "bin").iterdir()):
            if path.is_file() and path.read_text(encoding="utf-8", errors="replace").startswith(
                    "#!/usr/bin/env python3"):
                yield path
        yield from sorted((REPO_ROOT / "plugin" / "lib").rglob("*.py"))

    def test_nothing_but_the_batch_handler_runs_the_linter(self) -> None:
        callers = {caller for path in self.sources() for caller in lint_callers(path)}
        self.assertEqual({f"pr-opened:{self.HANDLER}", "editcheck.py:said"}, callers)

    def test_the_handler_is_reached_only_by_a_batch(self) -> None:
        tree = ast.parse((REPO_ROOT / "plugin" / "bin" / "pr-opened").read_text(encoding="utf-8"))
        guards = []
        for node in ast.walk(tree):
            if isinstance(node, ast.If) and any(
                    isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id == self.HANDLER for call in ast.walk(node)):
                guards.append(ast.unparse(node.test))
        self.assertTrue(guards)
        self.assertTrue(all("PostToolBatch" in guard for guard in guards), guards)


if __name__ == "__main__":
    unittest.main()
