"""A long successful result reaches the model as a digest, and the whole of it stays on disk.

Measured on a real project: a passing `pytest -v` of 10,153 tests printed 2.5 MB, and what a
reader acts on in it is one summary line, ten warnings and where the rest is (decision 0048).
The fixtures here are built in the test, never copied out of somebody's project.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from helpers import BIN, RepoCase, sid

from claude_bestpractice import board, config, digest, outputs, plan, sessions

PASSING = "".join(f"tests/test_mod{n % 40}.py::test_case_{n} PASSED{' ' * 20}[{n % 100:3d}%]\n"
                  for n in range(4_000))
VERBOSE_RUN = ("============================= test session starts ==============================\n"
               "platform linux -- Python 3.13.16, pytest-9.2.0\n" + PASSING
               + "tests/test_mod3.py::test_case_3\n"
                 "  /src/api.py:270: DeprecationWarning: 'HTTP_422' is deprecated.\n"
               + "======= 4000 passed, 2 skipped, 1 warning in 97.88s (0:01:37) =======\n")


class TestWhatIsDigested(RepoCase):
    def test_suites_builds_and_installs_are_told_apart_from_reads(self):
        for line, kind in (("pytest -v", digest.TESTS), ("uv run pytest -q", digest.TESTS),
                           ("python -m pytest tests/", digest.TESTS), ("npx jest --ci", digest.TESTS),
                           ("npm test", digest.TESTS), ("make test", digest.TESTS),
                           ("cd backend && go test ./...", digest.TESTS),
                           ("npm ci", digest.BUILD), ("pip install -r requirements.txt", digest.BUILD),
                           ("npm run build", digest.BUILD), ("make build", digest.BUILD),
                           ("cat log.txt", digest.READ), ("git log -p", digest.READ),
                           ("rg TODO src", digest.READ), ("pytest -q | grep FAILED", digest.READ),
                           ("./scripts/deploy.sh", digest.OTHER)):
            self.assertEqual(kind, digest.classify(line), line)

    def test_a_command_the_founder_declared_is_a_suite_whatever_its_name(self):
        self.assertEqual(digest.TESTS, digest.classify("./ci.sh all", (("./ci.sh", "all"),)))


class TestTheDigest(RepoCase):
    def test_a_passing_verbose_run_keeps_its_verdict_and_its_warning(self):
        body = digest.condense(VERBOSE_RUN, digest.TESTS)
        self.assertIsNotNone(body)
        self.assertLessEqual(len(body), digest.BODY_CHARS)
        self.assertIn("4000 passed, 2 skipped, 1 warning", body)
        self.assertIn("DeprecationWarning", body)
        self.assertIn("of them a test passing", body)

    def test_an_output_it_cannot_shrink_enough_is_left_whole(self):
        """Every line of it an error: a digest keeping most of them saves too little."""
        lines = "".join(f"error[E{n:04d}]: mismatched types in src/lib{n}.rs\n" for n in range(40))
        self.assertIsNone(digest.condense(lines, digest.BUILD))


class TestACompilersOwnSpellingIsRead(RepoCase):
    """What three compilers print, each read as an ordinary line before."""

    def test_an_error_is_an_error_however_the_compiler_spells_it(self):
        for line in ("src/app.ts(3,5): error TS2322: Type 'string' is not assignable.",
                     "src/app.ts:3:5 - error TS2322: Type 'string' is not assignable.",
                     "panic: assignment to entry in nil map",
                     "error[E0308]: mismatched types"):
            with self.subTest(line=line):
                self.assertTrue(digest._flag(line) & digest._ERR)

    def test_a_failed_typescript_build_keeps_its_errors(self):
        """Three errors in the middle of four hundred progress lines: the digest had none."""
        noise = [f"[{n:03d}/400] transforming src/module{n}.ts\n" for n in range(400)]
        errors = [f"src/screens/Screen{n}.tsx({n},5): error TS2322: Type 'string' is not "
                  "assignable to type 'number'.\n" for n in range(3)]
        body = digest.condense("".join(noise[:200] + errors + noise[200:])
                               + "Found 3 errors in 3 files.\n", digest.BUILD)
        self.assertEqual(3, body.count("error TS2322"))

    def test_a_lowercase_warning_is_a_warning(self):
        for line in ("warning: unused variable: `x`", "main.c:4:9: warning: unused variable 'x'",
                     "warning[E0170]: pattern binding is named the same"):
            with self.subTest(line=line):
                self.assertEqual(digest._WARN, digest._flag(line))

    def test_the_words_alone_are_still_ordinary(self):
        for line in ("no panic here", "the warning sign", "an error TS file", "errors: none"):
            with self.subTest(line=line):
                self.assertEqual(0, digest._flag(line))


class TestTheAnswerTheModuleGets(RepoCase):
    def ask(self, command: str, text: str, **extra) -> dict:
        return outputs.answer(self.ctx(), {"command": command, "stdout": text, "stderr": "", **extra})

    def test_a_long_passing_suite_is_answered_with_a_digest_and_its_whole_kept(self):
        said = self.ask("pytest -v", VERBOSE_RUN)
        first, _, body = said["stdout"].partition("\n")
        kept = first.split("the whole output is in ")[1].split(" — ")[0]
        self.assertIn("4000 passed", body)
        self.assertEqual(VERBOSE_RUN, Path(kept).read_text(encoding="utf-8"))
        self.assertIn("/.claude/claude-bestpractice/out/", kept)
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.repo,
                                capture_output=True, text=True).stdout
        self.assertNotIn("out/", status, "a kept output is uncommitted work to every git check")

    def test_what_a_session_asked_to_read_is_never_touched(self):
        self.assertEqual({}, self.ask("cat pytest.log", VERBOSE_RUN))

    def test_another_command_is_left_alone_until_claude_code_would_cut_it(self):
        self.assertEqual({}, self.ask("./scripts/report.sh", VERBOSE_RUN))
        persisted = self.tmp / "persisted.txt"
        persisted.write_text(VERBOSE_RUN, encoding="utf-8")
        said = self.ask("./scripts/report.sh", VERBOSE_RUN[:2_000], persisted=str(persisted))
        self.assertIn(str(persisted), said["stdout"].split("\n", 1)[0])
        self.assertFalse((self.repo / ".claude" / "claude-bestpractice" / "out").exists(),
                         "Claude Code's own file is named, not copied")

    def test_the_founder_can_switch_it_off(self):
        self.configure(compress_output=False)
        self.assertEqual({}, self.ask("pytest -v", VERBOSE_RUN))

    def test_old_outputs_are_let_go(self):
        home = self.repo / ".claude" / "claude-bestpractice" / "out"
        home.mkdir(parents=True)
        for n in range(outputs.KEPT + 5):
            stale = home / f"2026010{n:03d}.log"
            stale.write_text("x", encoding="utf-8")
            os.utime(stale, (time.time() - n, time.time() - n))
        self.ask("pytest -v", VERBOSE_RUN)
        self.assertEqual(outputs.KEPT, len(list(home.glob("*.log"))))


class TestTheDoorTheModuleAsksThrough(RepoCase):
    def door(self, asked: str, request: dict) -> dict:
        proc = subprocess.run([sys.executable, str(BIN / "claude-bp-mod"), asked],
                              input=json.dumps({"cwd": str(self.repo), **request}),
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout)

    def test_a_digest_comes_back_as_json(self):
        said = self.door("digest", {"command": "pytest -v", "stdout": VERBOSE_RUN, "session": "s1"})
        self.assertIn("4000 passed", said["stdout"])

    def test_the_settings_say_what_the_founder_left_on(self):
        self.configure(compress_output=False, subagent_min_model="opus")
        said = self.door("settings", {})
        self.assertEqual({"enabled": True, "compress_output": False,
                          "subagent_min_model": "opus", "on_sonnet": ["Explore", "general-purpose"]}, said)

    def test_with_the_plugin_off_it_changes_nothing(self):
        self.configure(enabled=False)
        self.assertEqual({}, self.door("digest", {"command": "pytest -v", "stdout": VERBOSE_RUN}))
        self.assertFalse(self.door("settings", {})["compress_output"])


class TestWhoIsDoingWhat(RepoCase):
    def test_a_listing_names_each_other_session_with_its_card(self):
        ctx = self.ctx()
        mine, theirs = sid(self.repo, "harness-me"), sid(self.repo, "harness-them")
        # Two sessions are two CLIs: one pid under two harness ids is one CLI that moved to
        # another conversation, and is listed once, as itself (`board._not_this_session`).
        other_cli = subprocess.Popen(["sleep", "300"])
        self.addCleanup(other_cli.wait)
        self.addCleanup(other_cli.kill)
        for session_id, name, pid in ((mine, "repo-me", None), (theirs, "repo-them", other_cli.pid)):
            rec = self.session_record(session_id, pid)
            rec.name = name
            sessions.register(ctx, rec)
        card = plan.add(ctx, "OTA banner on the home screen", paths=["app/home.tsx"], done_when="shown")
        plan.claim(ctx, card.id, theirs, ctx.branch)
        said = board.roster(ctx, "harness-me")
        self.assertIn("repo-them:", said)
        self.assertIn("OTA banner on the home screen", said)
        self.assertNotIn("repo-me:", said)

    def test_alone_it_says_nothing(self):
        rec = self.session_record(sid(self.repo, "harness-me"))
        sessions.register(self.ctx(), rec)
        self.assertEqual("", board.roster(self.ctx(), "harness-me"))


class TestTheSwitches(RepoCase):
    def test_the_founder_switches_them_by_saying_so(self):
        self.assertEqual({"compress_output": "off", "lint_on_edit": "off"},
                         config.switches_in("compress_output off\nlint_on_edit off"))
        self.assertEqual({}, config.switches_in("route_search off"),
                         "a switch whose key is gone is no switch")
