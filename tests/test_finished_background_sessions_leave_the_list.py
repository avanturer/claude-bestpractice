"""Card 0217 (#532): finished background sessions of this repository leave the list by `claude rm`.

fuddy, 06.12.2026, Claude Code 2.1.337. Background sessions that sessions start for checks
(`claude --bg -n fuddy-bp-2300 ...`) stay in `claude agents` and in the VS Code Sessions pane after
they finish: nine on one repository, six `done` and two that never got a prompt, until `claude rm
<id>` was run by hand for each. Claude Code keeps each one in `<config dir>/jobs/<id>/state.json`.

Every fixture here is synthetic: a temporary config directory named by `CLAUDE_CONFIG_DIR`, jobs
written as 2.1.337 writes them, and a `claude` of the test's own first on PATH that writes down each
call it gets. Nothing reads the real `~/.claude` and no real `claude` runs.
"""

from __future__ import annotations

import importlib
import json
import os
import shlex
import stat
import subprocess
import sys
import time
import unittest
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from helpers import BIN, RepoCase, make_repo, stub_program

from claude_bestpractice import sessions

HOUR = 3600.0
# A field the fixture leaves out of a job's state.
ABSENT = object()

# What 2.1.337 writes for a session nobody has sent a prompt to: `claude agents --json --all`
# reports it "failed", while its own state says it is working and waits for a first prompt.
NEVER_PROMPTED = {"state": "working", "detail": "(idle — send a prompt to start)",
                  "needs": "send a prompt to start", "tempo": ABSENT, "output": None,
                  "firstTerminalAt": None, "tokens": 0}
BLOCKED = {"state": "blocked", "tempo": "blocked", "detail": "PR #12: waiting for a yes",
           "needs": "answer: Merge PR #12? (Yes · No)", "output": None}
WORKING = {"state": "working", "tempo": "working", "detail": "editing src/app.py",
           "output": None, "firstTerminalAt": None}
FAILED = {"state": "failed", "tempo": "failed", "detail": "the run stopped on an error",
          "output": {"result": "error"}}


def stamp(ago: float) -> str:
    """A moment `ago` seconds back, as Claude Code writes one in a job's state."""
    moment = datetime.fromtimestamp(time.time() - ago, timezone.utc)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def a_job(config: Path, short: str, cwd, **fields) -> Path:
    """A background session as 2.1.337 leaves it in `<config>/jobs/<short>/`: its state, its
    timeline and its tmp folder. By default `done` three hours ago, started five hours ago."""
    state = {
        "state": "done", "detail": "checks green", "tempo": "done",
        "inFlight": {"tasks": 0, "queued": 0, "kinds": [], "drainableMonitors": 0},
        "tokens": 1200, "output": {"result": "ok"}, "children": [], "template": "bg",
        "respawnFlags": ["--effort", "high", "-n", f"probe-{short}"],
        "name": f"probe-{short}", "nameSource": "flag",
        "sessionId": str(uuid.uuid4()), "resumeSessionId": str(uuid.uuid4()),
        "daemonShort": short, "cliVersion": "2.1.337", "cwd": str(cwd),
        "createdAt": stamp(5 * HOUR), "updatedAt": stamp(3 * HOUR),
        "firstTerminalAt": stamp(3 * HOUR), "backend": "daemon",
    }
    for key, value in fields.items():
        if value is ABSENT:
            state.pop(key, None)
        else:
            state[key] = value
    where = config / "jobs" / short
    (where / "tmp").mkdir(parents=True, exist_ok=True)
    (where / "state.json").write_text(json.dumps(state), encoding="utf-8")
    (where / "timeline.jsonl").write_text(json.dumps(
        {"at": stamp(5 * HOUR), "state": "working", "detail": "starting", "text": ""}) + "\n",
        encoding="utf-8")
    return where


def background():
    """The module the card adds."""
    return importlib.import_module("claude_bestpractice.background")


class JobsCase(RepoCase):
    """A repository, a Claude config directory of the test's own, and its jobs."""

    def setUp(self) -> None:
        super().setUp()
        self.config = self.tmp / "claude-config"
        self.config.mkdir()
        patched = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config)})
        patched.start()
        self.addCleanup(patched.stop)
        # The suite keeps every gate from asking the Claude Code that runs it (`helpers`); the
        # selection asks no `claude`, and the commands here ask the test's own.
        os.environ.pop(sessions.NO_AGENTS_ENV, None)

    def job(self, short: str, cwd=None, **fields) -> Path:
        return a_job(self.config, short, self.repo if cwd is None else cwd, **fields)

    def found(self) -> set[str]:
        """The ids the card's selection gives for this repository now."""
        return set(background().finished(self.ctx()))


class TestWhichSessionsAreFinished(JobsCase):
    """`background.finished(ctx)`: the ids `claude rm` may take, read from the jobs folder."""

    def test_a_done_session_of_the_main_checkout_over_the_grace_period_is_found(self):
        self.job("main0001")
        self.job("main0002", cwd=self.repo / "src" / "deep")

        self.assertEqual({"main0001", "main0002"}, self.found())

    def test_a_session_in_any_tree_of_this_repository_is_found(self):
        """A tree beside the main checkout, a folder under it, and a tree under the checkout that
        is gone: each is this repository's."""
        beside = self.add_worktree("repo-feature")
        self.job("tree0001", cwd=beside)
        self.job("tree0002", cwd=beside / "src")
        self.job("tree0003", cwd=self.repo / ".claude" / "worktrees" / "bg-gone")

        self.assertEqual({"tree0001", "tree0002", "tree0003"}, self.found())

    def test_a_session_that_never_got_a_prompt_is_found_over_the_grace_period(self):
        self.job("idle0001", createdAt=stamp(3 * HOUR), updatedAt=stamp(3 * HOUR),
                 **NEVER_PROMPTED)

        self.assertEqual({"idle0001"}, self.found())

    def test_with_no_updated_at_the_creation_counts(self):
        self.job("made0001", updatedAt=ABSENT, createdAt=stamp(3 * HOUR))
        self.job("made0002", updatedAt=ABSENT, createdAt=stamp(0.5 * HOUR))

        self.assertEqual({"made0001"}, self.found())

    def test_a_session_finished_within_the_grace_period_stays(self):
        self.job("ctrl0001")
        self.job("late0001", createdAt=stamp(5 * HOUR), updatedAt=stamp(0.5 * HOUR),
                 firstTerminalAt=stamp(0.5 * HOUR))
        self.job("late0002", createdAt=stamp(0.5 * HOUR), updatedAt=stamp(0.5 * HOUR),
                 **NEVER_PROMPTED)

        self.assertEqual({"ctrl0001"}, self.found())

    def test_blocked_working_failed_and_busy_sessions_stay(self):
        """Busy: `done`, with a task of its own still running, a prompt queued or a monitor on."""
        self.job("ctrl0001")
        self.job("blkd0001", **BLOCKED)
        self.job("work0001", **WORKING)
        self.job("work0002", updatedAt=stamp(9 * HOUR), **WORKING)
        self.job("fail0001", **FAILED)
        self.job("busy0001", inFlight={"tasks": 1, "queued": 0, "kinds": ["bash"],
                                       "drainableMonitors": 0})
        self.job("busy0002", inFlight={"tasks": 0, "queued": 1, "kinds": [],
                                       "drainableMonitors": 0})
        self.job("busy0003", inFlight={"tasks": 0, "queued": 0, "kinds": [],
                                       "drainableMonitors": 1})

        self.assertEqual({"ctrl0001"}, self.found())

    def test_sessions_of_another_repository_stay(self):
        """Another repository, a folder whose path only starts like this one's, and the folder
        that holds this repository."""
        self.job("ctrl0001")
        self.job("othr0001", cwd=make_repo(self.tmp, "other"))
        landing = self.tmp / "repo-landing"
        landing.mkdir()
        self.job("othr0002", cwd=landing)
        self.job("othr0003", cwd=self.tmp)

        self.assertEqual({"ctrl0001"}, self.found())

    def test_a_job_of_another_kind_stays_and_one_that_names_no_kind_counts(self):
        self.job("ctrl0001")
        self.job("kind0001", template="schedule")
        self.job("kind0002", template=ABSENT)

        self.assertEqual({"ctrl0001", "kind0002"}, self.found())

    def test_what_cannot_be_read_is_passed_over_and_the_rest_is_found(self):
        self.job("ctrl0001")
        (self.config / "jobs" / "pins.json").write_text("[]", encoding="utf-8")
        broken = self.job("bad00001")
        (broken / "state.json").write_text('{"state": "done", "cwd": ', encoding="utf-8")
        (self.config / "jobs" / "bad00002" / "tmp").mkdir(parents=True)
        listed = self.job("bad00003")
        (listed / "state.json").write_text(json.dumps(["done"]), encoding="utf-8")
        self.job("bad00004", cwd=ABSENT)
        self.job("bad00005", state=ABSENT)
        self.job("bad00006", updatedAt="yesterday", createdAt=ABSENT)
        self.job("bad00007", updatedAt=stamp(-5 * HOUR))
        self.job("bad00008", cwd=["not", "a", "path"])

        self.assertEqual({"ctrl0001"}, self.found())

    def test_no_jobs_folder_finds_nothing(self):
        self.assertEqual([], list(background().finished(self.ctx())))

    def test_a_jobs_path_that_is_no_folder_finds_nothing(self):
        (self.config / "jobs").write_text("not a folder", encoding="utf-8")

        self.assertEqual([], list(background().finished(self.ctx())))

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "needs a folder this user cannot read")
    def test_an_unreadable_jobs_folder_finds_nothing(self):
        self.job("ctrl0001")
        jobs = self.config / "jobs"
        jobs.chmod(0)
        self.addCleanup(jobs.chmod, stat.S_IRWXU)

        self.assertEqual([], list(background().finished(self.ctx())))


# A `claude` of the test's own. It writes each call to argv.log; `agents --json` lists nothing; `rm
# <id>` says "removed <id>", or, where the test left refuse-<id>, says what that file holds and exits
# 1, as 2.1.337 does when it keeps a session. With hold, it waits for release (two minutes at
# most); with pause, it sleeps that many seconds. A second `rm` begun before the first ended is
# written to overlap.log; each `rm` that ended, to ended.log.
STUB = r'''#!/bin/sh
D={here}
printf '%s\n' "$*" >> "$D/argv.log"
case "$1" in
  agents) echo '[]'; exit 0 ;;
  rm) ;;
  *) exit 0 ;;
esac
mkdir "$D/busy" 2>/dev/null || echo "$2" >> "$D/overlap.log"
if [ -f "$D/hold" ]; then
  i=0
  while [ ! -f "$D/release" ] && [ "$i" -lt 1200 ]; do sleep 0.1; i=$((i+1)); done
fi
if [ -f "$D/pause" ]; then sleep "$(cat "$D/pause")"; fi
rmdir "$D/busy" 2>/dev/null
if [ -f "$D/refuse-$2" ]; then
  cat "$D/refuse-$2"
  echo "$2" >> "$D/ended.log"
  exit 1
fi
echo "removed $2"
echo "$2" >> "$D/ended.log"
exit 0
'''

UNPUSHED = ("kept {id} — its worktree /tmp/wt-{id} has 2 unpushed commits; pass "
            "--discard-unpushed 1a2b3c4@wt-{id} to discard them")
LIVE = "couldn't remove {id} — the background service may be restarting"


class ClaudeCase(JobsCase):
    """A `claude` of the test's own first on PATH, and the commands run as a chat runs them."""

    def setUp(self) -> None:
        super().setUp()
        self.calls = self.tmp / "claude-calls"
        self.calls.mkdir()
        stub_program(self.calls, "claude", STUB.format(here=shlex.quote(str(self.calls))))
        # Last out, first run: a held `claude rm` lets go before the folder goes.
        self.addCleanup(self.release)
        self.env = {**os.environ, "PATH": f"{self.calls}{os.pathsep}{os.environ.get('PATH', '')}",
                    "CLAUDE_CONFIG_DIR": str(self.config)}
        # The suite keeps every gate from asking the Claude Code that runs it; these ask this one.
        self.env.pop(sessions.NO_AGENTS_ENV, None)

    def release(self) -> None:
        (self.calls / "release").write_text("", encoding="utf-8")

    def refuse(self, short: str, said: str) -> None:
        (self.calls / f"refuse-{short}").write_text(said.format(id=short) + "\n", encoding="utf-8")

    def logged(self, name: str) -> list[str]:
        path = self.calls / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def asked_to_remove(self) -> list[str]:
        """The ids of every `claude rm` so far, one per call."""
        return [line.split()[1] for line in self.logged("argv.log")
                if line.split()[:1] == ["rm"] and len(line.split()) > 1]

    def until(self, condition, seconds: float = 30.0) -> bool:
        end = time.time() + seconds
        while time.time() < end:
            if condition():
                return True
            time.sleep(0.1)
        return bool(condition())

    def sweep(self, cwd=None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "sweep"],
                              cwd=str(cwd or self.repo), env=self.env, capture_output=True,
                              text=True, timeout=180)

    def start(self, session_id: str) -> subprocess.CompletedProcess:
        """A session start as the harness runs it, its event on stdin. A start that waits for the
        `claude rm` it hands off waits as long as the stub is held, which is past this timeout."""
        event = {"cwd": str(self.repo), "session_id": session_id,
                 "hook_event_name": "SessionStart", "source": "startup"}
        try:
            return subprocess.run([sys.executable, str(BIN / "session-start")],
                                  input=json.dumps(event), cwd=str(self.repo), env=self.env,
                                  capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired:
            self.fail("the session start waited for the claude rm it started")

    def line_naming(self, out: str, short: str) -> str:
        return next((line for line in out.splitlines() if short in line), "")


class TestTheSweepRemovesThemAndSaysSo(ClaudeCase):
    """`claude-bp sweep`: each finished session asked for by `claude rm <id>`, one line each."""

    def setUp(self) -> None:
        super().setUp()
        self.job("done0001")
        self.job("idle0002", createdAt=stamp(3 * HOUR), updatedAt=stamp(3 * HOUR),
                 **NEVER_PROMPTED)
        self.job("kept0003")
        self.refuse("kept0003", UNPUSHED)
        self.job("live0004")
        self.refuse("live0004", LIVE)
        self.job("blkd0005", **BLOCKED)
        self.job("othr0006", cwd=make_repo(self.tmp, "other"))

    def test_each_finished_session_is_asked_for_once_and_nothing_else_is(self):
        out = self.sweep()

        self.assertEqual(0, out.returncode, out.stderr)
        self.assertEqual(Counter(["done0001", "idle0002", "kept0003", "live0004"]),
                         Counter(self.asked_to_remove()), out.stdout)

    def test_claude_is_asked_nothing_but_a_plain_rm(self):
        """Found from the jobs folder, not by asking the CLI; never forced, never told to discard."""
        self.sweep()

        calls = self.logged("argv.log")
        self.assertTrue(calls, "the sweep asked claude nothing")
        for call in calls:
            self.assertEqual(2, len(call.split()), call)
            self.assertEqual("rm", call.split()[0], call)

    def test_what_went_is_said_and_what_claude_kept_is_said_with_its_reason(self):
        out = self.sweep()

        for short in ("done0001", "idle0002"):
            self.assertIn("removed", self.line_naming(out.stdout, short), out.stdout)
        self.assertIn("unpushed commits", self.line_naming(out.stdout, "kept0003"), out.stdout)
        self.assertIn("may be restarting", self.line_naming(out.stdout, "live0004"), out.stdout)
        self.assertEqual(0, out.returncode, out.stderr)

    def test_a_sweep_from_a_tree_takes_the_main_checkouts_sessions(self):
        tree = self.add_worktree("feature")

        out = self.sweep(cwd=tree)

        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn("done0001", self.asked_to_remove(), out.stdout)


class TestASessionStartRemovesThem(ClaudeCase):
    """At a session start the removal is handed to a process nobody waits on."""

    def test_a_start_hands_the_removal_off_and_never_waits_for_it(self):
        self.job("done0001")
        (self.calls / "hold").write_text("", encoding="utf-8")

        out = self.start("s1")

        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn("additionalContext", out.stdout)
        self.assertTrue(self.until(lambda: "done0001" in self.asked_to_remove()),
                        "the start never asked claude rm for the finished session")
        self.assertEqual([], self.logged("ended.log"),
                         "precondition: the claude rm the start began is still held")
        self.release()
        self.assertTrue(self.until(lambda: "done0001" in self.logged("ended.log")))

    def test_a_start_says_nothing_of_them(self):
        self.job("done0001")

        out = self.start("s1")

        self.assertTrue(self.until(lambda: "done0001" in self.logged("ended.log")),
                        "the start never asked claude rm for the finished session")
        self.assertNotIn("done0001", out.stdout)
        self.assertNotIn("probe-done0001", out.stdout)

    def test_many_finished_sessions_go_one_after_another(self):
        for short in ("many0001", "many0002", "many0003"):
            self.job(short)
        (self.calls / "pause").write_text("1", encoding="utf-8")

        self.start("s1")

        self.assertTrue(self.until(lambda: len(self.logged("ended.log")) >= 3),
                        f"asked for: {self.asked_to_remove()}")
        self.assertEqual([], self.logged("overlap.log"), "two claude rm ran at once")
        self.assertEqual(Counter(["many0001", "many0002", "many0003"]),
                         Counter(self.asked_to_remove()))

    def test_a_session_claude_kept_is_not_asked_for_again_at_the_next_start(self):
        self.job("kept0001")
        self.refuse("kept0001", UNPUSHED)

        self.start("s1")
        self.assertTrue(self.until(lambda: "kept0001" in self.logged("ended.log")),
                        "the first start never asked claude rm for the finished session")
        self.job("next0002")
        self.start("s2")
        self.assertTrue(self.until(lambda: "next0002" in self.logged("ended.log")),
                        "the second start never asked for the session finished since")
        time.sleep(2)

        self.assertEqual(1, self.asked_to_remove().count("kept0001"), self.logged("argv.log"))

        out = self.sweep()

        self.assertEqual(2, self.asked_to_remove().count("kept0001"),
                         "the founder's sweep asks again, whenever a start last asked")
        self.assertIn("unpushed commits", self.line_naming(out.stdout, "kept0001"), out.stdout)

    def test_with_the_switch_off_a_start_leaves_them_and_the_sweep_still_removes(self):
        self.configure(remove_finished_background_sessions=False)
        self.job("done0001")

        out = self.start("s1")

        self.assertEqual(0, out.returncode, out.stderr)
        self.assertNotIn("remove_finished_background_sessions", out.stdout,
                         "the switch is a key the config knows")
        self.assertFalse(self.until(lambda: self.asked_to_remove(), seconds=5),
                         f"a start with the switch off asked for {self.asked_to_remove()}")

        self.sweep()

        self.assertEqual(["done0001"], self.asked_to_remove())


if __name__ == "__main__":
    unittest.main()
