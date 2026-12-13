"""Card 0280: what `pr-opened` learns after a call, under Codex's PostToolUse.

Codex has no PostToolBatch and no `if` on a hook: every shell line, every `apply_patch` and every agent
call of Code Mode reaches `pr-opened` at PostToolUse, its response one string (Codex 0.177.4, the
fixtures in tests/fixtures/codex/). From it the gate learns the number `gh pr create` printed, lints the
files a patch wrote once per patch, and hears a reviewer's verdict where a wait hands back the agent's
reply. Codex refuses a PostToolUse answer saying `suppressOutput` and counts the hook failed
(`codex-rs/hooks/src/engine/output_parser.rs`, `parse_post_tool_use`, rust-v0.177.4).
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import unittest

from helpers import BIN, git
from test_a_review_counts_by_the_diff_it_names import ReviewCase
from test_an_edit_is_linted import READS_THE_FILE
from test_codex_gates_answer_as_codex_reads import FIXTURES, UNIVERSAL, CodexCase

from claude_bestpractice import mergecheck, pullrequest

POST_TOOL_SPECIFIC = {"hookEventName", "additionalContext", "updatedMCPToolOutput"}


def post_tool_refusal(proc: subprocess.CompletedProcess) -> str:
    """Why Codex 0.177.4 would count this PostToolUse answer as a failed hook, or "" when it takes it:
    `PostToolUseCommandOutputWire` denies unknown fields, `suppressOutput` and `updatedMCPToolOutput`
    are refused, a `reason` needs `decision: block`, and a block needs a reason."""
    if proc.returncode != 0:
        return f"exit {proc.returncode}: {proc.stderr}"
    if not proc.stdout.strip():
        return ""
    try:
        said = json.loads(proc.stdout)
    except ValueError:
        return "stdout is not JSON"
    if not isinstance(said, dict):
        return "stdout is not a JSON object"
    return _top_level_refusal(said) or _specific_refusal(said.get("hookSpecificOutput") or {})


def _top_level_refusal(said: dict) -> str:
    unknown = set(said) - UNIVERSAL - {"decision", "reason", "hookSpecificOutput"}
    if unknown:
        return f"keys Codex does not parse for PostToolUse: {sorted(unknown)}"
    if said.get("suppressOutput"):
        return "suppressOutput, which PostToolUse refuses"
    blocks = said.get("decision") == "block"
    if blocks and not str(said.get("reason") or "").strip():
        return "a block without a reason"
    if "reason" in said and not blocks and said.get("continue", True):
        return "a reason without a decision"
    return ""


def _specific_refusal(specific: dict) -> str:
    if set(specific) - POST_TOOL_SPECIFIC or "updatedMCPToolOutput" in specific:
        return f"hookSpecificOutput keys Codex refuses: {sorted(specific)}"
    if specific and specific.get("hookEventName") != "PostToolUse":
        return "hookSpecificOutput for another event"
    return ""


def context(proc: subprocess.CompletedProcess) -> str:
    return json.loads(proc.stdout or "{}").get("hookSpecificOutput", {}).get("additionalContext", "")


class AfterACallCase(CodexCase):
    def after(self, fixture: str, **changed) -> subprocess.CompletedProcess:
        """`pr-opened` as Codex runs it at PostToolUse, its answer one Codex takes."""
        proc = self.codex("pr-opened", fixture, **changed)
        self.assertEqual("", post_tool_refusal(proc), proc.stdout + proc.stderr)
        return proc


class TestAPullRequestOpenedFromTheShell(AfterACallCase):
    def setUp(self) -> None:
        super().setUp()
        git(["checkout", "-q", "-b", "feat/x"], self.repo)

    def test_the_number_gh_printed_is_learned(self):
        self.codex("session-start", "SessionStart.json")
        command = {"command": "gh pr create --fill"}
        self.codex("pre-tool", "PreToolUse.Bash.json", tool_input=command)
        self.after("PostToolUse.Bash.json", tool_input=command,
                   tool_response="https://github.com/o/r/pull/48\r\n")
        self.assertEqual(48, pullrequest._records(self.ctx())["feat/x"]["number"])

    def test_an_ordinary_shell_line_says_nothing(self):
        proc = self.after("PostToolUse.Bash.json")
        self.assertEqual("", proc.stdout)

    def test_a_spawn_codex_answered_says_nothing(self):
        proc = self.after("PostToolUse.collaborationspawn_agent.json")
        self.assertEqual("", proc.stdout)


@unittest.skipIf(os.name == "nt", "the stand-in linter is a POSIX script")
class TestAPatchIsLintedOnce(AfterACallCase):
    def setUp(self) -> None:
        super().setUp()
        self.runs = self.tmp / "runs.jsonl"
        self.write("ruff.toml", "")
        script = self.write(".venv/bin/ruff", (
            f"#!{sys.executable}\nimport json, sys\n"
            f"open({str(self.runs)!r}, 'a').write(json.dumps(sys.argv[-1]) + '\\n')\n"
            f"{READS_THE_FILE}sys.exit(1)\n"))
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        self.write("app.py", "x = 1\n")
        self.write("old.py", "w = 1\n")
        self.commit("before the patch")

    def patched(self, response: str) -> subprocess.CompletedProcess:
        """The patch Codex applied: app.py updated, new.py and notes.md added, old.py deleted."""
        self.write("app.py", "x = 1\ny = FLAGGED\n")
        self.write("new.py", "z = FLAGGED\n")
        self.write("notes.md", "FLAGGED\n")
        (self.repo / "old.py").unlink()
        text = "\n".join(("*** Begin Patch", "*** Update File: app.py", "@@", " x = 1", "+y = FLAGGED",
                          "*** Add File: new.py", "+z = FLAGGED", "*** Add File: notes.md", "+FLAGGED",
                          "*** Delete File: old.py", "*** End Patch"))
        return self.after("PostToolUse.apply_patch.json", tool_input={"command": text},
                          tool_response=response)

    def linted(self) -> list[str]:
        if not self.runs.exists():
            return []
        return sorted(os.path.basename(json.loads(line)) for line in self.runs.read_text().splitlines())

    def test_each_file_the_patch_wrote_is_linted_once_and_said_at_post_tool_use(self):
        proc = self.patched("Exit code: 0\nWall time: 0.4 seconds\nOutput:\n"
                            "Success. Updated the following files:\nM app.py\nA new.py\nA notes.md\n"
                            "D old.py\n")
        said = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual("PostToolUse", said["hookEventName"])
        self.assertIn("in app.py", said["additionalContext"])
        self.assertIn("2:1  X1", said["additionalContext"])
        self.assertIn("in new.py", said["additionalContext"])
        self.assertEqual(["app.py", "new.py"], self.linted())

    def test_the_files_are_read_off_the_patch_where_the_response_lists_none(self):
        proc = self.patched("")
        self.assertIn("in app.py", context(proc))
        self.assertIn("in new.py", context(proc))
        self.assertEqual(["app.py", "new.py"], self.linted())

    def test_lint_on_edit_off_lints_nothing(self):
        self.configure(lint_on_edit=False)
        proc = self.patched("Success. Updated the following files:\nM app.py\nA new.py\n")
        self.assertEqual("", proc.stdout)
        self.assertEqual([], self.linted())

    def test_the_patch_codex_sent_answers_as_codex_takes(self):
        self.assertEqual("", self.after("PostToolUse.apply_patch.json").stdout)


class TestAReviewerReplyAWaitHandsBack(ReviewCase):
    """Codex's `wait_agent` (multi-agent v1) answers each agent's state, a finished one's last
    message with it: `{"status": {"<agent>": {"completed": "<reply>"}}, "timed_out": false}`."""

    def waited(self, status: dict) -> subprocess.CompletedProcess:
        payload = json.loads((FIXTURES / "PostToolUse.Bash.json").read_text(encoding="utf-8"))
        payload.update(cwd=str(self.repo), transcript_path=str(self.tmp / "rollout.jsonl"),
                       tool_name="collaborationwait_agent", tool_input={"targets": list(status)},
                       tool_response=json.dumps({"status": status, "timed_out": False}),
                       tool_use_id="call_wait")
        proc = subprocess.run([sys.executable, str(BIN / "pr-opened"), "--host=codex"],
                              input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180, check=False)
        self.assertEqual("", post_tool_refusal(proc), proc.stdout + proc.stderr)
        return proc

    def test_a_verdict_in_the_reply_is_recorded_for_the_diff_it_names(self):
        self.ready()
        self.brief("019a-reviewer")
        reply = self.naming("Nothing blocks.\nVERDICT: 0 blocking", self.diff_id())
        self.waited({"019a-reviewer": {"completed": reply}, "019b-other": "running"})
        self.assertEqual([("019a-reviewer", 0)], [(row["agent"], row["blocking"])
                                                  for row in self.verdicts()])

    def test_an_agent_still_at_work_records_nothing(self):
        self.ready()
        self.brief("019a-reviewer")
        self.waited({"019a-reviewer": "running"})
        self.assertEqual([], self.verdicts())

    def test_a_verdict_naming_no_diff_a_brief_handed_out_counts_for_nothing(self):
        self.ready()
        self.waited({"019c-anyone": {"completed": "VERDICT: 0 blocking on deadbeef"}})
        self.assertEqual([], self.verdicts())
        self.assertFalse(mergecheck._reviewers(self.ctx()))
