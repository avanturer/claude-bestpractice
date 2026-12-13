"""The Codex hook payloads under `tests/fixtures/codex` are recaptured by `tools/capture_codex_payloads.py`.

After a Codex upgrade the founder's capture (one JSON per hook call, the probe's records or bare
payloads) is turned into one fixture per event and tool. The fixtures are committed, so what a
caller relies on is that no Windows user name and no account id reaches them, and that a fixture
the capture lacks is not lost.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import REPO_ROOT

from claude_bestpractice import hostos

TOOL = REPO_ROOT / "tools" / "capture_codex_payloads.py"
_SPEC = importlib.util.spec_from_file_location("capture_codex_payloads", TOOL)
capture = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(capture)

THREAD = "01a26fae-6ac3-78d0-9064-302daf0351cc"
HOME = "C:\\Users\\Rodriguez\\"


def a_payload(event: str, **fields) -> dict:
    return {"session_id": THREAD, "transcript_path": HOME + ".codex\\sessions\\rollout.jsonl",
            "cwd": HOME + "AppData\\Local\\Temp\\spike", "hook_event_name": event,
            "model": "gpt-6.3-astra", "permission_mode": "default", **fields}


def a_record(payload: dict, stamp: float) -> dict:
    """What the spike's probe writes for one hook call: the payload and much about the machine."""
    return {"event": payload["hook_event_name"], "ts": stamp,
            "env_selected": {"PSMODULEPATH": HOME + "OneDrive\\Modules"}, "stdin_json": payload}


class TestARecapture(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(hostos.remove_tree, self.tmp)
        self.captured = self.tmp / "captured"
        self.captured.mkdir()
        self.out = self.tmp / "fixtures"

    def capture(self, name: str, record: dict) -> None:
        (self.captured / name).write_text(json.dumps(record), encoding="utf-8")

    def recapture(self) -> subprocess.CompletedProcess:
        proc = subprocess.run([sys.executable, str(TOOL), str(self.captured), "--out", str(self.out)],
                              capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        return proc

    def fixtures(self) -> dict[str, str]:
        return {p.name: p.read_text(encoding="utf-8") for p in self.out.glob("*.json")}

    def test_one_fixture_per_event_and_tool_the_earliest_captured(self):
        shell = {"tool_name": "Bash", "tool_use_id": "exec-1"}
        self.capture("PreToolUse-2.json", a_record(a_payload(
            "PreToolUse", tool_input={"command": "echo later"}, **shell), 20.0))
        self.capture("PreToolUse-1.json", a_record(a_payload(
            "PreToolUse", tool_input={"command": "echo first"}, **shell), 10.0))
        self.capture("PreToolUse-3.json", a_record(a_payload(
            "PreToolUse", tool_input={"command": "x"}, agent_id="a1", agent_type="tester", **shell), 30.0))
        self.capture("PreToolUse-4.json", a_record(a_payload(
            "PreToolUse", tool_name="apply_patch", tool_input={"command": "*** Begin Patch"}), 40.0))
        self.capture("PermissionRequest-1.json", a_record(a_payload(
            "PermissionRequest", tool_name="Bash", tool_input={"command": "git push"}), 50.0))
        self.capture("SessionStart-1.json", a_payload("SessionStart", source="startup"))
        self.capture("notes.json", {"not": "a hook call"})

        self.recapture()

        fixtures = self.fixtures()
        self.assertEqual(["PermissionRequest.json", "PreToolUse.Bash.json", "PreToolUse.apply_patch.json",
                          "PreToolUse.subagent.Bash.json", "SessionStart.json"], sorted(fixtures))
        shell_call = json.loads(fixtures["PreToolUse.Bash.json"])
        self.assertEqual("echo first", shell_call["tool_input"]["command"])
        self.assertEqual(THREAD, shell_call["session_id"])
        self.assertNotIn("env_selected", shell_call, "the probe's record, not the payload, was kept")

    def test_no_user_name_and_no_account_id_reaches_a_fixture(self):
        said = json.dumps({"creator_account_id": "acct-7731", "creator_user_id": "user-5521",
                           "email": "r.rodriguez@example.org"})
        self.capture("PostToolUse-1.json", a_record(a_payload(
            "PostToolUse", tool_name="Bash", tool_input={"command": "type /home/rodriguez/notes"},
            tool_response=said + "\r\nC:/Users/Rodriguez/x by rodriguez", tool_use_id="exec-2",
            chatgpt_account_id="acct-7731"), 1.0))

        self.recapture()

        text = "\n".join(self.fixtures().values())
        for leaked in ("rodriguez", "acct-7731", "user-5521", "r.rodriguez@"):
            self.assertNotIn(leaked, text.lower())
        payload = json.loads(self.fixtures()["PostToolUse.Bash.json"])
        self.assertTrue(payload["cwd"].startswith("C:\\Users\\founder\\"), payload["cwd"])
        self.assertIn("/home/founder/notes", payload["tool_input"]["command"])

    def test_a_fixture_the_capture_lacks_is_left_as_it_was(self):
        self.out.mkdir()
        (self.out / "SessionEnd.json").write_text('{"kept": true}\n', encoding="utf-8")
        self.capture("Stop-1.json", a_payload("Stop", stop_hook_active=False, last_assistant_message="done"))

        self.recapture()

        self.assertEqual('{"kept": true}\n', self.fixtures()["SessionEnd.json"])
        self.assertIn("Stop.json", self.fixtures())


class TestTheCommittedFixtures(unittest.TestCase):
    def test_they_carry_no_user_name(self):
        fixtures = [json.loads(p.read_text(encoding="utf-8"))
                    for p in (REPO_ROOT / "tests" / "fixtures" / "codex").glob("*.json")]
        self.assertTrue(fixtures)
        self.assertEqual(set(), capture.user_names(fixtures))


if __name__ == "__main__":
    unittest.main()
