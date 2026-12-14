"""Card 0270: one plugin, two hosts. Codex reads a manifest and a hooks file of its own; Claude Code
reads the ones it always read.

Codex 0.177.4 looks for `plugin/.codex-plugin/plugin.json` before `.claude-plugin/plugin.json`, so the
two manifests sit side by side. It parses a hooks file with `deny_unknown_fields`: Claude's
`hooks.json` (top-level `modules`, handler keys `once`, `asyncRewake`, `rewakeMessage`, `if`) is
refused whole, so Codex runs `hooks/codex.json`: the installer writes each of its handlers into
CODEX_HOME/hooks.json as a user hook (the manifest registers none). Every command there passes
`--host=codex`, which is how a gate learns whom it answers. On Windows Codex runs each hook as
`powershell.exe -NoProfile -Command <commandWindows>`, where only `& "<path>.cmd"` starts one
(measured: an extensionless path, or a `.cmd` without `&`, runs nothing and the call goes on).

What Codex accepts is copied here from its source, rust-v0.177.4: `codex-rs/config/src/hook_config.rs`
(HooksFile), `codex-rs/protocol/src/hooks.rs` (events, MatcherGroup, HookHandlerConfig),
`codex-rs/hooks/src/engine/matcher.rs` (matchers). The payloads under `tests/fixtures/codex/` are what
that Codex sent on Windows (user name in paths replaced); recapture them after a Codex upgrade.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from helpers import BIN, REPO_ROOT

PLUGIN = REPO_ROOT / "plugin"
CODEX_MANIFEST = PLUGIN / ".codex-plugin" / "plugin.json"
CLAUDE_MANIFEST = PLUGIN / ".claude-plugin" / "plugin.json"
CLAUDE_HOOKS = PLUGIN / "hooks" / "hooks.json"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "codex"

# Every key Codex 0.177.4 parses in a hooks file; one more and the whole file is refused.
FILE_KEYS = {"description", "hooks"}
EVENTS = {"PreModelRequest", "PostModelRequest", "PreToolUse", "PermissionRequest", "PostToolUse",
          "PreCompact", "PostCompact", "SessionStart", "SessionEnd", "UserPromptSubmit",
          "SubagentStart", "SubagentStop", "Stop", "Interrupt"}
GROUP_KEYS = {"matcher", "hooks"}
HANDLER_KEYS = {"type", "command", "commandWindows", "timeout", "async", "statusMessage",
                "onFailure", "additionalContextLimit"}
# Where Codex refuses `onFailure` (and on any `async` handler).
NO_FAILURE_POLICY = {"SessionEnd", "PreModelRequest", "PostModelRequest"}

POSIX = re.compile(r'^"\$\{CLAUDE_PLUGIN_ROOT\}/bin/(?P<gate>[a-z][a-z-]*)" --host=codex$')
WINDOWS = re.compile(r'^& "\$\{CLAUDE_PLUGIN_ROOT\}/bin/(?P<gate>[a-z][a-z-]*)\.cmd" --host=codex$')

# The names a nested Code Mode call reaches PreToolUse under (separators stripped), the names the
# same tools have outside Code Mode, and a pull request merged through an MCP server.
GATED_BY_PRE_TOOL = ("Bash", "apply_patch", "collaborationspawn_agent", "spawn_agent", "webrun",
                     "web_search", "mcp__github__merge_pull_request")

# What each gate reads off a Codex event, by the event it is registered for.
READS = {
    "SessionStart": {"session_id", "cwd", "source", "transcript_path", "model"},
    "UserPromptSubmit": {"session_id", "cwd", "prompt", "transcript_path", "turn_id"},
    "PreToolUse": {"session_id", "cwd", "tool_name", "tool_input", "tool_use_id", "transcript_path"},
    "PostToolUse": {"session_id", "cwd", "tool_name", "tool_input", "tool_response", "tool_use_id"},
    "PermissionRequest": {"session_id", "cwd", "tool_name", "tool_input"},
    "SubagentStart": {"session_id", "cwd", "agent_id", "agent_type"},
    "SubagentStop": {"session_id", "cwd", "agent_id", "agent_type", "agent_transcript_path"},
    "Stop": {"session_id", "cwd", "transcript_path", "stop_hook_active", "last_assistant_message"},
    "SessionEnd": {"session_id", "cwd", "transcript_path", "reason"},
}
# Registered, and out of the capture runs' reach: each says why.
NOT_CAPTURED = {
    "PreCompact": "no compaction happened in the capture runs; its gate reads session_id, cwd and "
                  "transcript_path, which every captured event carries",
}


def codex_matches(matcher: str | None, name: str) -> bool:
    """Codex's matcher: empty or `*` is every tool, letters, digits, `_` and `|` an exact list,
    anything else a regex searched (not anchored) in the tool's name."""
    if not matcher or matcher == "*":
        return True
    if re.fullmatch(r"[A-Za-z0-9_|]+", matcher):
        return name in matcher.split("|")
    return re.search(matcher, name) is not None


def codex_manifest() -> dict:
    return json.loads(CODEX_MANIFEST.read_text(encoding="utf-8"))


def codex_hooks_path() -> Path:
    """The template of the user hooks the installer writes into CODEX_HOME/hooks.json."""
    return (PLUGIN / "hooks" / "codex.json").resolve()


def codex_hooks() -> dict:
    return json.loads(codex_hooks_path().read_text(encoding="utf-8"))


def handlers(event: str) -> list[tuple[str | None, dict]]:
    """(matcher, handler) for every handler the Codex hooks file registers for `event`."""
    return [(group.get("matcher"), handler) for group in codex_hooks()["hooks"].get(event, [])
            for handler in group.get("hooks", [])]


def gate_of(handler: dict) -> str:
    found = POSIX.match(str(handler.get("command", "")))
    return found["gate"] if found else ""


class TestEachHostReadsItsOwnFiles(unittest.TestCase):
    def test_the_codex_manifest_names_the_plugin_at_claudes_version(self):
        """Codex caches an install by version: one version for both hosts, or an update reaches
        one of them only."""
        manifest = codex_manifest()
        claude = json.loads(CLAUDE_MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual("vibecode-bestway", manifest["name"])
        self.assertEqual(claude["version"], manifest["version"])

    def test_every_path_the_codex_manifest_names_is_inside_the_plugin_and_there(self):
        manifest = codex_manifest()
        for key in ("skills", "mcpServers", "hooks", "apps"):
            named = manifest.get(key)
            for path in ([named] if isinstance(named, str) else named if isinstance(named, list) else []):
                with self.subTest(key=key, path=path):
                    self.assertTrue(path.startswith("./"), "Codex ignores a path not under ./")
                    self.assertTrue((PLUGIN / path).exists())

    def test_codex_reads_its_hooks_file_and_claude_code_reads_its_own(self):
        self.assertTrue(codex_hooks_path().is_file())
        self.assertNotEqual(CLAUDE_HOOKS.resolve(), codex_hooks_path())
        claude = json.loads(CLAUDE_MANIFEST.read_text(encoding="utf-8"))
        self.assertNotIn("hooks", claude, "Claude Code reads hooks/hooks.json by default; "
                                          "a hooks key would add a second file to it")
        self.assertNotIn("--host", CLAUDE_HOOKS.read_text(encoding="utf-8"))
        self.assertNotIn(codex_hooks_path().name, CLAUDE_HOOKS.read_text(encoding="utf-8"))


class TestTheCodexHooksFileIsOneCodexLoads(unittest.TestCase):
    def test_it_holds_only_what_codex_parses(self):
        hooks = codex_hooks()
        self.assertEqual(set(), set(hooks) - FILE_KEYS)
        self.assertEqual(set(), set(hooks["hooks"]) - EVENTS)
        for event, groups in hooks["hooks"].items():
            for group in groups:
                with self.subTest(event=event, matcher=group.get("matcher")):
                    self.assertEqual(set(), set(group) - GROUP_KEYS)
                    for handler in group["hooks"]:
                        self.assertEqual(set(), set(handler) - HANDLER_KEYS)
                        self.assertEqual("command", handler["type"])

    def test_every_handler_starts_a_gate_with_its_host_on_posix_and_on_windows(self):
        for event in codex_hooks()["hooks"]:
            for _matcher, handler in handlers(event):
                with self.subTest(event=event, command=handler.get("command")):
                    gate = gate_of(handler)
                    self.assertTrue(gate, "the POSIX command is not a quoted gate with --host=codex")
                    windows = WINDOWS.match(str(handler.get("commandWindows", "")))
                    self.assertIsNotNone(windows, "the Windows command is not & \"<gate>.cmd\" --host=codex")
                    self.assertEqual(gate, windows["gate"])
                    self.assertTrue((BIN / gate).is_file())
                    self.assertTrue((BIN / f"{gate}.cmd").is_file())

    def test_a_failure_policy_only_where_codex_takes_one(self):
        for event in codex_hooks()["hooks"]:
            for _matcher, handler in handlers(event):
                if "onFailure" in handler:
                    with self.subTest(event=event, gate=gate_of(handler)):
                        self.assertNotIn(event, NO_FAILURE_POLICY)
                        self.assertFalse(handler.get("async"))
                        self.assertIn(handler["onFailure"], ("continue", "block"))

    def test_pre_tool_fails_closed_on_every_tool_that_writes_spawns_searches_or_merges(self):
        """A pre-tool that cannot start must hold the call, as `onFailure` holds it under Claude
        Code; and a Code Mode script's nested calls arrive under names with no separator."""
        gated = [(matcher, handler) for matcher, handler in handlers("PreToolUse")
                 if gate_of(handler) == "pre-tool"]
        self.assertTrue(gated, "no PreToolUse handler runs pre-tool")
        for matcher, handler in gated:
            self.assertEqual("block", handler.get("onFailure"))
            self.assertFalse(handler.get("async"))
        for name in GATED_BY_PRE_TOOL:
            with self.subTest(tool=name):
                self.assertTrue(any(codex_matches(matcher, name) for matcher, _ in gated))

    def test_the_turn_end_gate_holds_the_turn(self):
        """Codex acts on a Stop answer only from a handler it waits for: the gate that judges the
        turn runs in it, not after it."""
        gates = [(gate_of(handler), handler) for _matcher, handler in handlers("Stop")]
        self.assertTrue({"evidence-gate", "evidence-gate-after-the-turn"} & {gate for gate, _ in gates},
                        "no Stop handler runs the evidence gate")
        for gate, handler in gates:
            with self.subTest(gate=gate):
                self.assertFalse(handler.get("async"))


class TestCodexSendsWhatTheGatesRead(unittest.TestCase):
    def captured(self, event: str) -> list[dict]:
        return [json.loads(path.read_text(encoding="utf-8"))
                for path in sorted(FIXTURES.glob(f"{event}*.json"))
                if path.name.split(".")[0] == event]

    def test_every_event_codex_is_asked_for_was_captured_or_says_why_not(self):
        listened = set(codex_hooks()["hooks"])
        for event in listened - set(NOT_CAPTURED):
            with self.subTest(event=event):
                self.assertTrue(self.captured(event), "no payload of this event is pinned")
                self.assertIn(event, READS, "nothing says what the gate reads of this event")

    def test_every_event_codex_is_asked_for_carries_what_its_gate_reads(self):
        for event in set(codex_hooks()["hooks"]) & set(READS):
            for payload in self.captured(event):
                with self.subTest(event=event, tool=payload.get("tool_name")):
                    self.assertEqual(event, payload["hook_event_name"])
                    self.assertEqual(set(), READS[event] - set(payload))

    def test_what_pre_tool_reads_inside_each_call_it_is_asked_about(self):
        calls = {payload["tool_name"]: payload for payload in self.captured("PreToolUse")
                 if "agent_id" not in payload}
        reads = {"Bash": {"command"}, "apply_patch": {"command"},
                 "collaborationspawn_agent": {"agent_type", "task_name"}, "webrun": {"search_query"}}
        for matcher, handler in handlers("PreToolUse"):
            if gate_of(handler) != "pre-tool":
                continue
            for tool, fields in reads.items():
                with self.subTest(tool=tool):
                    self.assertTrue(codex_matches(matcher, tool))
                    self.assertEqual(set(), fields - set(calls[tool]["tool_input"]))


if __name__ == "__main__":
    unittest.main()
