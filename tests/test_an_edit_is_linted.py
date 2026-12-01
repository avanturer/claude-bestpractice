"""Decision 0112: the project's own linter is asked about the lines the edits wrote, once the
batch they came in has resolved (#448).

The linters here are stand-ins kept where the project would keep the real ones (`.venv/bin`,
`node_modules/.bin`) and printing the JSON each real one prints: ruff 0.16's array with
`location.row`, ESLint 10's results with `messages`. The suite runs where neither is installed;
the tests marked for it ask a real ruff where there is one.

A batch is what Claude Code hands `PostToolBatch`: every call of one model reply, or every call
one Code Mode script made. A script's `edit(path, [[old, new], ...])` is one `Edit` call per
pair, each written and handed to `PostToolUse` before the next pair is applied (measured on
2.1.332, #448): a linter run there reads a file the batch has not finished writing.
"""

from __future__ import annotations

import ast
import difflib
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


def a_patch(start: int, *lines: str) -> dict:
    """An edit's result as Claude Code hands PostToolUse: one hunk from `start`."""
    return {"type": "update", "structuredPatch": [
        {"oldStart": start, "newStart": start, "oldLines": 0, "newLines": 0, "lines": list(lines)}]}


def the_patch(before: str, after: str) -> dict:
    """The result Claude Code hands PostToolUse for an edit from `before` to `after`: its
    `structuredPatch`, hunks with three lines of context, numbered in the file as each side of
    this one edit has it."""
    hunks: list[dict] = []
    for row in difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=3):
        found = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", row)
        if found:
            hunks.append({"oldStart": int(found[1]), "oldLines": int(found[2] or 1),
                          "newStart": int(found[3]), "newLines": int(found[4] or 1), "lines": []})
        elif hunks and not row.startswith(("---", "+++")):
            hunks[-1]["lines"].append(row)
    return {"type": "update", "structuredPatch": hunks}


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

    def post(self, relpath: str, response: dict, tool: str = "Edit", chat: str = "s1",
             agent: str = ""):
        """The PostToolUse Claude Code sends once one edit's call has written the file."""
        return self.run_hook("pr-opened", {
            "session_id": chat, "hook_event_name": "PostToolUse", "tool_name": tool,
            "tool_use_id": "repl_e1", **({"agent_id": agent} if agent else {}),
            "tool_input": {"file_path": str(self.repo / relpath)}, "tool_response": response})

    def batch(self, *calls: tuple[str, str], chat: str = "s1", agent: str = ""):
        """The PostToolBatch Claude Code sends once every call of a batch has resolved, in the
        shape its 2.1.332 schema gives: each call's `tool_response` is the text of its result,
        which for an edit a script made is "", never the patch."""
        return self.run_hook("pr-opened", {
            "session_id": chat, "hook_event_name": "PostToolBatch",
            **({"agent_id": agent} if agent else {}),
            "tool_calls": [{"tool_name": tool, "tool_use_id": f"repl_{n}", "tool_response": "",
                            "tool_input": {"file_path": str(self.repo / relpath)}}
                           for n, (tool, relpath) in enumerate(calls)]})

    def edited(self, relpath: str, response: dict | None = None, tool: str = "Edit"):
        """One edit in a batch of its own, as a direct call makes it: what the batch said."""
        self.assertEqual("", self.context(self.post(relpath, response if response is not None
                                                    else a_patch(1, "+import os", " x = 1",
                                                                 "-if x == None:",
                                                                 "+if x == None: pass"), tool)))
        return self.batch((tool, relpath))

    def context(self, proc) -> str:
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout or "{}").get("hookSpecificOutput", {}).get(
            "additionalContext", "")

    def test_the_findings_on_the_lines_the_edit_wrote_reach_the_session(self) -> None:
        self.write("pyproject.toml", "[tool.ruff]\nline-length = 100\n")
        self.write("app.py", "import os\nx = 1\nif x == None: pass\n")
        self.a_linter(".venv/bin/ruff", RUFF_SAYS)
        proc = self.edited("app.py")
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
        said = self.context(self.edited("app.py", a_patch(3, "-if x is None: pass",
                                                          "+if x == None: pass")))
        self.assertIn("1 problem(s)", said)
        self.assertNotIn("F401", said)

    def test_the_linter_is_asked_to_write_nothing(self) -> None:
        self.write("ruff.toml", "")
        self.write("app.py", "x = 1\n")
        argv = self.tmp / "argv.json"
        self.a_linter(".venv/bin/ruff", [], argv_to=str(argv))
        self.context(self.edited("app.py"))
        asked = json.loads(argv.read_text())
        self.assertEqual("check", asked[0])
        self.assertIn("--no-fix", asked)
        self.assertNotIn("--fix", asked)

    def test_eslint_is_the_projects_own_and_only_under_a_flat_config(self) -> None:
        self.write("web/eslint.config.mjs", "export default [];\n")
        self.write("web/src/a.ts", "const x = 1;\nconst a = 1;\n")
        self.a_linter("web/node_modules/.bin/eslint", ESLINT_SAYS)
        said = self.context(self.edited("web/src/a.ts", tool="Write",
                                        response={"type": "create", "structuredPatch": []}))
        self.assertIn("eslint finds 1 problem(s) on the lines these edits wrote in web/src/a.ts",
                      said)
        self.assertIn("2:7  no-unused-vars", said)

    def test_nothing_is_run_where_the_project_configures_no_linter(self) -> None:
        self.write("app.py", "import os\n")
        argv = self.tmp / "argv.json"
        self.a_linter(".venv/bin/ruff", RUFF_SAYS, argv_to=str(argv))
        self.assertEqual("", self.context(self.edited("app.py")))
        self.assertFalse(argv.exists())

    def test_a_linter_the_project_did_not_install_is_not_fetched(self) -> None:
        self.write("eslint.config.js", "export default [];\n")
        self.write("a.js", "const a = 1;\n")
        self.assertEqual("", self.context(self.edited("a.js")))

    def test_off_hands_the_edit_back_as_it_was(self) -> None:
        self.configure(lint_on_edit=False)
        self.write("ruff.toml", "")
        self.write("app.py", "import os\n")
        self.a_linter(".venv/bin/ruff", RUFF_SAYS)
        self.assertEqual("", self.context(self.edited("app.py")))
        self.assertEqual({"lint_on_edit": "off"}, config.switches_in("lint_on_edit off"))

    def test_a_linter_that_prints_no_json_is_silence(self) -> None:
        self.write("ruff.toml", "")
        self.write("app.py", "import os\n")
        script = self.write(".venv/bin/ruff", "#!/bin/sh\necho 'error: bad config' >&2\nexit 2\n")
        script.chmod(0o755)
        self.assertEqual("", self.context(self.edited("app.py")))

    def test_the_list_is_bounded(self) -> None:
        self.write("ruff.toml", "")
        self.write("app.py", "x = 1\n" * 40)
        many = [{"code": "E1", "message": "m", "location": {"row": row, "column": 1}}
                for row in range(1, 31)]
        self.a_linter(".venv/bin/ruff", many)
        said = self.context(self.edited("app.py", {"type": "create"}))
        self.assertIn("30 problem(s)", said)
        self.assertIn(f"and {30 - editcheck.MOST} more.", said)

    @unittest.skipUnless(shutil.which("ruff"), "no ruff on this machine")
    def test_a_real_ruff_is_read(self) -> None:
        self.write("pyproject.toml", "[tool.ruff.lint]\nselect = [\"F\"]\n")
        self.write("app.py", "import os\nx = 1\n")
        said = self.context(self.edited("app.py", a_patch(1, "+import os", " x = 1")))
        self.assertIn("F401", said)
        self.assertEqual("import os\nx = 1\n", (self.repo / "app.py").read_text())


@unittest.skipIf(os.name == "nt", "the stand-in linters are POSIX scripts")
class ABatchIsLintedAsItEndsCase(EditLintCase):
    """#448, and the guard against its return: what is said about a batch is what the linter
    finds in the file the whole batch wrote, on lines it wrote, once."""

    def pairs(self, relpath: str, *states: str, chat: str = "s1", agent: str = "") -> None:
        """A script's batch edit as Claude Code runs it: the file starts as `states[0]`, and
        each later state is one pair's `Edit`, written to disk and then handed to PostToolUse,
        which must say nothing, before the next pair is applied."""
        self.write(relpath, states[0])
        for before, after in zip(states, states[1:]):  # `pairwise` is 3.10's
            self.write(relpath, after)
            self.assertEqual("", self.context(self.post(relpath, the_patch(before, after),
                                                        chat=chat, agent=agent)))

    def test_no_finding_the_finished_file_lacks_is_said(self) -> None:
        self.write("ruff.toml", "")
        self.a_linter(".venv/bin/ruff", None)
        self.pairs("app.py",
                   "a = 1\nb = FLAGGED\n",
                   "c = FLAGGED\na = 1\nb = FLAGGED\n",            # pair 1 writes a FLAGGED...
                   "c = 3\na = 1\nb = FLAGGED\n",                # ...pair 2 writes it away
                   "c = 3\na = 1\nb = FLAGGED\nd = FLAGGED\n",     # pair 3 writes one that stays
                   "e = 0\nf = 0\nc = 3\na = 1\nb = FLAGGED\nd = FLAGGED\n")  # pair 4 moves it
        said = self.context(self.batch(*[("Edit", "app.py")] * 4))
        self.assertIn("1 problem(s)", said)
        self.assertIn("  6:1  X1  flagged", said)   # pair 3's line, where pair 4 left it
        self.assertNotIn("  5:1", said)           # in the file before the batch: not its own
        self.assertNotIn("  1:1", said)
        self.assertNotIn("  3:1", said)

    def test_a_batch_is_one_report_and_one_run_per_file(self) -> None:
        self.write("ruff.toml", "")
        argv = self.tmp / "argv.jsonl"
        self.a_linter(".venv/bin/ruff", None, argv_to=str(argv))
        self.pairs("app.py", "a = 1\n", "a = FLAGGED\n", "a = FLAGGED\nb = FLAGGED\n",
                   "a = FLAGGED\nb = FLAGGED\nc = 1\n")
        said = self.context(self.batch(*[("Edit", "app.py")] * 3))
        self.assertEqual(1, said.count("problem(s)"))
        self.assertEqual(1, said.count("  1:1  X1"))
        self.assertEqual(1, said.count("  2:1  X1"))
        self.assertEqual(1, len(argv.read_text().splitlines()))

    def test_the_next_batch_says_only_its_own_lines(self) -> None:
        self.write("ruff.toml", "")
        self.a_linter(".venv/bin/ruff", None)
        self.pairs("app.py", "a = 1\n", "a = FLAGGED\n")
        self.assertIn("1:1", self.context(self.batch(("Edit", "app.py"))))
        self.pairs("app.py", "a = FLAGGED\n", "a = FLAGGED\nb = FLAGGED\n")
        said = self.context(self.batch(("Edit", "app.py")))
        self.assertIn("  2:1  X1", said)
        self.assertNotIn("  1:1", said)

    def test_a_batch_says_nothing_of_another_chats_edits(self) -> None:
        self.write("ruff.toml", "")
        self.a_linter(".venv/bin/ruff", None)
        self.pairs("app.py", "a = 1\n", "a = FLAGGED\n", agent="agent-a")
        self.assertEqual("", self.context(self.batch(("Edit", "app.py"), agent="agent-b")))
        self.assertIn("1:1", self.context(self.batch(("Edit", "app.py"), agent="agent-a")))

    def test_a_batch_without_an_edit_says_nothing(self) -> None:
        self.write("ruff.toml", "")
        self.a_linter(".venv/bin/ruff", None)
        self.pairs("app.py", "a = 1\n", "a = FLAGGED\n")
        self.assertEqual("", self.context(self.batch(("Bash", "app.py"))))

    @unittest.skipUnless(shutil.which("ruff"), "no ruff on this machine")
    def test_a_real_ruff_is_not_told_of_a_name_a_later_pair_uses(self) -> None:
        """The issue's own repro: pair 1 imports, pair 2 uses; pair 1 calls, pair 2 defines;
        pair 1 writes a long line, pair 2 reflows it. Each pair alone is F401, F821, E501."""
        self.write("pyproject.toml", "[tool.ruff]\nline-length = 40\n"
                                     "[tool.ruff.lint]\nselect = [\"F\", \"E501\"]\n")
        long = "total = [" + ", ".join(str(n) for n in range(12)) + "]\n"
        self.pairs("app.py",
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
        self.assertEqual("", self.context(self.batch(*[("Edit", "app.py")] * 6)))


class TouchedLinesCase(unittest.TestCase):
    def test_added_lines_are_counted_from_the_hunks_start(self) -> None:
        self.assertEqual({11, 12}, editcheck.touched(a_patch(10, " a", "+b", "+c", " d")))

    def test_a_removed_line_marks_the_line_now_in_its_place(self) -> None:
        self.assertEqual({11}, editcheck.touched(a_patch(10, " a", "-b", " c")))

    def test_an_empty_line_in_a_hunk_is_context(self) -> None:
        self.assertEqual({12}, editcheck.touched(a_patch(10, " a", "", "+c")))

    def test_the_no_newline_marker_is_no_line(self) -> None:
        self.assertEqual({11}, editcheck.touched(a_patch(10, " a", "+b", "\\ No newline at end of file")))

    def test_a_created_file_and_a_missing_patch_are_every_line(self) -> None:
        self.assertIsNone(editcheck.touched({"type": "create", "structuredPatch": []}))
        self.assertIsNone(editcheck.touched({}))

    def test_an_identical_write_touched_nothing(self) -> None:
        self.assertEqual(set(), editcheck.touched({"type": "update", "structuredPatch": []}))

    def test_a_hunk_without_its_lines_is_its_range(self) -> None:
        self.assertEqual({4, 5, 6}, editcheck.touched(
            {"structuredPatch": [{"newStart": 4, "newLines": 3}]}))


class CarriedLinesCase(unittest.TestCase):
    """The lines an earlier edit wrote, renumbered as a later edit of the same file leaves it."""

    def test_a_line_above_the_edit_stays_and_one_below_moves_by_what_it_added(self) -> None:
        before = "a\nb\nc\nd\ne\nf\ng\nh\ni\nj\n"
        after = "a\nb\nc\nd\ne\nNEW\nNEW\nf\ng\nh\ni\nj\n"
        self.assertEqual({1, 12}, editcheck.carried({1, 10}, the_patch(before, after)))

    def test_a_context_line_inside_a_hunk_is_followed(self) -> None:
        before = "a\nb\nc\nd\n"
        after = "a\nX\nb\nc\nd\n"
        self.assertEqual({3, 4}, editcheck.carried({2, 3}, the_patch(before, after)))

    def test_a_line_the_later_edit_removed_is_no_longer_its(self) -> None:
        before = "a\nb\nc\n"
        after = "a\nc\n"
        self.assertEqual({2}, editcheck.carried({2, 3}, the_patch(before, after)))

    def test_between_two_hunks_a_line_moves_by_the_first_ones_change(self) -> None:
        before = "".join(f"{n}\n" for n in range(1, 21))
        after = before.replace("2\n", "2\nX\nY\n", 1).replace("18\n", "18\nZ\n", 1)
        self.assertEqual({12, 23}, editcheck.carried({10, 20}, the_patch(before, after)))

    def test_every_line_stays_every_line(self) -> None:
        self.assertIsNone(editcheck.carried(None, the_patch("a\n", "b\n")))

    def test_a_patch_it_cannot_read_keeps_nothing_it_would_misplace(self) -> None:
        self.assertIsNone(editcheck.carried({3}, {"type": "create"}))


class WiringCase(unittest.TestCase):
    HOOKS = json.loads((REPO_ROOT / "plugin" / "hooks" / "hooks.json").read_text())["hooks"]

    def test_the_edit_tools_reach_the_entry_pr_opened_already_has(self) -> None:
        entries = [entry for entry in self.HOOKS["PostToolUse"]
                   if any("pr-opened" in hook["command"] and "if" not in hook
                          for hook in entry["hooks"])]
        self.assertEqual(1, len(entries))
        for tool in editcheck.EDIT_TOOLS:
            self.assertTrue(harness_matches(entries[0]["matcher"], tool), tool)
        self.assertFalse(harness_matches(entries[0]["matcher"], "NotEditing"))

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
