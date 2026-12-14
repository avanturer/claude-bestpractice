"""Card 0156: the push's check, run before the push where this plugin watches it, spares the
push its run.

Live in fuddy on 05.12 (мск): the session committed, ran `make ci` by hand in its Bash tool
(00:25:42-00:30:09, green), then `git push` ran `make check` (which is `ci`) again in the
pre-push hook for nine minutes (00:30:11-00:39:01). The hook skips only when
`vbw-ci green-covers-tree` finds a green on record for the tree, and the only green that
branch ever had is the one the hook itself wrote at 00:38:59. Nothing in this plugin reads a Bash
call's outcome (the one PostToolUse Bash hook is `gh pr *`), a session's own run is no evidence
(decision 0063), `record-green` is the hook's alone (`ci.HOOK_ONLY`), `vbw verify` runs
nothing with nothing red, and no Stop came between the commit and the push.

`vbw-ci run` is a run this plugin makes and watches, as the hook does: its pass is on record
for the tree it ran on, and the push of that tree skips its run.
"""

from __future__ import annotations

import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

from helpers import BIN, REPO_ROOT, RepoCase, git

CLI = BIN / "vbw-ci"


class PushCheckCase(RepoCase):
    """A repository with a bare remote and the pre-push hook installed, whose check counts its
    runs in a file outside the tree, so a run leaves the tree as clean as it found it."""

    def setUp(self) -> None:
        super().setUp()
        self.count = self.tmp / "runs.txt"
        bare = self.tmp / "bare.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True, timeout=60)
        git(["remote", "add", "origin", str(bare)], self.repo)

    def cli(self, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180, env=env)

    def counts(self, word: str) -> str:
        """A recipe line that records one run of `word`."""
        return f"\t@echo {word} >> {shlex.quote(str(self.count))}\n"

    def makefile(self, body: str) -> None:
        self.write("Makefile", body)
        self.commit("makefile")
        installed = self.cli("local")
        self.assertEqual(0, installed.returncode, installed.stdout + installed.stderr)

    def counted(self) -> list[str]:
        return self.count.read_text().split() if self.count.exists() else []

    def push(self) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "push", "origin", "main"], capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180)

    def assert_the_run_spares_the_push(self) -> None:
        """`vbw-ci run` passes, its check ran once, and the push of this tree runs it no more."""
        ran = self.cli("run")
        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        self.assertEqual(["check"], self.counted(), "the check did not run")
        pushed = self.push()
        self.assertEqual(0, pushed.returncode, pushed.stdout + pushed.stderr)
        self.assertEqual(["check"], self.counted(),
                         "the push ran the check again over the tree it had just passed on")


class TestARunBeforeThePushSparesIt(PushCheckCase):
    def test_a_pass_before_the_push_spares_the_push_its_run(self):
        """Criterion 1, through the boundary the founder waits at: `git push` and its hook."""
        self.makefile("check:\n" + self.counts("check"))
        self.assert_the_run_spares_the_push()

    def test_a_failed_run_spares_nothing_and_is_on_record(self):
        """Criterion 2: its output is shown, it exits non-zero, the failure is on record as a
        failed push run is, and the push still runs the check."""
        from vibecode_bestway import evidence

        self.makefile("check:\n" + self.counts("check") + "\t@echo red-check; exit 1\n")
        ran = self.cli("run")
        self.assertIn("red-check", ran.stdout + ran.stderr, "the check's own output was not shown")
        self.assertNotEqual(0, ran.returncode, "a failed check was reported as a pass")
        self.assertIsNotNone(evidence.failed_run(self.ctx()),
                             "the failed run is not on record as the hook records one")
        pushed = self.push()
        self.assertNotEqual(0, pushed.returncode, "a red check let the push through")
        self.assertEqual(["check", "check"], self.counted())


class TestCheckSummary(PushCheckCase):
    def summary(self, script: str):
        self.write("suite.py", script)
        self.configure(test_command=[sys.executable, "suite.py"])
        self.commit("configured check")
        return self.cli("run", "--summary", env=dict(os.environ, XDG_CACHE_HOME=str(self.tmp),
                                                     PYTHONUTF8="1"))

    def log(self, output: str) -> bytes:
        path, = self.tmp.glob("vibecode-bestway/**/*.log")
        self.assertIn(str(path), output)
        if os.name != "nt":
            self.assertEqual(0, path.stat().st_mode & 0o077)
        return path.read_bytes()

    def test_summary_keeps_the_output_locally_and_the_exact_green_on_record(self):
        from vibecode_bestway import evidence

        result = self.summary("print('detail-' * 100000)\nprint('\\x1b[32m42 passed\\x1b[0m')\n")
        output = result.stdout + result.stderr
        self.assertEqual(0, result.returncode, output[:500])
        self.assertIn("suite.py", output)
        self.assertIn("42 passed", output)
        self.assertNotIn("\x1b", output)
        self.assertIn(evidence.tree_hash(self.ctx())[:12], output)
        self.assertLess(len(output), 2000)
        self.assertEqual(100000, self.log(output).count(b"detail-"))
        self.assertTrue(evidence.green_covers_tree(self.ctx(), command=[sys.executable, "suite.py"]))

    def test_failure_retains_the_reason_before_the_noise_and_the_exit_status(self):
        from vibecode_bestway import evidence

        result = self.summary("import sys\nprint('ERROR: ошибка датчика', file=sys.stderr)\n"
                              "print('trace' * 100000)\nprint('finished cleanup')\nsys.exit(17)\n")
        output = result.stdout + result.stderr
        self.assertEqual(17, result.returncode, output[:500])
        self.assertIn("ошибка датчика", output)
        self.assertLess(len(output), 4000)
        self.assertEqual(100000, self.log(output).count(b"trace"))
        self.assertIsNotNone(evidence.failed_run(self.ctx()))

    def test_passing_counts_and_cleanup_cannot_hide_reported_failures(self):
        lines = (["1 passed, 0 failed"] * 3 + ["ERROR: migration validation", "1 failed",
                 "5 passed", "6 passed", "7 passed"] + ["cleanup"] * 8 + ["build finished"])
        for code in (0, 17):
            with self.subTest(exit=code):
                result = self.summary(f"print(*{lines!r}, sep='\\n')\nraise SystemExit({code})\n")
                output = result.stdout + result.stderr
                self.assertEqual(code, result.returncode, output)
                self.assertIn("ERROR: migration validation", output)
                self.assertIn("1 failed", output)

    def test_empty_test_runs_and_unittest_failures_survive_the_cleanup(self):
        issues = ["collected 0 items", "no tests ran in 0.03s", "FAIL: test_login", "0 passing (1ms)"]
        result = self.summary(f"print(*{issues!r}, sep='\\n')\nprint('cleanup\\n' * 40)\n")
        self.assertEqual(0, result.returncode, result.stderr)
        for line in issues:
            with self.subTest(line=line):
                self.assertIn(line, result.stdout)

    def test_work_changed_by_the_check_is_never_stamped(self):
        from vibecode_bestway import evidence

        result = self.summary("open('suite.py', 'a').write('# changed')\n")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertFalse(evidence.green_covers_tree(self.ctx()))
        self.assertIn(git(["rev-parse", "HEAD^{tree}"], self.repo)[:12], result.stdout)

    def test_log_failure_still_shows_the_command_output_and_returns_its_status(self):
        (self.tmp / "vibecode-bestway").mkdir()
        (self.tmp / "vibecode-bestway" / "checks").touch()
        result = self.summary("print('visible on fallback')\nraise SystemExit(13)\n")
        self.assertEqual(13, result.returncode, result.stderr)
        self.assertIn("visible on fallback", result.stdout)

    def test_a_narrow_console_preserves_the_verdict_and_raw_unicode_log(self):
        self.write("suite.py", "import sys\nsys.stdout.buffer.write('готово'.encode())\n")
        self.configure(test_command=[sys.executable, "-X", "utf8", "suite.py"])
        self.commit("configured check")
        result = self.cli("run", "--summary", env=dict(os.environ, XDG_CACHE_HOME=str(self.tmp),
                                                       PYTHONIOENCODING="ascii"))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("готово", result.stdout)
        self.assertEqual("готово".encode(), self.log(result.stdout))

    def test_rotation_keeps_an_active_log_until_its_runner_exits(self):
        self.write("suite.py", "import os, sys\nif os.getenv('HOLD_CHECK'):\n"
                   f"    open({str(self.count)!r}, 'w').write('ready')\n    sys.stdin.read()\n")
        self.configure(test_command=[sys.executable, "suite.py"])
        self.commit("configured check")
        env = dict(os.environ, XDG_CACHE_HOME=str(self.tmp))
        cmd = [sys.executable, str(CLI), "run", "--summary"]
        logs = self.tmp / "vibecode-bestway" / "checks"
        with ExitStack() as stack:
            held = stack.enter_context(subprocess.Popen(cmd, cwd=self.repo, stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, env=dict(env, HOLD_CHECK="1")))
            try:
                deadline = time.monotonic() + 60
                while not self.counted():
                    self.assertIsNone(held.poll())
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.02)
                active, = logs.glob(f"run-{held.pid}-*.log")
                queued = []
                for _ in range(5):
                    check = stack.enter_context(subprocess.Popen(cmd, cwd=self.repo, env=env,
                                                stdout=subprocess.DEVNULL))
                    queued.append(check)
                    while not list(logs.glob(f"run-{check.pid}-*.log")):
                        self.assertIsNone(check.poll())
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(0.02)
                self.assertTrue(active.exists())
            finally:
                held.communicate(timeout=30)
            for check in queued:
                self.assertEqual(0, check.wait(timeout=60))
        self.assertEqual(0, self.cli("run", "--summary", env=env).returncode)
        self.assertFalse(active.exists())

    def test_repeated_checks_retain_only_five_logs_and_keep_rerunning(self):
        self.write("suite.py", f"open({str(self.count)!r}, 'a').write('check\\n')\n")
        self.configure(test_command=[sys.executable, "suite.py"])
        self.commit("configured check")
        for _ in range(6):
            result = self.cli("run", "--summary", env=dict(os.environ, XDG_CACHE_HOME=str(self.tmp)))
            self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(["check"] * 6, self.counted())
        self.assertEqual(5, len(list(self.tmp.glob("vibecode-bestway/**/*.log"))))


class TestItRunsWhatTheHookRuns(PushCheckCase):
    def test_the_fast_gate_the_makefile_names_is_the_one_it_runs(self):
        """Criterion 3: `check-fast` where the Makefile has it, as the hook picks (#383)."""
        from vibecode_bestway import evidence

        self.makefile("check:\n" + self.counts("check") + "check-fast:\n" + self.counts("fast"))
        ran = self.cli("run")
        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        self.assertEqual(["fast"], self.counted())
        self.assertEqual(["make", "check-fast"],
                         (evidence.last_green(self.ctx()) or {}).get("command"),
                         "the green does not name the command that passed")

    def test_without_a_check_target_it_runs_the_test_command_the_hook_runs(self):
        """Criterion 3: no `check` in a Makefile, the founder's test command, as the hook's
        baked tier runs it."""
        from vibecode_bestway import evidence

        script = f"open({str(self.count)!r}, 'a').write('suite\\n')"
        self.configure(test_command=[sys.executable, "-c", script])
        self.commit("the founder's test command")
        self.assertEqual(0, self.cli("local").returncode)
        ran = self.cli("run")
        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        self.assertEqual(["suite"], self.counted())
        self.assertEqual([sys.executable, "-c", script],
                         (evidence.last_green(self.ctx()) or {}).get("command"),
                         "the green does not name the test command that passed")
        pushed = self.push()
        self.assertEqual(0, pushed.returncode, pushed.stdout + pushed.stderr)
        self.assertEqual(["suite"], self.counted(), "the push ran the suite again")


class TestOnlyTheTreeItRanOnIsSpared(PushCheckCase):
    def test_a_tree_that_moved_during_the_run_spares_nothing(self):
        """Criterion 4: a commit that lands while the check runs was never checked."""
        self.makefile("check:\n" + self.counts("check")
                      + "\t@echo moved >> moved.txt && git add moved.txt && git commit -qm moved\n")
        ran = self.cli("run")
        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        self.assertEqual(["check"], self.counted())
        covered = self.cli("green-covers-tree")
        self.assertNotEqual(0, covered.returncode,
                            "a green was stamped on a tree that landed while the check ran")

    def test_uncommitted_work_runs_nothing_and_says_why(self):
        """Criterion 5: a run over work no commit holds could spare no push."""
        self.makefile("check:\n" + self.counts("check"))
        self.write("README.md", "changed, not committed\n")
        ran = self.cli("run")
        self.assertIn("uncommitted", ran.stdout + ran.stderr)
        self.assertNotEqual(0, ran.returncode)
        self.assertEqual([], self.counted(), "the check ran over a tree no push can carry")

    def test_the_plugins_own_state_in_the_tree_is_no_uncommitted_work(self):
        """Criterion 5: uncommitted work is what the push's skip reads as work
        (`evidence.tree_hash`), not whatever `git status` prints. The gates keep their own state
        untracked under `.claude/` in every live tree: read as work, it refuses every call there."""
        self.makefile("check:\n" + self.counts("check"))
        self.write(".claude/notes.md", "the plugin's own state, untracked\n")
        self.assert_the_run_spares_the_push()


class TestOneHeavyCommandAtATime(unittest.TestCase):
    def test_a_second_directory_waits_and_gets_its_own_exit_code(self):
        self.assert_commands_run_in_order(kill_wrapper=False)

    @unittest.skipUnless(os.name == "nt", "Windows can stop the wrapper alone")
    def test_a_check_still_running_after_its_wrapper_dies_keeps_its_turn(self):
        self.assert_commands_run_in_order(kill_wrapper=True)

    def assert_commands_run_in_order(self, *, kill_wrapper: bool):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            other = root / "other"
            other.mkdir()
            env = dict(os.environ, XDG_CACHE_HOME=tmp)
            run = [sys.executable, str(CLI), "one-at-a-time", "--", sys.executable, "-c"]
            hold = "import sys; print('ready', flush=True); sys.stdin.read()"
            check = "from pathlib import Path; Path('ran').touch(); raise SystemExit(23)"
            with subprocess.Popen([*run, hold], cwd=root, env=env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE) as first:
                self.assertTrue(first.stdout.readline())
                if kill_wrapper:
                    # The child still waits for EOF on our pipe.
                    first.kill()
                    first.wait(timeout=30)
                with (root / "log").open("wb") as log, subprocess.Popen(
                    [*run, check], cwd=other, env=env, stderr=log
                ) as second:
                    try:
                        # Wait for the second runner to report contention or finish.
                        deadline = time.monotonic() + 30
                        while second.poll() is None and not log.tell():
                            self.assertLess(time.monotonic(), deadline)
                            time.sleep(0.02)
                        self.assertFalse((other / "ran").exists())
                    finally:
                        first.communicate(timeout=30)
                    if not kill_wrapper:
                        self.assertEqual(0, first.returncode)
                    self.assertEqual(23, second.wait(timeout=30))
                    self.assertTrue((other / "ran").exists())


class TestItIsTheMachinesOneHeavyRun(PushCheckCase):
    @unittest.skipIf(os.name == "nt", "this test takes the POSIX lock directly")
    def test_it_waits_for_the_heavy_run_before_it(self):
        """Criterion 6, decision 0120: the push's check runs one per machine, under the lock
        `vbw-ci one-at-a-time` takes."""
        import fcntl

        from vibecode_bestway import ci

        self.makefile("check:\n" + self.counts("check"))
        cache = self.tmp / "cache"
        env = dict(os.environ, XDG_CACHE_HOME=str(cache))
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(cache)}):
            lock = ci.heavy_lock()
        lock.parent.mkdir(parents=True, exist_ok=True)
        with open(lock, "a+b") as held:
            fcntl.flock(held.fileno(), fcntl.LOCK_EX)
            started = subprocess.Popen([sys.executable, str(CLI), "run"], cwd=str(self.repo),
                                       env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       text=True)
            time.sleep(2)
            self.assertEqual([], self.counted(), "the check ran beside the machine's heavy run")
        out, err = started.communicate(timeout=120)
        self.assertEqual(0, started.returncode, out + err)
        self.assertEqual(["check"], self.counted())
        self.assertIn("waiting", out + err, "the wait was not said")


@unittest.skipIf(os.name == "nt", "no process groups there to stop")
class TestAStoppedRunLeavesNothingRunning(PushCheckCase):
    """Criterion 8, as the hook does (#198): a session's call that times out or is interrupted
    takes the check with it, and a run with no verdict is no green and no failed run. Each
    signal the hook forwards, one test each."""

    def test_stopped_by_sigterm_it_stops_the_check_and_records_nothing(self):
        self.stopped_by(signal.SIGTERM)

    def test_stopped_by_sighup_it_stops_the_check_and_records_nothing(self):
        self.stopped_by(signal.SIGHUP)

    def test_stopped_by_sigint_it_stops_the_check_and_records_nothing(self):
        self.stopped_by(signal.SIGINT)

    def test_a_stopped_summary_also_stops_its_check_and_records_nothing(self):
        self.stopped_by(signal.SIGTERM, "--summary")

    def stopped_by(self, sig: int, *options: str) -> None:
        from vibecode_bestway import evidence

        self.makefile("check:\n" + self.counts("started") + "\t@sleep 3\n" + self.counts("finished"))
        started = subprocess.Popen([sys.executable, str(CLI), "run", *options], cwd=str(self.repo),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        deadline = time.monotonic() + 30
        while not self.counted() and started.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual(["started"], self.counted(), "the check never started")
        started.send_signal(sig)
        started.communicate(timeout=30)
        time.sleep(4.5)
        self.assertEqual(["started"], self.counted(), "the check ran on after its run was stopped")
        self.assertIsNone(evidence.last_run(self.ctx()), "a run with no verdict was recorded")
        self.assertIsNone(evidence.last_green(self.ctx()), "a run with no verdict was recorded")


class TestASessionIsToldWhichRunCounts(RepoCase):
    def test_the_refusal_of_the_hooks_bookkeeping_names_the_run_that_counts(self):
        """Criterion 7: the sentence a session meets when it reaches for `record-green`."""
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse",
            "tool_name": "Bash", "tool_input": {"command": f"{CLI} record-green 'make check'"},
        })
        self.assertEqual("deny", self.hook_decision(proc))
        said = self.hook_reason(proc)
        self.assertIn("vbw-ci run", said)
        self.assertIn("by hand", said, "it does not say a run by hand is no such run")
        self.assertIn("not on record", said, "it does not say a run by hand is not on record")

    def test_the_founder_defaults_name_it_where_the_full_check_is_the_sessions(self):
        """Criterion 7: in the sentences that hand the session the full check, once, when it
        integrates; not in what the implementer does."""
        skill = (REPO_ROOT / "plugin" / "skills" / "founder-defaults" / "SKILL.md").read_text(
            encoding="utf-8")
        opening = "the full check is yours, once, when you integrate"
        self.assertIn(opening, skill)
        rest = skill[skill.index(opening):]
        bullet = " ".join(re.split(r"\n\s*- ", rest, maxsplit=1)[0].split())
        integrating = bullet.split("On a card with no planner", 1)[0]
        self.assertIn("vbw-ci run", integrating)
        self.assertIn("by hand", integrating, "it does not say a run by hand is no such run")
        self.assertIn("not on record", integrating,
                      "it does not say a run by hand is not on record")


if __name__ == "__main__":
    unittest.main()
