"""Card 0166's upgrade window: a hook written before the card calls `record-green` after its check,
and that verb records nothing now. Left alone until a session start rewrote it, such a hook pushed
and pushed with no pass going on record, and a merge waiting on one sent the session back to a
`git push` that could never give it. The verb rewrites a stale hook of ours from inside that push,
replacing the file rather than rewriting it, since the shell running it reads it as it goes.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase, git
import test_a_pass_is_written_by_the_run_that_watched_it as card
from test_a_pass_is_written_by_the_run_that_watched_it import GREEN, PushGateCase

CLI = BIN / "claude-bp-ci"


class TestAnOldHookIsRewrittenByItsOwnPush(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        bare = self.tmp / "bare.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True, timeout=60)
        git(["remote", "add", "origin", str(bare)], self.repo)
        self.write("Makefile", "check:\n\t@echo green-check\n")
        self.commit("the push's check")

    def an_old_hook(self):
        """A hook of ours stamped with an older version, reporting its pass as hooks did then."""
        from claude_bestpractice import ci

        path = ci.hook_path(self.ctx())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "#!/bin/sh\n"
            f"{ci.MARKER}\n"
            f"{ci.STAMP} 1.0.0\n"
            "make check || exit $?\n"
            f"{shlex.quote(sys.executable)} {shlex.quote(str(CLI))} record-green 'make check' "
            ">/dev/null 2>&1 || true\n"
            "echo old-hook-finished\n"
            "exit 0\n", encoding="utf-8")
        path.chmod(0o755)
        return path

    def push(self, ref: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "push", "origin", ref], capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180)

    def test_its_push_goes_out_and_leaves_the_current_hook_behind(self):
        from claude_bestpractice import __version__, ci, evidence

        path = self.an_old_hook()
        before = path.stat().st_ino
        first = self.push("main")
        self.assertEqual(0, first.returncode, first.stdout + first.stderr)
        self.assertIn("old-hook-finished", first.stdout + first.stderr,
                      "the old hook did not run to its end over its own rewrite")
        self.assertIsNone(evidence.last_green(self.ctx()), "record-green put a pass on record")
        self.assertEqual(__version__, ci.stamped_version(self.ctx()), "the old hook was left")
        self.assertIn(" run --push", path.read_text(encoding="utf-8"))
        self.assertNotEqual(before, path.stat().st_ino, "the running hook was rewritten in place")
        second = self.push("main:refs/heads/again")
        self.assertEqual(0, second.returncode, second.stdout + second.stderr)
        self.assertIn("recorded green", second.stdout + second.stderr)
        self.assertEqual(["make", "check"], (evidence.last_green(self.ctx()) or {}).get("command"))

    def test_a_current_hook_and_a_strangers_are_left_as_they_are(self):
        from claude_bestpractice import ci

        self.assertEqual(0, subprocess.run([sys.executable, str(CLI), "local"], cwd=str(self.repo),
                                           capture_output=True, timeout=60).returncode)
        path = ci.hook_path(self.ctx())
        current = path.read_text(encoding="utf-8")
        inode = path.stat().st_ino
        subprocess.run([sys.executable, str(CLI), "record-run", "make check"], cwd=str(self.repo),
                       capture_output=True, timeout=60)
        self.assertEqual((current, inode), (path.read_text(encoding="utf-8"), path.stat().st_ino))
        path.write_text("#!/bin/sh\n# husky\nexit 0\n", encoding="utf-8")
        subprocess.run([sys.executable, str(CLI), "record-green", "make check"],
                       cwd=str(self.repo), capture_output=True, timeout=60)
        self.assertIn("husky", path.read_text(encoding="utf-8"))


class TestTheHooksRunTakesNoCommand(RepoCase):
    def test_push_goes_with_run_alone(self):
        said = subprocess.run([sys.executable, str(CLI), "status", "--push"], cwd=str(self.repo),
                              capture_output=True, text=True, timeout=60)
        self.assertNotEqual(0, said.returncode)
        self.assertIn("--push goes with `run`", said.stderr)

    def test_a_command_named_to_it_is_not_what_it_runs(self):
        """A pass of `true` would answer for the merge: the hook's run runs the push's check."""
        from claude_bestpractice import evidence

        self.write("Makefile", "check:\n\t@echo red-check; exit 1\n")
        self.commit("a red check")
        for args in (["run", "--push", "true"], ["run", "--push", "--command", "true"]):
            ran = subprocess.run([sys.executable, str(CLI), *args], cwd=str(self.repo),
                                 capture_output=True, text=True, timeout=120)
            self.assertNotEqual(0, ran.returncode, ran.stdout + ran.stderr)
            self.assertIsNone(evidence.last_green(self.ctx()), f"{args} put a pass on record")


class TestAClaudeCodeAboveTheCommandIsEnough(PushGateCase):
    """Card 0166, criterion 7: a session's line that carries neither `CLAUDECODE` nor `CLAUDE_PID`
    is still under Claude Code when a CLI Claude Code's registry lists is above it. The card's own
    test, run with only that registry entry: this test's process, the parent of every line."""

    the_gate_stands = card.TestASessionCannotSwitchThePushGateOff.the_gate_stands
    test_no_spelling_switches_it_off_with_only_the_cli_above = unittest.skipUnless(
        os.path.isdir("/proc/self"), "the ancestry is read from /proc")(
        card.TestASessionCannotSwitchThePushGateOff.test_no_spelling_switches_it_off_without_the_founders_word)

    def under_claude_code(self) -> dict:
        from claude_bestpractice import claude_process

        env = card.TestASessionCannotSwitchThePushGateOff.under_claude_code(self)
        for name in ("CLAUDECODE", claude_process.PID_ENV):
            self.assertNotIn(name, os.environ, "precondition: the suite runs outside a session")
            env.pop(name)
        return env

@unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                 "a read-only directory refuses no write on Windows or to root")
class TestAPushIsJudgedByItsCheckWhenItsRecordCannotLand(PushGateCase):
    """Card 0166 review: the hook's run writes its record itself, and a Tier B that refuses the
    write (read-only, full, a file held on Windows) turned a passing push into a traceback and a
    refusal. The hook used to run its recorder with `|| true`: a push that passed its checks is
    never refused because the bookkeeping did not land, nor let out because it did not."""

    def records_refused(self) -> None:
        from claude_bestpractice import evidence, store

        for name in (evidence.GREEN_DIR, evidence.RUN_FILE):
            where = store.tier_b(self.ctx(), name)
            where.mkdir(parents=True, exist_ok=True)
            where.chmod(0o555)
            self.addCleanup(where.chmod, 0o755)

    def test_a_passing_push_goes_out_and_says_its_record_did_not_land(self):
        from claude_bestpractice import evidence

        self.the_check(GREEN)
        self.records_refused()
        pushed = self.push("push", "origin", "main")
        out = pushed.stdout + pushed.stderr
        self.assertEqual(0, pushed.returncode, out)
        self.assertNotIn("Traceback", out)
        self.assertIn("did not land", out)
        self.assertIsNone(evidence.last_green(self.ctx()))

    def test_a_failing_push_is_still_refused(self):
        self.the_check(card.RED)
        self.records_refused()
        pushed = self.push("push", "origin", "main")
        out = pushed.stdout + pushed.stderr
        self.assertNotEqual(0, pushed.returncode, "a red check let the push through")
        self.assertIn("red-check", out)
        self.assertNotIn("Traceback", out)
        self.assertIn("did not land", out)

    def test_the_run_a_session_asks_for_fails_when_its_record_cannot_land(self):
        """`claude-bp-ci run` exists for its record: one that did not land is no success."""
        from claude_bestpractice import evidence

        self.the_check(GREEN)
        self.records_refused()
        ran = self.cli("run")
        self.assertIn("green-check", ran.stdout + ran.stderr, "precondition: the check ran")
        self.assertNotEqual(0, ran.returncode, ran.stdout + ran.stderr)
        self.assertIsNone(evidence.last_green(self.ctx()))


if __name__ == "__main__":
    unittest.main()
