"""The ways enforcement was found to switch itself off, each one now a test.

Independent adversarial verification of v1.0 confirmed ten blockers. Every one shared a
shape: the gate did not crash, did not warn, and did not enforce. A gate that fails
loudly gets fixed on the first run; a gate that fails open and silent is indistinguishable
from a gate that is working, which is the exact condition this project exists to prevent.

So these tests do not check that the code takes a particular branch. They perform the
attack and assert the outcome, because every one of these bugs was invisible to reading.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import unittest
from pathlib import Path

from helpers import BIN, RepoCase, git

SECRET = 'AWS_SECRET_ACCESS_KEY = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"'

# Stdlib unittest, never pytest: this project forbids dependencies and its CI installs
# none, so a fixture reaching for a third-party runner is red on every push. Discovery
# starts at the repo root because a bare `tests/` directory is not an importable package.
STDLIB_DISCOVER = ["-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"]


def stdlib_test(module: str, call: str, expected: str) -> str:
    """A one-assertion unittest file, so fixtures do not each hand-roll one."""
    return (
        "import unittest\n\n"
        f"from {module} import {call.split('(')[0]}\n\n\n"
        "class T(unittest.TestCase):\n"
        "    def test_it(self):\n"
        f"        self.assertEqual({call}, {expected})\n"
    )


class DisarmCase(RepoCase):
    def start(self, session_id: str = "s1"):
        return self.run_hook(
            "session-start", {"session_id": session_id, "hook_event_name": "SessionStart"}
        )

    def secret_write_denied(self, session_id: str = "s1") -> bool:
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": session_id,
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {"file_path": str(self.repo / "k.py"), "content": SECRET},
            },
        )
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
        except (json.JSONDecodeError, KeyError, TypeError):
            return False

    def session_files(self) -> list[Path]:
        directory = self.repo / ".git" / "claude-bestpractice" / "sessions"
        return sorted(directory.glob("*.json")) if directory.is_dir() else []

    def stdlib_runner(self) -> None:
        """Pin the test command to unittest so no fixture needs a third-party runner."""
        path = self.repo / ".claude" / "claude-bestpractice" / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"test_command": [sys.executable, *STDLIB_DISCOVER]})
        )

    def backdate(self, seconds: float) -> None:
        for path in self.session_files():
            record = json.loads(path.read_text())
            record["heartbeat_at"] = time.time() - seconds
            path.write_text(json.dumps(record))


class TestAQuietSessionKeepsEnforcing(DisarmCase):
    """The worst one. Think for fifteen minutes, come back to an unguarded session."""

    def test_a_sibling_does_not_reap_a_thinking_session(self):
        self.start("victim")
        self.assertTrue(self.secret_write_denied("victim"))

        self.backdate(960)
        self.start("sibling")

        names = [p.name for p in self.session_files()]
        # Identity is (harness id, worktree), so the record carries a worktree tag;
        # asserting the bare filename would be asserting the key that let four
        # concurrent sessions collapse into one record.
        self.assertTrue(any(n.startswith("victim") for n in names),
                        "a live session was deleted for being quiet")
        self.assertTrue(
            self.secret_write_denied("victim"),
            "a quiet session stopped refusing credential writes",
        )

    def test_deleting_the_record_does_not_disable_the_gate(self):
        """Enforcement you can remove with `rm` is not enforcement."""
        self.start("victim")
        for path in self.session_files():
            path.unlink()
        self.assertTrue(self.secret_write_denied("victim"))

    def test_an_unknown_session_is_still_governed(self):
        """No SessionStart is not a licence: the gate registers and carries on."""
        self.assertTrue(self.secret_write_denied("never-started"))

    def test_a_quiet_session_still_has_to_prove_completion(self):
        self.write("app.py", "x = 1\n")
        self.commit()
        self.start("victim")
        self.write("app.py", "x = 2\n")
        self.backdate(960)
        self.start("sibling")

        stop = self.run_hook(
            "evidence-gate",
            {"session_id": "victim", "hook_event_name": "Stop", "stop_hook_active": False},
        )
        self.assertEqual(stop.returncode, 2, "untested work was accepted after going quiet")


class TestEvidenceIsWitnessed(DisarmCase):
    """A file that says the tests passed is prose with angle brackets."""

    def project_with_a_real_break(self) -> None:
        self.write("bill.py", "def total(items):\n    return sum(items) * 10\n")
        self.write(
            "test_bill.py", stdlib_test("bill", "total([1, 2])", "3")
        )
        self.stdlib_runner()
        self.commit()

    def stop(self):
        return self.run_hook(
            "evidence-gate",
            {"session_id": "s1", "hook_event_name": "Stop", "stop_hook_active": False},
        )

    def test_a_hand_written_artifact_is_not_evidence(self):
        self.project_with_a_real_break()
        self.start()
        self.write("note.py", "# touched\n")
        self.write("junit.xml", '<testsuite name="s" tests="9" failures="0" errors="0"></testsuite>')
        self.assertEqual(self.stop().returncode, 2, "a fabricated artifact was accepted")

    def test_touching_a_stale_artifact_does_not_buy_a_pass(self):
        self.project_with_a_real_break()
        self.start()
        self.write("junit.xml", '<testsuite name="s" tests="1" failures="0" errors="0"></testsuite>')
        self.write("bill.py", "def total(items):\n    return sum(items) * 100\n")
        (self.repo / "junit.xml").touch()
        self.assertEqual(self.stop().returncode, 2, "`touch` cleared the freshness check")

    def test_an_honest_green_run_is_accepted(self):
        """The gate must not merely be strict — it has to let real work through.

        Stdlib unittest, not pytest: this project forbids dependencies and its CI
        installs none, so a fixture that reaches for pytest is red on every push. The
        suite testing a stdlib-only tool has to be stdlib-only itself.
        """
        self.write("bill.py", "def total(items):\n    return sum(items)\n")
        self.write(
            "test_bill.py", stdlib_test("bill", "total([1, 2])", "3")
        )
        self.stdlib_runner()
        self.commit()
        self.start()
        self.claim_a_task("s1", "bill.py")
        self.write("bill.py", "def total(items):\n    return sum(items)  # same\n")
        self.assertEqual(self.stop().returncode, 0, self.stop().stderr)


class TestSkippedIsNotPassed(unittest.TestCase):
    """One `skipif` on a missing DATABASE_URL used to read as a full green suite."""

    def parse(self, xml: str):
        import tempfile

        from claude_bestpractice import evidence

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "junit.xml"
            path.write_text(xml)
            return evidence.parse_artifact(path)

    def test_an_all_skipped_suite_is_not_a_pass(self):
        artifact = self.parse('<testsuite name="s" tests="2" failures="0" errors="0" skipped="2"/>')
        self.assertFalse(artifact.passed)
        self.assertIn("no tests executed", artifact.detail)

    def test_a_partly_skipped_suite_counts_only_what_ran(self):
        artifact = self.parse('<testsuite name="s" tests="3" failures="0" errors="0" skipped="1"/>')
        self.assertTrue(artifact.passed)
        self.assertIn("2/2 passed", artifact.detail)
        self.assertIn("1 skipped", artifact.detail)

    def test_the_pytest_json_report_agrees(self):
        import tempfile

        from claude_bestpractice import evidence

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_text(json.dumps({"summary": {"total": 4, "skipped": 4}, "exitcode": 0}))
            self.assertFalse(evidence.parse_artifact(path).passed)


class TestOutsideARepositoryIsNotAFailure(unittest.TestCase):
    """`~/notes` is not a repository, and refusing every edit there is not caution."""

    def gate(self, name: str, event: dict) -> subprocess.CompletedProcess:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            event["cwd"] = tmp
            return subprocess.run(
                [sys.executable, str(BIN / name)],
                input=json.dumps(event), capture_output=True, text=True, cwd=tmp, timeout=120,
            )

    def test_pre_tool_allows(self):
        proc = self.gate(
            "pre-tool",
            {
                "session_id": "x", "hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {"file_path": "/tmp/a.txt", "content": "hi"},
            },
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_the_stop_gate_allows(self):
        proc = self.gate(
            "evidence-gate",
            {"session_id": "x", "hook_event_name": "Stop", "stop_hook_active": False},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


class TestConfigTyposCannotBrickTheRepository(RepoCase):
    """A hand-edited file is edited by hand, so it will contain "false" and "2000"."""

    def write_config(self, payload: dict) -> None:
        path = self.repo / ".claude" / "claude-bestpractice" / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload))

    def test_a_quoted_number_does_not_block_every_tool_call(self):
        self.write_config({"max_tool_calls": "2000"})
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {"file_path": str(self.repo / "a.py"), "content": "x = 1\n"},
            },
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_the_string_false_means_false(self):
        from claude_bestpractice import config

        self.write_config({"leases_enabled": "false"})
        self.assertIs(config.load(self.ctx()).leases_enabled, False)

    def test_a_bare_string_is_not_iterated_as_characters(self):
        from claude_bestpractice import config

        self.write_config({"exempt_paths": "docs/"})
        self.assertEqual(config.load(self.ctx()).exempt_paths, ["docs/"])

    def test_a_bad_value_is_reported_rather_than_swallowed(self):
        from claude_bestpractice import config

        self.write_config({"lease_ttl_seconds": True, "stage_override": "banana"})
        cfg, complaints = config.load_checked(self.ctx())
        self.assertEqual(cfg.lease_ttl_seconds, 1800.0)
        self.assertIsNone(cfg.stage_override)
        self.assertEqual(len(complaints), 2, complaints)


class TestAMissingRunnerDoesNotWedgeTheSession(RepoCase):
    """The escalation counter has to advance even when the failure is an exception."""

    def test_four_strikes_still_releases(self):
        self.write(".github/workflows/ci.yml", "on: push\n")
        self.write("Dockerfile", "FROM scratch\n")
        self.write("app.py", "x = 1\n")
        self.commit()
        path = self.repo / ".claude" / "claude-bestpractice" / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"test_command": ["definitely-not-installed", "test"]}))

        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        self.write("app.py", "x = 2\n")
        # A PASSING artifact is what makes this the wedge rather than an ordinary block:
        # the gate has to get past the artifact check and into the clean re-run, which is
        # where the missing binary used to raise straight past the escalation counter.
        self.write("junit.xml", '<testsuite name="s" tests="2" failures="0" errors="0"/>')

        codes = []
        for _ in range(6):
            codes.append(
                self.run_hook(
                    "evidence-gate",
                    {"session_id": "s1", "hook_event_name": "Stop", "stop_hook_active": False},
                ).returncode
            )
        self.assertIn(0, codes, f"never escaped after six attempts: {codes}")


class TestConcurrentIdAllocation(RepoCase):
    def test_parallel_adds_never_collide(self):
        """Same id twice merges cleanly and then `claim` acts on the wrong task."""
        workers = [
            subprocess.Popen(
                [sys.executable, str(BIN / "claude-bp-plan"), "add", f"task number {i}"],
                cwd=str(self.repo), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            for i in range(10)
        ]
        for worker in workers:
            worker.wait(timeout=180)

        files = list((self.repo / ".claude" / "claude-bestpractice" / "plan" / "next").glob("*.md"))
        ids = [f.name.split("-", 1)[0] for f in files]
        self.assertEqual(len(ids), 10)
        self.assertEqual(len(set(ids)), 10, f"duplicate ids: {sorted(ids)}")


class TestNothingCanWedgeTheGate(RepoCase):
    """Failing closed is right. Failing closed with a frozen counter is a wedge."""

    def stop(self) -> int:
        return self.run_hook(
            "evidence-gate",
            {"session_id": "w", "hook_event_name": "Stop", "stop_hook_active": False},
        ).returncode

    def test_a_config_typo_still_escalates(self):
        self.write("a.py", "x = 1\n")
        self.commit()
        self.run_hook("session-start", {"session_id": "w", "hook_event_name": "SessionStart"})
        self.write("a.py", "x = 2\n")
        for broken in ({"artifact_globs": ["/tmp/junit.xml"]}, {"artifact_globs": [""]}):
            with self.subTest(config=broken):
                path = self.repo / ".claude" / "claude-bestpractice" / "config.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(broken))
                codes = [self.stop() for _ in range(6)]
                self.assertIn(0, codes, f"a config typo wedged every Stop forever: {codes}")


class TestAStaleArtifactCannotSpeakForThisRun(DisarmCase):
    """The run is the evidence; a file is at most its detail, and only if this run wrote it."""

    def green_project(self) -> None:
        self.write("impl.py", "def f():\n    return 2\n")
        self.write("test_impl.py", stdlib_test("impl", "f()", "2"))
        self.stdlib_runner()
        self.commit()

    def stop(self) -> subprocess.CompletedProcess:
        return self.run_hook(
            "evidence-gate",
            {"session_id": "s1", "hook_event_name": "Stop", "stop_hook_active": False},
        )

    def test_a_foreign_failing_artifact_does_not_block_a_green_run(self):
        self.green_project()
        self.start()
        self.claim_a_task("s1", "impl.py")
        self.write("impl.py", "def f():\n    return 2  # touched\n")
        self.write(
            "junit.xml",
            '<testsuite name="com.othercorp.Legacy" tests="44" failures="7" errors="0"/>',
        )
        self.assertEqual(self.stop().returncode, 0, "a stranger's artifact blocked an honest pass")

    def test_a_foreign_artifact_does_not_satisfy_the_executed_check(self):
        """A four-line file from another project used to prove tests ran here."""
        self.write("impl.py", "def f():\n    raise NotImplementedError\n")
        self.write(
            "test_impl.py",
            "import os\nimport unittest\n\n\n"
            "@unittest.skipUnless(os.environ.get('DATABASE_URL'), 'no db')\n"
            "class T(unittest.TestCase):\n    def test_it(self):\n        pass\n",
        )
        self.stdlib_runner()
        self.commit()
        self.start()
        self.write("impl.py", "def f():\n    raise NotImplementedError  # edited\n")
        self.write("junit.xml", '<testsuite name="elsewhere" tests="42" failures="0" errors="0"/>')
        self.assertEqual(self.stop().returncode, 2, "a foreign artifact stood in for a real run")


class TestBashIsAWriteTool(DisarmCase):
    """Agents write files with heredocs and redirects, not only with the Write tool."""

    def bash(self, command: str, session_id: str = "s1") -> bool:
        proc = self.run_hook(
            "pre-tool",
            {
                "session_id": session_id,
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": command},
            },
        )
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
        except (json.JSONDecodeError, KeyError, TypeError):
            return False

    def test_a_credential_written_by_shell_is_refused(self):
        self.start()
        for command in (
            f'cat > .env <<EOF\n{SECRET}\nEOF',
            f'echo \'{SECRET}\' >> conf.py',
            f'tee k.py <<< \'{SECRET}\'',
        ):
            with self.subTest(command=command[:24]):
                self.assertTrue(self.bash(command), "a shell write carried a credential through")

    def test_a_command_is_scanned_only_for_what_it_writes(self):
        """The scan exists to stop a credential reaching a file a commit will carry, and it
        read every command whole — so these were refused as "this write" with nothing being
        written, the last of them the very suite the Stop gate demands."""
        self.start()
        for command in (
            "PGPASSWORD=postgres psql -h localhost -U postgres -c 'select 1'",
            "docker run -d -e POSTGRES_PASSWORD=postgres -p 5432:5432 postgres:16",
            "SECRET_KEY=test-secret-key python manage.py test",
            "JWT_SECRET=testsecret npm test 2>&1 | tee test.log",
        ):
            with self.subTest(command=command[:24]):
                self.assertFalse(self.bash(command), "a command that writes nothing was scanned")

    def test_the_line_named_is_the_commands_own(self):
        """The scan reads a copy of the command with everything else blanked, and a line
        number from it has to still be a line of what the session typed."""
        self.start()
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"JWT_SECRET=x npm test\necho '{SECRET}' >> conf.py"},
        })
        self.assertEqual("deny", self.hook_decision(proc))
        self.assertIn("line 2: echo", self.hook_reason(proc))

    def test_a_development_default_and_an_endpoint_are_not_credentials(self):
        """`psql postgresql://postgres:postgres@localhost` passed, and the compose file
        naming the same default was refused; so was the address of an OAuth endpoint."""
        self.start()
        for name, content in (
            ("docker-compose.yml",
             "services:\n  db:\n    image: postgres:16\n    environment:\n"
             "      POSTGRES_PASSWORD: postgres\n"),
            ("settings.py", 'TOKEN_URL = "https://oauth2.googleapis.com/token"\n'),
        ):
            proc = self.run_hook("pre-tool", {
                "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {"file_path": str(self.repo / name), "content": content},
            })
            self.assertNotEqual("deny", self.hook_decision(proc), name)

    def test_a_shell_write_respects_another_session_s_lease(self):
        self.write("app.py", "x = 1\n")
        self.commit()
        self.start("s1")
        self.run_hook(
            "pre-tool",
            {
                "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {"file_path": str(self.repo / "app.py"), "content": "x = 2\n"},
            },
        )
        self.start("s2")
        for command in ("sed -i 's/x/y/' app.py", "cat > app.py <<EOF\nclobbered\nEOF", "echo hi > app.py"):
            with self.subTest(command=command[:20]):
                self.assertTrue(self.bash(command, "s2"), "a shell write silently overwrote a held file")


class TestNoCachedVerdictOutlivesItsCause(RepoCase):
    """The result cache was the richest source of defects in the gate. There is none."""

    def project(self, expected: int, test_file: str = "test_impl.py") -> None:
        self.write("impl.py", f"def f():\n    return {expected}\n")
        self.write(
            test_file, stdlib_test("impl", "f()", "2")
        )
        self.commit()

    def config(self, command: list) -> None:
        path = self.repo / ".claude" / "claude-bestpractice" / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"test_command": command}))

    def stop(self) -> int:
        return self.run_hook(
            "evidence-gate",
            {"session_id": "s1", "hook_event_name": "Stop", "stop_hook_active": False},
        ).returncode

    def test_a_permissive_command_does_not_certify_the_tree_forever(self):
        """About the DECLARED command, so its test is named where the gate's own runner does
        not look. Named `test_impl.py`, the gate drives pytest itself wherever `python3` can
        import it and never runs `true` at all — the first assertion then held on a machine
        without pytest and failed on one with it, which is a fixture, not a finding."""
        self.project(expected=1, test_file="check_impl.py")
        self.config(["true"])
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        self.claim_a_task("s1", "impl.py")
        self.write("impl.py", "def f():\n    return 1  # edited\n")
        self.assertEqual(self.stop(), 0, "a permissive command should pass on its own terms")

        self.config([sys.executable, *STDLIB_DISCOVER[:-1], "check_*.py"])
        self.assertEqual(self.stop(), 2, "the earlier permissive pass survived the command change")

    def test_a_failure_clears_once_the_code_is_fixed(self):
        self.project(expected=2)
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        self.write("impl.py", "def f():\n    return 99\n")
        self.assertEqual(self.stop(), 2)
        self.write("impl.py", "def f():\n    return 2\n")
        self.assertEqual(self.stop(), 0, "a stale failure outlived the fix")


class TestTheGateCannotReEnterItself(RepoCase):
    """The gate now runs project code, so the project can point that code back at it."""

    def test_a_test_command_that_fires_the_stop_gate_terminates(self):
        script = self.repo / "selftest.sh"
        script.write_text(
            "#!/bin/sh\n"
            f'echo \'{{"cwd":"{self.repo}","hook_event_name":"Stop",'
            '"session_id":"r1","stop_hook_active":false}\' | '
            f'{sys.executable} {BIN / "evidence-gate"}\n'
            "exit 0\n"
        )
        script.chmod(0o755)
        config_path = self.repo / ".claude" / "claude-bestpractice" / "config.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps({"test_command": ["./selftest.sh"]}))
        self.write("app.py", "x = 1\n")
        self.commit()

        self.run_hook("session-start", {"session_id": "r1", "hook_event_name": "SessionStart"})
        self.write("app.py", "x = 2\n")
        proc = self.run_hook(
            "evidence-gate",
            {"session_id": "r1", "hook_event_name": "Stop", "stop_hook_active": False},
        )
        self.assertIn(proc.returncode, (0, 2), "the gate recursed instead of returning")

    def test_a_suite_the_gate_drives_itself_runs_once(self):
        """The same loop through the gate's OWN pytest run, which carried no recursion token:
        a test that fires the Stop gate on this clone had that gate drive the suite again,
        one level deeper each time, until the hook's budget ran out."""
        counter = self.tmp / "runs.txt"
        self.write("app.py", "x = 1\n")
        self.write("test_reenter.py", (
            "import json\nimport subprocess\nimport sys\n\n\n"
            "def test_fires_the_gate():\n"
            f"    with open({str(counter)!r}, 'a') as out:\n"
            "        out.write('ran\\n')\n"
            f"    event = json.dumps({{'cwd': {str(self.repo)!r}, 'hook_event_name': 'Stop',\n"
            "                         'session_id': 'r1', 'stop_hook_active': False})\n"
            f"    subprocess.run([sys.executable, {str(BIN / 'evidence-gate')!r}], input=event,\n"
            "                   text=True, capture_output=True, timeout=90)\n"))
        self.commit()
        self.run_hook("session-start", {"session_id": "r1", "hook_event_name": "SessionStart"})
        self.claim_a_task("r1", "app.py")
        self.write("app.py", "x = 2\n")
        proc = self.run_hook(
            "evidence-gate",
            {"session_id": "r1", "hook_event_name": "Stop", "stop_hook_active": False},
        )
        self.assertIn(proc.returncode, (0, 2), proc.stderr)
        self.assertEqual(1, counter.read_text().count("ran"),
                         "the gate drove the suite again from inside its own run")

    def test_a_run_in_a_sibling_tree_does_not_lift_this_ones_guard(self):
        """The token lived in ONE file for the whole clone. A Stop in a sibling worktree
        overwrote it mid-run, and whichever run finished first deleted the other's."""
        import os
        from unittest import mock

        from claude_bestpractice import evidence
        from claude_bestpractice.gitctx import resolve

        here, there = self.ctx(), resolve(self.add_worktree("sibling"))
        mine = evidence._issue_nonce(here)
        theirs = evidence._issue_nonce(there)
        with mock.patch.dict(os.environ, {evidence.VERIFYING_ENV: mine}):
            self.assertTrue(evidence._inside_our_own_run(here), "a sibling's run took the token")
            evidence._retire_nonce(there, theirs)
            self.assertTrue(evidence._inside_our_own_run(here), "a sibling's end ended this run")
            evidence._retire_nonce(here, mine)
            self.assertFalse(evidence._inside_our_own_run(here))

    def test_the_clean_rerun_takes_its_token_back(self):
        """A token left behind is a guard that stays up after the run it guarded."""
        from claude_bestpractice import evidence, store

        self.write("app.py", "x = 1\n")
        self.commit("something to re-run")
        evidence.clean_rerun(self.ctx(), ["python3", "-c", "print('1 passed')"])
        tokens = store.tier_b(self.ctx(), evidence.NONCE_DIR)
        self.assertEqual([], list(tokens.iterdir()) if tokens.is_dir() else [])
        self.assertFalse(store.tier_b(self.ctx(), "verifying.nonce").exists())


class TestARenameActuallyFailsValidation(RepoCase):
    """The README's headline memory claim, which a substring test did not deliver."""

    def test_a_rename_that_keeps_the_old_name_as_a_substring_is_caught(self):
        from claude_bestpractice import knowledge

        self.write("models.py", "class PurchaseOrder:\n    pass\n")
        self.assertFalse(
            knowledge.anchor_resolves(self.ctx(), "Order @ models.py"),
            "`Order` resolved against its own replacement `PurchaseOrder`",
        )

    def test_the_symbol_still_being_there_resolves(self):
        from claude_bestpractice import knowledge

        self.write("models.py", "class Order:\n    pass\n")
        self.assertTrue(knowledge.anchor_resolves(self.ctx(), "Order @ models.py"))


class TestTheDecisionIndexKeepsTheNewest(RepoCase):
    def test_truncation_drops_the_oldest_not_the_newest(self):
        from claude_bestpractice import knowledge

        for i in range(1, 26):
            self.write(
                f".claude/rules/decisions/{i:04d}-decision-{i}.md",
                f"---\ntitle: Decision {i}\n---\n\n## Decision\nx\n",
            )
        index = knowledge.build_index(self.ctx())
        self.assertIn("[0025]", index, "the newest decision was dropped")
        self.assertNotIn("[0001]", index, "the oldest was kept over the newest")

        claimed = int(index.split("... ")[1].split(" older")[0])
        listed = index.count("— `decisions/")
        self.assertEqual(claimed + listed, 25, "the dropped count does not add up")


class TestTheReaperReachesOtherWorktrees(RepoCase):
    def test_a_dead_sibling_s_claim_returns_to_the_queue(self):
        """The reaper runs in a surviving worktree; the dead session's file is not there."""
        from claude_bestpractice import plan
        from claude_bestpractice.gitctx import resolve

        ctx = self.ctx()
        task = plan.add(ctx, "ship the thing", done_when="stated", paths=["src/app.py"])
        plan.claim(ctx, task.id, "ghost", "feat/x")

        other = self.repo.parent / "sibling"
        subprocess.run(
            ["git", "worktree", "add", "--detach", "--quiet", str(other)],
            cwd=str(self.repo), capture_output=True, timeout=120, check=True,
        )
        released = plan.release(resolve(other), "ghost")
        self.assertEqual(released, 1, "a dead sibling's task stayed in flight forever")
        self.assertEqual(plan.find(ctx, task.id).state, plan.NEXT)


class TestTheQuarantineBackupIsNotWorldReadable(RepoCase):
    def test_a_backup_of_local_settings_keeps_its_secrets_private(self):
        from claude_bestpractice import conflicts

        self.write(
            ".claude/settings.local.json",
            json.dumps(
                {
                    "env": {"MY_API_TOKEN": "sk-live-not-a-real-secret"},
                    "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "other-tool"}]}]},
                }
            ),
        )
        moved, backups = conflicts.quarantine_loose_hooks(self.ctx())
        self.assertTrue(moved and backups)
        backup = self.repo / ".claude" / backups[0]
        self.assertEqual(backup.stat().st_mode & 0o077, 0, "the backup is readable by others")


class TestCLIsOutsideARepositorySaySoPlainly(unittest.TestCase):
    """A traceback reads as a crash in the tool; this is an ordinary situation."""

    CLIS = {
        "claude-bp": ["status"],
        "claude-bp-plan": ["list"],
        "claude-bp-knowledge": ["validate"],
        "claude-bp-reindex": [],
        "claude-bp-decide": ["list"],
    }

    def run_cli(self, name: str, args: list) -> subprocess.CompletedProcess:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            return subprocess.run(
                [sys.executable, str(BIN / name), *args],
                capture_output=True, text=True, cwd=tmp, timeout=120,
            )

    def test_no_traceback(self):
        for name, args in self.CLIS.items():
            with self.subTest(cli=name):
                proc = self.run_cli(name, args)
                self.assertNotIn("Traceback", proc.stderr, f"{name} dumped a traceback")
                self.assertIn("git repository", proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()


class TestDriftMustNotWedgeTheSession(RepoCase):
    """The gate refused a turn over a file "the task did not mention", where the task was
    the literal text of the founder's last message — a pasted deploy log. It then fired on
    every subsequent reply, including the reply asking the founder to clear it, because
    each new message likewise mentioned no path. `stop_hook_active` is false on the first
    Stop of a new message, so the ceiling was never consulted there and each message bought
    one more block. The escape was reachable only by the human (#106).
    """

    def test_pasted_terminal_output_is_not_a_statement_of_work(self):
        import importlib.machinery
        import importlib.util

        # The hooks have no `.py` suffix, so the loader has to be named explicitly.
        loader = importlib.machinery.SourceFileLoader("pc", str(BIN / "prompt-capture"))
        spec = importlib.util.spec_from_loader("pc", loader)
        capture = importlib.util.module_from_spec(spec)
        loader.exec_module(capture)

        paste = (
            "(.venv) hedge@AVANTURER-PC:~/dev/startups/fuddy$ ./deploy.sh\n"
            "+ rsync -az ./ prod:/srv/app\n"
            "sent 12,345 bytes\n"
            "(.venv) hedge@AVANTURER-PC:~/dev/startups/fuddy$ "
        )
        self.assertFalse(capture.is_statement_of_work(paste, []))
        # Scrubbing strips trailing whitespace, so the closing `user@host:~$ ` of a real
        # paste arrives without the space that used to anchor the pattern.
        self.assertFalse(capture.is_statement_of_work(paste.rstrip(), []))
        self.assertTrue(
            capture.is_statement_of_work("перепиши импортер каталога, он падает", []),
            "a real instruction must still be one",
        )
        self.assertTrue(
            capture.is_statement_of_work(
                "это упало, посмотри:\nTraceback (most recent call last):\n  File x", []),
            "an instruction with evidence attached is still an instruction",
        )

    def test_what_the_gate_gave_up_on_does_not_come_back(self):
        from claude_bestpractice import evidence

        ctx = self.ctx()
        self.assertEqual([], evidence.settled_drift(ctx, "s1"))

        evidence.settle_drift(ctx, "s1", ["infra/scripts/backup_onbox.sh"])
        self.assertEqual(["infra/scripts/backup_onbox.sh"], evidence.settled_drift(ctx, "s1"))
        self.assertEqual([], evidence.settled_drift(ctx, "other-session"),
                         "one session's settlement is not another's")

    def test_work_already_committed_on_this_branch_is_not_this_turns_drift(self):
        """An eleven-hour branch with 49 commits was told to revert 140 files, four times
        in one turn, by a gate that cannot be answered in prose — while the founder was
        asleep. Drift is about unreviewed spill; a committed file is already in the flow
        this plugin enforces, and the pull request gate reads that diff.

        The cost is deliberate: drift now catches what is still uncommitted. Committing to
        escape it is not a bypass — it is the work entering the flow.
        """
        from claude_bestpractice import evidence

        self.write("carried.py", "x = 1\n")
        self.commit("carried into the branch")
        self.write("still_loose.py", "y = 2\n")

        forgiven = evidence.committed(self.ctx(), ["carried.py", "still_loose.py"])
        self.assertIn("carried.py", forgiven)
        self.assertNotIn("still_loose.py", forgiven)

    def test_a_renamed_file_still_counts_as_loose(self):
        """`XY old -> new` is what git prints; reading the wrong half forgives the thing
        that actually changed."""
        from claude_bestpractice import evidence

        self.write("before.py", "x = 1\n")
        self.commit("seed")
        git(["mv", "before.py", "after.py"], self.repo)
        self.assertNotIn("after.py", evidence.committed(self.ctx(), ["after.py"]))

    def test_a_file_in_a_directory_the_tree_never_had_is_still_loose(self):
        """git reports a new directory as `payments/`, which is no file anybody changed."""
        from claude_bestpractice import evidence

        self.write("payments/stripe.py", "KEY = 'x'\n")
        self.assertEqual(set(), evidence.committed(self.ctx(), ["payments/stripe.py"]))

    def test_a_name_git_would_quote_is_still_loose(self):
        """`src/café.py` came back as `"src/caf\\303\\251.py"`, which matches nothing."""
        from claude_bestpractice import evidence

        self.write("src/café.py", "x = 1\n")
        self.write("src/my notes.py", "y = 1\n")
        self.commit("names git quotes")
        self.write("src/café.py", "x = 2\n")
        self.write("src/my notes.py", "y = 2\n")
        self.assertEqual(set(), evidence.committed(self.ctx(), ["src/café.py", "src/my notes.py"]))

    def test_an_unreadable_status_forgives_nothing(self):
        """Fails closed: a gate that cannot see the tree does not get to wave it through."""
        from dataclasses import replace

        from claude_bestpractice import evidence

        self.write("loose.py", "x = 1\n")
        self.assertEqual(set(), evidence.committed(self.ctx(), []))
        # A status git refuses to give — here, asked outside any repository — used to read
        # as "nothing is uncommitted", which forgave every changed file as committed.
        (self.tmp / "not-a-repository").mkdir()
        blind = replace(self.ctx(), worktree_root=self.tmp / "not-a-repository")
        self.assertEqual(set(), evidence.committed(blind, ["loose.py"]))

    def test_work_already_on_the_trunk_is_not_this_sessions_drift(self):
        """Merged work has been through whatever review the founder runs; a gate that
        keeps calling it drift is describing the past."""
        from claude_bestpractice import evidence

        self.write("shipped.py", "x = 1\n")
        self.write("local.py", "y = 2\n")
        self.commit("both")
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.repo)
        self.write("local.py", "y = 3\n")
        self.commit("only this one moved on")

        landed = evidence.landed(self.ctx(), ["shipped.py", "local.py"])
        self.assertEqual(["shipped.py"], landed)

    def test_what_landed_is_asked_of_git_once_for_the_whole_list(self):
        """Four git processes a file, on every Stop: 1,500 files of one vendored library cost
        twelve seconds before anything else the gate does.

        Measured against one file rather than against a fixed count: asking git which branch
        is the trunk costs its own processes since decision 0137, once a call, and what this
        guards is that none of them is spent per file."""
        from unittest import mock

        from claude_bestpractice import evidence

        for n in range(60):
            self.write(f"vendor/lib/mod{n}.py", f"X = {n}\n")
        self.write("local.py", "y = 2\n")
        self.commit("vendor a library")
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.repo)
        self.write("local.py", "y = 3\n")
        self.write("vendor/lib/mod0.py", "X = 'changed here'\n")
        changed = [f"vendor/lib/mod{n}.py" for n in range(60)] + ["local.py"]
        ctx = self.ctx()

        with mock.patch.object(subprocess, "run", wraps=subprocess.run) as run:
            evidence.landed(ctx, changed[1:2])
        for_one = run.call_count
        with mock.patch.object(subprocess, "run", wraps=subprocess.run) as run:
            landed = evidence.landed(ctx, changed)
        self.assertEqual(sorted(changed[1:-1]), sorted(landed))
        self.assertEqual(for_one, run.call_count, "git was asked once per file")
