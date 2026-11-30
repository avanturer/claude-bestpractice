"""A role can do what its definition tells it to, with what that definition gives it (#446, #447).

Read off the definitions themselves, so a later edit that names a tool the role is not given, a
command that does not exist or a flag it does not take, or a place the spec does not live, goes
red here rather than in forty-five runs of agents guessing. Planners told to write "the card's
spec file" — which nothing defines — wrote docs/specs/*.md, or re-sent a 14k spec as a shell
argument; roles told to "read with LSP" in Code Mode never found the call.
"""

from __future__ import annotations

import re
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase

PLUGIN = BIN.parent
AGENTS = sorted((PLUGIN / "agents").glob("*.md"))
# Where a definition of how to hand work to a role, or to read its card, also stands.
INSTRUCTIONS = AGENTS + sorted((PLUGIN / "commands").glob("*.md"))

# The harness's built-in tools a definition could tell a role to use. Words that are also English
# verbs (Read, Write, Edit) count only in backticks; these never are, so a bare mention counts.
UNAMBIGUOUS = ("LSP", "Bash", "Grep", "Glob", "WebSearch", "WebFetch", "NotebookEdit", "Agent",
               "ToolSearch")
BUILT_IN = UNAMBIGUOUS + ("Read", "Write", "Edit")
COMMAND = re.compile(r"`(claude-bp[\w-]*)([^`]*)`")


def _split(path):
    text = path.read_text(encoding="utf-8")
    _, front, body = text.split("---", 2)
    return front, body


def tools_line(path) -> list[str]:
    """The definition's own tools, read the way Claude Code reads them (`subagents.tools_of`)."""
    from claude_bestpractice import subagents

    match = subagents._TOOLS_LINE.search(_split(path)[0])
    return [name.strip() for name in match["inline"].split(",") if name.strip()] if match else []


def tools_named(body: str) -> set[str]:
    """Built-in tools the body tells its role to use. MCP tools are left out: whether the
    session's servers give them is card 0030's question, not the definition's."""
    named = {name for name in BUILT_IN if re.search(rf"`{name}\b", body)}
    named |= {name for name in UNAMBIGUOUS if re.search(rf"(?<![\w.-]){name}(?![\w-])", body)}
    named |= set(re.findall(r"\btools\.(\w+)\(", body))
    return named


class EveryToolARoleIsToldToUseIsOneItHas(unittest.TestCase):
    def test_each_definition_names_only_its_own_tools(self):
        for path in AGENTS:
            with self.subTest(path.name):
                missing = tools_named(_split(path)[1]) - set(tools_line(path))
                self.assertFalse(missing, f"{path.name} tells its role to use {sorted(missing)}, "
                                          f"which its tools line does not give it")

    def test_a_role_given_lsp_is_shown_the_call(self):
        """In Code Mode a role's tools become REPL and Poll, and LSP is reached only as
        `tools.LSP({...})` (#446): 43 of 45 runs were there and none made the call."""
        for path in AGENTS:
            if "LSP" not in tools_line(path):
                continue
            body = _split(path)[1]
            with self.subTest(path.name):
                for word in ("operation", "filePath", "line", "character", "1-based",
                             "tools.LSP(", "findReferences"):
                    self.assertTrue(word in body, f"the call's {word!r} is not shown")
                output = body.split("## Output", 1)[1]
                self.assertTrue("LSP" in output, "its report does not say which calls it made")


class EveryCommandARoleIsToldToRunExists(RepoCase):
    def help_of(self, words: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / words[0]), *words[1:], "--help"],
                              capture_output=True, text=True, cwd=str(self.repo), timeout=120)

    def test_each_quoted_command_and_its_flags_are_taken(self):
        checked = 0
        for path in INSTRUCTIONS:
            for command, rest in COMMAND.findall(path.read_text(encoding="utf-8")):
                words = rest.split()
                sub = [words[0]] if words and re.fullmatch(r"[a-z][a-z-]*", words[0]) else []
                with self.subTest(path.name, command=" ".join([command, *sub])):
                    self.assertTrue((BIN / command).is_file(), f"{command} is not in plugin/bin")
                    proc = self.help_of([command, *sub])
                    self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
                    for flag in (w for w in words if w.startswith("--")):
                        self.assertIn(flag.split("=")[0], proc.stdout)
                    checked += 1
        self.assertGreater(checked, 3, "the sweep found no commands: the pattern is broken")

    def test_a_role_told_to_run_a_command_has_bash(self):
        for path in AGENTS:
            if re.search(r"\bclaude-bp", _split(path)[1]):
                self.assertIn("Bash", tools_line(path), path.name)


class TheSpecIsTheCard(unittest.TestCase):
    """One place for a spec: the card's body (decision 0119; `plan.MAX_BODY_CHARS`). Nothing
    defined a "spec file", and the ledger is not under a linked worktree (`plan.plan_dir`)."""

    def test_no_definition_names_a_spec_file_or_a_ledger_folder(self):
        for path in INSTRUCTIONS:
            text = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                for wrong in (r"(?i)spec file|specs/", r"claude-bestpractice/plan/|plan/(doing|next)/"):
                    found = re.search(wrong, text)
                    self.assertIsNone(found, found and found.group(0))

    def test_the_planner_writes_the_spec_onto_the_card_through_stdin(self):
        self.assertTrue("claude-bp-plan update <card> --note -"
                        in _split(PLUGIN / "agents" / "planner.md")[1])

    def test_the_roles_that_read_the_spec_read_it_off_the_card(self):
        for name in ("implementer.md", "independent-reviewer.md"):
            with self.subTest(name):
                self.assertTrue("claude-bp-plan show <card>" in _split(PLUGIN / "agents" / name)[1])

    def test_no_role_is_promised_criteria_the_brief_does_not_carry(self):
        for path in AGENTS:
            self.assertFalse("criteria the brief hands" in path.read_text(encoding="utf-8"),
                             path.name)


if __name__ == "__main__":
    unittest.main()
