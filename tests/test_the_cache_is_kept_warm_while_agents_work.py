"""The main session's prompt cache is kept warm while its agents work (decision 0207).

In the Real City chat the main session waited over an hour on background agents four times, and each wake
re-wrote ~400k tokens of prompt cache, $26 in all; a request read at ~55 minutes refreshes the hour for cents.
So a Stop the gate lets end in silence, with an agent still running over a large context, waits and wakes the
session before the hour is up, with one line to say and no work. It gives up at once and says nothing when the
founder speaks or the session goes on, when the chat's Claude Code is gone, under Codex, in a `claude -p`,
where the plugin stands down, and after four wakes in a row.

Each wait runs under a stand-in for Claude Code that names itself in `CLAUDE_PID`, with the window and the
step shortened to seconds.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from helpers import BIN, gate_module
from test_lite_keeps_the_pipeline_and_drops_the_time_costs import LiteCase

from vibecode_bestway import hostos, keepalive, quick, spend, store, subagents

LIB = BIN.parent / "lib"
AGENT = {"type": "subagent", "status": "running", "description": "implement the login screen"}
SHELL = {"type": "local_bash", "status": "running", "description": "npm run dev"}


def stamped(entry: dict, at: float) -> str:
    stamp = datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="milliseconds")
    return json.dumps({**entry, "timestamp": stamp.replace("+00:00", "Z")}) + "\n"


def request(context: int) -> dict:
    """A main-thread reply whose request read `context` tokens, as the transcript records it."""
    return {"type": "assistant", "isSidechain": False, "message": {
        "id": f"msg_{context}", "model": "claude-opus-5-5", "role": "assistant",
        "content": [{"type": "text", "text": "Waiting on the agents."}],
        "usage": {"input_tokens": 10, "cache_creation_input_tokens": 1_000,
                  "cache_read_input_tokens": context - 1_010, "output_tokens": 20}}}


def said(text: str) -> dict:
    return {"type": "user", "isSidechain": False, "message": {"role": "user", "content": text}}


def woken(text: str) -> dict:
    """How Claude Code files a background hook's wake: a queued task notification carrying its words."""
    return {"type": "queue-operation", "operation": "enqueue",
            "content": f"<task-notification>\n<summary>Stop hook feedback</summary>\n</task-notification>\n"
                       f"<system-reminder>\nvibecode-bestway checked the finished turn. {text}\n</system-reminder>"}


def the_driver(result: Path, window: float, step: float, gate: str = "evidence-gate-after-the-turn",
               args: tuple = ()) -> list[str]:
    """`gate` run as Claude Code runs it, with the keep-alive's window and step set, its exit code kept."""
    code = (f"import runpy, sys\nsys.path.insert(0, {str(LIB)!r})\n"
            f"from vibecode_bestway import keepalive\n"
            f"keepalive.WINDOW, keepalive.STEP = {window}, {step}\n"
            f"sys.argv = [{str(BIN / gate)!r}, *{list(args)!r}]\n"
            f"try:\n    runpy.run_path(sys.argv[0], run_name='__main__')\n"
            f"except SystemExit as done:\n"
            f"    from pathlib import Path\n    from vibecode_bestway import store\n"
            f"    store.atomic_write(Path({str(result)!r}), str(done.code or 0))\n    raise\n")
    return [sys.executable, "-c", code]


class KeepAliveCase(LiteCase):

    def setUp(self) -> None:
        super().setUp()
        self.transcript = self.tmp / "transcript.jsonl"
        self.add(said("Build the login screen."), time.time() - 30)
        self.add(request(200_000), time.time() - 20)
        self.cli_dir = Path(tempfile.mkdtemp(prefix="vibecode-bestway-cli-"))
        self.addCleanup(hostos.remove_tree, self.cli_dir)

    def add(self, entry: dict, at: float | None = None) -> None:
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(stamped(entry, time.time() if at is None else at))

    def stop(self, *tasks: dict) -> dict:
        return {"cwd": str(self.repo), "session_id": "S", "hook_event_name": "Stop", "stop_hook_active": False,
                "last_assistant_message": "Waiting on the agents.", "transcript_path": str(self.transcript),
                "background_tasks": list(tasks or [AGENT])}

    def cli(self, flags: list[str], name: str = "claude") -> Path:
        """A stand-in for Claude Code started with `flags`: it runs the hook it is given with the event on
        stdin, naming itself in `CLAUDE_PID` (decision 0134), and stays its parent until it ends."""
        cli = self.cli_dir / name
        cli.write_text(f'#!/bin/sh\nshift {len(flags)}\nCLAUDE_PID=$$ "$@"\nstatus=$?\nexit $status\n',
                       encoding="utf-8")
        cli.chmod(0o755)
        return cli

    def started_under(self, event: dict, window: float = 30.0, step: float = 0.2, flags: tuple = (),
                      name: str = "claude") -> tuple[subprocess.Popen, Path, float]:
        result = self.cli_dir / f"{name}.exit"
        given = self.cli_dir / f"{name}.json"
        given.write_text(json.dumps(event), encoding="utf-8")
        with given.open(encoding="utf-8") as stdin:
            proc = subprocess.Popen([str(self.cli(list(flags), name)), *flags, *the_driver(result, window, step)],
                                    stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                    cwd=str(self.repo))
        return proc, result, time.monotonic()

    def ended(self, started: tuple[subprocess.Popen, Path, float]) -> tuple[int, str, float]:
        proc, result, began = started
        _, err = proc.communicate(timeout=180)
        return int(result.read_text() if result.exists() else proc.returncode), err, time.monotonic() - began

    def run_under(self, event: dict, **how) -> tuple[int, str, float]:
        return self.ended(self.started_under(event, **how))

    def russian(self) -> None:
        self.write(".claude/settings.local.json", json.dumps({"language": "Russian"}))


class TestTheWait(KeepAliveCase):

    def test_a_silent_finish_with_an_agent_at_work_waits_and_wakes_the_session(self):
        """Under full: the gate's own exit of 0, the agents at work."""
        self.full()
        self.started()
        self.russian()
        code, err, took = self.run_under(self.stop(), window=1.5, step=0.2)
        self.assertEqual(2, code, err[-2000:])
        self.assertGreaterEqual(took, 1.5)
        self.assertIn(keepalive.wake_text(1, "Russian"), err)
        self.assertIn("Do nothing — no tool calls; one short line in Russian, end the turn.", err)

    def test_under_lite_with_no_agent_tree_the_wait_still_starts(self):
        self.lite()
        self.started()
        code, err, took = self.run_under(self.stop(AGENT, AGENT, SHELL), window=1.5, step=0.2)
        self.assertEqual(2, code, err[-2000:])
        self.assertIn(f"{keepalive.MARK} 2 agents still running.", err)

    def test_the_gates_own_exit_of_2_goes_out_at_once_as_it_was(self):
        """A refusal or a question is never held back for the cache: here the reply sent back for its language."""
        self.lite()
        self.started()
        self.russian()
        english = "The agents are still working on the login screen and the tests for it. " * 5
        code, err, took = self.run_under({**self.stop(), "last_assistant_message": english}, window=30, step=0.2)
        self.assertEqual(2, code, err[-2000:])
        self.assertIn("Your reply above is in English", err)
        self.assertNotIn(keepalive.MARK, err)
        self.assertLess(took, 10)

    def test_nothing_to_wait_for_ends_at_once_and_says_nothing(self):
        self.lite()
        self.started()
        small = self.tmp / "small.jsonl"
        small.write_text(stamped(request(100_000), time.time() - 20), encoding="utf-8")
        for why, event in (("a shell is no agent", self.stop(SHELL)),
                           ("a context of 100k", {**self.stop(), "transcript_path": str(small)})):
            with self.subTest(why):
                code, err, took = self.run_under(event)
                self.assertEqual(0, code, err[-2000:])
                self.assertNotIn(keepalive.MARK, err)
                self.assertLess(took, 10)

    def test_a_print_run_never_waits(self):
        """`claude -p` holds its turn for the hook: a wait there is the run's wait."""
        self.lite()
        self.started()
        code, err, took = self.run_under(self.stop(), flags=("-p", "build it"))
        self.assertEqual(0, code, err[-2000:])
        self.assertNotIn(keepalive.MARK, err)
        self.assertLess(took, 10)

    def test_standing_down_it_never_waits(self):
        self.lite()
        self.started()
        self.configure(enabled=False)
        code, err, took = self.run_under(self.stop())
        self.assertEqual(0, code, err[-2000:])
        self.assertNotIn(keepalive.MARK, err)
        self.assertLess(took, 10)


class TestTheWaitEndsOnActivity(KeepAliveCase):

    def test_the_session_at_work_again_ends_it_within_a_step(self):
        self.lite()
        self.started()
        underway = self.started_under(self.stop(), window=60, step=0.3)
        time.sleep(2)
        self.assertIsNone(underway[0].poll(), "the wait never started")
        self.add(request(201_000))
        moment = time.monotonic()
        code, err, _ = self.ended(underway)
        self.assertEqual(0, code, err[-2000:])
        self.assertNotIn(keepalive.MARK, err)
        self.assertLess(time.monotonic() - moment, 5)

    def test_two_stops_in_a_row_give_one_wake(self):
        """The second turn's reply retires the first Stop's wait; only the second wakes the session."""
        self.lite()
        self.started()
        first = self.started_under(self.stop(), window=4, step=0.2, name="first")
        time.sleep(1.5)
        self.add(request(201_000))
        second = self.started_under(self.stop(), window=4, step=0.2, name="second")
        codes = [self.ended(first)[0], self.ended(second)[0]]
        self.assertEqual([0, 2], codes)

    def test_the_chats_claude_code_gone_ends_it(self):
        self.lite()
        self.started()
        event = self.tmp / "stop.json"
        event.write_text(json.dumps(self.stop()), encoding="utf-8")
        result = self.cli_dir / "gone.exit"
        # A Claude Code that starts the hook and quits under it.
        cli = self.cli_dir / "quits"
        cli.write_text(f'#!/bin/sh\nCLAUDE_PID=$$ "$@" <{event} &\nsleep 1.5\nexit 0\n', encoding="utf-8")
        cli.chmod(0o755)
        began = time.monotonic()
        subprocess.run([str(cli), *the_driver(result, 60, 0.3)], cwd=str(self.repo), timeout=120,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while not result.exists() and time.monotonic() - began < 30:
            time.sleep(0.1)
        self.assertEqual("0", result.read_text() if result.exists() else "still waiting")
        self.assertLess(time.monotonic() - began, 15)


class TestWakesInARow(KeepAliveCase):

    def mark(self, wakes: int) -> Path:
        path = store.tier_b(self.ctx(), keepalive.DIRNAME) / "S"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"wakes": wakes}), encoding="utf-8")
        return path

    def test_after_four_wakes_in_a_row_a_fifth_is_not_waited_for(self):
        self.lite()
        self.started()
        self.mark(keepalive.MOST_IN_A_ROW)
        self.add(woken(keepalive.wake_text(1, "")))
        self.add(request(200_500))
        code, err, took = self.run_under(self.stop())
        self.assertEqual(0, code, err[-2000:])
        self.assertNotIn(keepalive.MARK, err)
        self.assertLess(took, 10)

    def test_anything_else_between_starts_the_count_again(self):
        self.lite()
        self.started()
        mark = self.mark(keepalive.MOST_IN_A_ROW)
        self.add(woken(keepalive.wake_text(1, "")))
        self.add(request(200_500))
        self.add(woken("<task-agent-done>implement the login screen</task-agent-done>"))
        self.add(request(201_000))
        code, err, _ = self.run_under(self.stop(), window=1.0, step=0.2)
        self.assertEqual(2, code, err[-2000:])
        self.assertEqual(1, json.loads(mark.read_text(encoding="utf-8"))["wakes"])


class TestUnderCodex(KeepAliveCase):

    def test_the_stop_codex_runs_never_waits(self):
        manifest = json.loads((BIN.parent / "hooks" / "codex.json").read_text(encoding="utf-8"))
        command = manifest["hooks"]["Stop"][0]["hooks"][0]["command"]
        gate, flag = command.replace('"${CLAUDE_PLUGIN_ROOT}/bin/', "").replace('"', "").split()
        fixture = json.loads((Path(__file__).parent / "fixtures" / "codex" / "Stop.json").read_text(encoding="utf-8"))
        event = {**fixture, "cwd": str(self.repo), "transcript_path": str(self.transcript),
                 "background_tasks": [AGENT]}
        result = self.cli_dir / "codex.exit"
        began = time.monotonic()
        proc = subprocess.run(the_driver(result, 3, 0.2, gate=gate, args=(flag,)), input=json.dumps(event),
                              capture_output=True, text=True, cwd=str(self.repo), timeout=120)
        self.assertLess(time.monotonic() - began, 5)
        self.assertNotIn(keepalive.MARK, proc.stdout + proc.stderr)


class TestWhatItReads(unittest.TestCase):

    def test_the_agents_are_the_ones_the_gate_waits_on(self):
        self.assertEqual(gate_module("evidence-gate")._REPORTS_BACK, quick.AGENT_KINDS)
        self.assertEqual(subagents.UNDER_WAY, quick.UNDER_WAY)

    def test_the_context_is_the_last_main_request_as_spend_reads_it(self):
        with tempfile.TemporaryDirectory() as where:
            path = Path(where) / "t.jsonl"
            side = {**request(900_000), "isSidechain": True}
            path.write_text("".join(stamped(entry, time.time()) for entry in (request(300_000), request(180_000),
                                                                               side)), encoding="utf-8")
            self.assertEqual(spend.turns(path)[1].context, quick.context_of(str(path)))
            self.assertEqual(180_000, quick.context_of(str(path)))


if __name__ == "__main__":
    unittest.main()
