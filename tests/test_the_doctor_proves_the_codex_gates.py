"""`claude-bp doctor --host=codex` proves the gates of `plugin/hooks/codex.json` as Codex runs them.

What the founder relies on: every handler Codex would run is run, from its own command line, and
reported by its event and gate; a gate that answers in a shape Codex 0.177.4 refuses (a failed
hook, which lets the call by or, under `onFailure: block`, refuses the call it meant to allow) is
reported failed; and the payloads the doctor sends are the shapes Codex sends, which
`tests/fixtures/codex` holds and `tools/capture_codex_payloads.py` recaptures.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import BIN, REPO_ROOT

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "codex"
_LOADER = importlib.machinery.SourceFileLoader("doctor_for_codex", str(BIN / "claude-bp-doctor"))
doctor = importlib.util.module_from_spec(importlib.util.spec_from_loader(_LOADER.name, _LOADER))
sys.modules[_LOADER.name] = doctor
_LOADER.exec_module(doctor)


def answered(code: int, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, stdout, stderr)


def pre_tool(**specific) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **specific}})


class TestTheDoctorRunsEveryCodexGate(unittest.TestCase):
    def test_every_handler_is_run_from_its_command_line_and_reported(self):
        scratch = Path(tempfile.mkdtemp())
        home = scratch / "home"
        home.mkdir()
        made = scratch / "tmp"
        made.mkdir()
        proc = subprocess.run([sys.executable, str(BIN / "claude-bp"), "doctor", "--host=codex"],
                              capture_output=True, text=True, timeout=600, check=False,
                              env={**os.environ, "HOME": str(home), "TMPDIR": str(made)})
        said = proc.stdout
        self.assertRegex(said, r"PASS\s+codex\.json wiring")
        for event, handler in doctor.codex_handlers():
            gate = doctor._codex_gate(handler)
            self.assertRegex(said, rf"(PASS|FAIL)\s+codex {event}: {gate}\b", f"{event} was not run")
            if event != "PreToolUse":
                self.assertRegex(said, rf"PASS\s+codex {event}: {gate}\b", said)
        self.assertRegex(said, r"PASS\s+codex Stop: evidence-gate\s+held the turn over a red suite")
        pre = re.search(r"codex PreToolUse: pre-tool.*", said).group(0)
        self.assertNotIn("ORDINARY CALL IS BLOCKED", pre)
        self.assertNotIn("a credential in a shell line", pre, "a shell line writing a key went by")
        self.assertEqual(1 if re.search(r"^\s*FAIL\b", said, re.M) else 0, proc.returncode, said + proc.stderr)
        self.assertEqual([], sorted(p.name for p in made.iterdir()), "the doctor left its directories")


class TestTheDoctorJudgesAnAnswerAsCodexDoes(unittest.TestCase):
    def test_an_answer_codex_counts_as_a_failed_hook_is_reported(self):
        refused = {
            "allow without updatedInput": ("PreToolUse", answered(0, pre_tool(permissionDecision="allow"))),
            "ask": ("PreToolUse", answered(0, pre_tool(permissionDecision="ask"))),
            "suppressOutput": ("PreToolUse", answered(0, json.dumps({"suppressOutput": True}))),
            "a key Codex does not parse": ("SessionStart", answered(0, json.dumps({"decision": "block"}))),
            "a Stop in plain text": ("Stop", answered(0, "not done yet")),
            "a block without a reason": ("Stop", answered(0, json.dumps({"decision": "block"}))),
            "exit 2 saying nothing": ("PreToolUse", answered(2)),
            "exit 2 where Codex reads none": ("SessionStart", answered(2, stderr="why")),
            "a crash": ("PostToolUse", answered(1, stderr="Traceback")),
        }
        for what, (event, proc) in refused.items():
            with self.subTest(what):
                self.assertNotEqual("", doctor.codex_failure(event, proc))

    def test_an_answer_codex_acts_on_is_not_reported(self):
        taken = {
            "no opinion": ("PreToolUse", answered(0)),
            "a refusal with its reason": ("PreToolUse", answered(0, pre_tool(
                permissionDecision="deny", permissionDecisionReason="a credential"))),
            "allow with the input": ("PreToolUse", answered(0, pre_tool(
                permissionDecision="allow", updatedInput={"command": "ls"}))),
            "context": ("PreToolUse", answered(0, pre_tool(additionalContext="note"))),
            "a refusal on exit 2": ("PreToolUse", answered(2, stderr="a credential")),
            "a Stop block": ("Stop", answered(0, json.dumps({"decision": "block", "reason": "go on"}))),
            "the board as text": ("SessionStart", answered(0, "board")),
        }
        for what, (event, proc) in taken.items():
            with self.subTest(what):
                self.assertEqual("", doctor.codex_failure(event, proc))


class TestTheDoctorSendsWhatCodexSends(unittest.TestCase):
    def test_each_payload_has_the_fields_of_the_captured_one(self):
        repo = Path(tempfile.mkdtemp())
        compared = 0
        for event in doctor.CODEX_EVENTS:
            captured = next((FIXTURES / name for name in (f"{event}.json", f"{event}.Bash.json")
                             if (FIXTURES / name).is_file()), None)
            if captured is None:
                continue
            fixture = json.loads(captured.read_text(encoding="utf-8"))
            sent = doctor.codex_payload(event, repo)
            with self.subTest(event):
                self.assertEqual(sorted(fixture), sorted(sent))
                for part in ("tool_input", "tool_response"):
                    if isinstance(fixture.get(part), dict):
                        self.assertEqual(sorted(fixture[part]), sorted(sent[part]))
                    elif part in fixture:
                        self.assertIsInstance(sent[part], type(fixture[part]))
            compared += 1
        self.assertGreaterEqual(compared, 9)


if __name__ == "__main__":
    unittest.main()
