"""Where the checks run — the local pre-push gate and the hosted-CI switch.

The property that matters is not "a file was written". It is that a red check actually
stops a push, that turning it off restores whatever was there before, and that the
hosted workflow costs nothing until it is switched on. So most of this drives real
`git push` against a real bare remote.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, REPO_ROOT, RepoCase, git, stub_program

from vibecode_bestway import hostos

CLI = BIN / "vbw-ci"


class CICase(RepoCase):
    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            capture_output=True, text=True, cwd=str(self.repo), timeout=180,
        )

    def ctx(self):
        from vibecode_bestway.gitctx import resolve

        return resolve(self.repo)

    def with_remote(self) -> Path:
        bare = self.repo.parent / "bare.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True, timeout=60)
        git(["remote", "add", "origin", str(bare)], self.repo)
        return bare

    def make_check(self, exit_code: int) -> None:
        body = "check:\n\t@echo 'ran'\n" if exit_code == 0 else "check:\n\t@echo 'red'; exit 1\n"
        (self.repo / "Makefile").write_text(body)
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "makefile"], self.repo)


class TestTheHookStopsAPush(CICase):
    """A hook that runs but cannot refuse is decoration."""

    def test_a_red_check_blocks_the_push(self):
        self.with_remote()
        self.make_check(exit_code=1)
        self.cli("local")
        proc = subprocess.run(
            ["git", "push", "origin", "main"],
            capture_output=True, text=True, cwd=str(self.repo), timeout=180,
        )
        self.assertNotEqual(proc.returncode, 0, "a failing check let the push through")
        self.assertIn("red", proc.stdout + proc.stderr)

    def test_a_green_check_lets_the_push_through(self):
        self.with_remote()
        self.make_check(exit_code=0)
        self.cli("local")
        proc = subprocess.run(
            ["git", "push", "origin", "main"],
            capture_output=True, text=True, cwd=str(self.repo), timeout=180,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_a_fast_gate_the_makefile_names_runs_in_place_of_the_serial_one(self):
        """#383: `make check` serial held each push of this repository 20 to 30 minutes, for
        what `make check-fast` answers in five; the serial run is the release's to make."""
        self.with_remote()
        (self.repo / "Makefile").write_text(
            "check:\n\t@echo slow; exit 1\ncheck-fast:\n\t@echo fast\n")
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "makefile"], self.repo)
        self.cli("local")
        proc = subprocess.run(["git", "push", "origin", "main"], capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("fast", proc.stdout + proc.stderr)
        self.assertNotIn("slow", proc.stdout + proc.stderr)

    def test_a_red_fast_gate_still_blocks_the_push(self):
        self.with_remote()
        (self.repo / "Makefile").write_text(
            "check:\n\t@echo ok\ncheck-fast:\n\t@echo red-fast; exit 1\n")
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "makefile"], self.repo)
        self.cli("local")
        proc = subprocess.run(["git", "push", "origin", "main"], capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180)
        self.assertNotEqual(0, proc.returncode)
        self.assertIn("red-fast", proc.stdout + proc.stderr)

    def test_a_push_that_only_deletes_runs_nothing(self):
        """Reported on 1.73.0: `git push origin --delete <branch>` waited on the whole suite,
        and failed after it once that branch's tree was gone. A deletion carries no code."""
        self.with_remote()
        self.make_check(exit_code=0)
        git(["push", "-q", "--no-verify", "origin", "main:old-feature"], self.repo)
        self.make_check(exit_code=1)
        self.cli("local")

        deleted = subprocess.run(["git", "push", "origin", "--delete", "old-feature"],
                                 capture_output=True, text=True, cwd=str(self.repo), timeout=180)
        pushed = subprocess.run(["git", "push", "origin", "main"],
                                capture_output=True, text=True, cwd=str(self.repo), timeout=180)

        self.assertEqual(0, deleted.returncode, deleted.stderr)
        self.assertNotIn("red", deleted.stdout + deleted.stderr)
        self.assertNotEqual(0, pushed.returncode, "a push with code went out over a red check")

    def test_under_lite_the_hook_a_full_clone_left_runs_nothing(self):
        """Lite runs no check before a push (decision 0204), and a clone that ran full keeps the
        hook setup wrote then: the 10 clones that turned lite at 3.6.0 ran their suite on every
        push until the hook's own calls into this plugin read the profile."""
        from vibecode_bestway import config, store

        self.with_remote()
        self.make_check(exit_code=1)
        self.cli("local")
        push = ["git", "push", "origin", "main"]
        refused = subprocess.run(push, capture_output=True, text=True, cwd=str(self.repo), timeout=180)
        store.write_json(store.tier_b(self.ctx(), config.PROFILE_FILE), {"profile": "lite"})

        pushed = subprocess.run(push, capture_output=True, text=True, cwd=str(self.repo), timeout=180)

        self.assertNotEqual(0, refused.returncode, "under full a red check let the push through")
        self.assertIn("red", refused.stdout + refused.stderr)
        self.assertEqual(0, pushed.returncode, pushed.stderr)
        self.assertNotIn("red", pushed.stdout + pushed.stderr)

    def test_a_hook_it_displaced_still_reads_what_git_hands_over(self):
        """The refs are read once and handed on: a hook that refuses a push to main by them
        must still see them."""
        from vibecode_bestway import ci

        self.with_remote()
        self.make_check(exit_code=0)
        hooks = ci.hooks_dir(self.ctx())
        hooks.mkdir(parents=True, exist_ok=True)
        (hooks / "pre-push").write_text(
            "#!/bin/sh\nwhile read -r local sha remote rsha; do\n"
            "  case \"$remote\" in refs/heads/main) echo NO-PUSH-TO-MAIN >&2; exit 1 ;; esac\n"
            "done\nexit 0\n")
        (hooks / "pre-push").chmod(0o755)
        self.cli("local")

        proc = subprocess.run(["git", "push", "origin", "main"],
                              capture_output=True, text=True, cwd=str(self.repo), timeout=180)

        self.assertNotEqual(0, proc.returncode)
        self.assertIn("NO-PUSH-TO-MAIN", proc.stderr)

    def test_no_verify_is_the_deliberate_bypass(self):
        """Escapable on purpose — an inescapable gate is one that gets uninstalled."""
        self.with_remote()
        self.make_check(exit_code=1)
        self.cli("local")
        proc = subprocess.run(
            ["git", "push", "--no-verify", "origin", "main"],
            capture_output=True, text=True, cwd=str(self.repo), timeout=180,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


class TestInstallIsSafe(CICase):
    def test_it_is_idempotent(self):
        from vibecode_bestway import ci

        first, _ = ci.install(self.ctx())
        second, note = ci.install(self.ctx())
        self.assertTrue(first)
        self.assertFalse(second, "a second install rewrote the hook")
        self.assertIn("already", note)

    def test_it_never_silently_destroys_another_tool_s_hook(self):
        from vibecode_bestway import ci

        path = ci.hook_path(self.ctx())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\necho someone-elses-hook\n")

        _, note = ci.install(self.ctx())
        displaced = path.parent / ci.DISPLACED_NAME
        self.assertTrue(displaced.exists(), "the previous hook was destroyed")
        self.assertIn("someone-elses-hook", displaced.read_text())
        self.assertIn("runs FIRST", note, "the founder was not told their hook moved")

        ci.remove(self.ctx())
        self.assertIn("someone-elses-hook", path.read_text(), "the previous hook was not restored")

    def test_the_displaced_hook_still_runs(self):
        """Moving a hook aside without running it switches off a check, silently.

        That is the exact failure this project exists to prevent, committed by the thing
        that prevents it — and it would have shipped as "backed up", which sounds safe.
        """
        from vibecode_bestway import ci

        path = ci.hook_path(self.ctx())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\necho THEIR-CHECK-RAN\nexit 0\n")
        path.chmod(0o755)
        ci.install(self.ctx())

        proc = subprocess.run(
            ["sh", str(path)], cwd=str(self.repo), capture_output=True, text=True, timeout=60,
        )
        self.assertIn("THEIR-CHECK-RAN", proc.stdout)

    def test_a_refusal_from_the_displaced_hook_is_still_a_refusal(self):
        from vibecode_bestway import ci

        path = ci.hook_path(self.ctx())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\necho nope >&2\nexit 3\n")
        path.chmod(0o755)
        ci.install(self.ctx())

        proc = subprocess.run(
            ["sh", str(path)], cwd=str(self.repo), capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 3, "the displaced hook's refusal was swallowed")

    def test_it_does_not_write_through_a_symlink(self):
        """husky and lefthook both symlink the hook at a script in the working tree.

        `Path.exists()` follows symlinks and `write_text` writes through them, so the
        hook body landed inside the founder's own tracked source file. `git status`
        showed their script modified, and the undo could not put it back because it
        restored a hook, not the file.
        """
        from vibecode_bestway import ci

        target = self.repo / "scripts" / "prepush.sh"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("#!/bin/sh\necho MY-OWN-CHECK\n")
        target.chmod(0o755)

        path = ci.hook_path(self.ctx())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)

        ci.install(self.ctx())
        self.assertEqual(
            target.read_text(), "#!/bin/sh\necho MY-OWN-CHECK\n",
            "the hook body was written through the symlink into tracked source",
        )

        ci.remove(self.ctx())
        self.assertTrue(path.is_symlink(), "the symlink was not put back as a symlink")
        self.assertEqual(path.resolve(), target.resolve())

    def test_removal_reports_that_nothing_checks_pushes(self):
        from vibecode_bestway import ci

        ci.install(self.ctx())
        changed, note = ci.remove(self.ctx())
        self.assertTrue(changed)
        self.assertFalse(ci.installed(self.ctx()))
        self.assertIn("Nothing checks", note)

    def test_it_honours_core_hookspath(self):
        """A repo that configured its own hooks directory gets the hook there, or nowhere."""
        from vibecode_bestway import ci

        (self.repo / "githooks").mkdir()
        git(["config", "core.hooksPath", "githooks"], self.repo)
        ci.install(self.ctx())
        self.assertTrue((self.repo / "githooks" / ci.HOOK_NAME).exists())
        self.assertTrue(ci.installed(self.ctx()))

    def test_the_hook_is_executable(self):
        """git silently ignores a hook without the bit, which looks exactly like passing."""
        from vibecode_bestway import ci

        ci.install(self.ctx())
        self.assertTrue(ci.hook_path(self.ctx()).stat().st_mode & 0o111)


class TestLocalIsTheDefault(CICase):
    """An opt-in check nobody opted into is the same as no check."""

    def test_setup_installs_it(self):
        from vibecode_bestway import ci

        self.run_hook("setup", {"session_id": "s1", "hook_event_name": "Setup"})
        self.assertTrue(ci.installed(self.ctx()), "setup left pushes unchecked")

    def test_init_installs_it(self):
        from vibecode_bestway import ci

        subprocess.run(
            [sys.executable, str(BIN / "vbw"), "init"],
            capture_output=True, text=True, cwd=str(self.repo), timeout=180,
        )
        self.assertTrue(ci.installed(self.ctx()))

    def test_status_says_what_runs_where(self):
        proc = subprocess.run(
            [sys.executable, str(BIN / "vbw"), "status"],
            capture_output=True, text=True, cwd=str(self.repo), timeout=180,
        )
        self.assertIn("CHECKS", proc.stdout)
        self.assertIn("pre-push", proc.stdout)


class TestOffSticksThroughInitAndSetup(CICase):
    """The README says the removal sticks. `vbw init` and the Setup hook both called
    `install`, which clears the opt-out because asking for the hook by name is consent —
    so `vbw-ci off` followed by `init --force` printed "checks now run before every
    push" and the gate the founder had switched off was back.
    """

    def test_init_leaves_a_switched_off_gate_off(self):
        from vibecode_bestway import ci

        ci.remove(self.ctx())
        for args in (["init"], ["init", "--force"]):
            with self.subTest(args=args):
                said = subprocess.run([sys.executable, str(BIN / "vbw"), *args],
                                      capture_output=True, text=True, cwd=str(self.repo),
                                      timeout=180).stdout
                self.assertFalse(ci.installed(self.ctx()), "init re-armed a gate switched off")
                self.assertIn("stays off", said)
        self.assertTrue(ci.declined(self.ctx()))

    def test_setup_leaves_it_off_too(self):
        from vibecode_bestway import ci

        ci.remove(self.ctx())
        self.run_hook("setup", {"session_id": "s1", "hook_event_name": "Setup"})
        self.assertFalse(ci.installed(self.ctx()), "setup re-armed a gate switched off")


class TestHostedCICostsNothingUntilAskedFor(CICase):
    def workflow(self, gated: bool) -> None:
        path = self.repo / ".github" / "workflows" / "check.yml"
        path.parent.mkdir(parents=True, exist_ok=True)
        guard = "    if: vars.VIBECODE_BESTWAY_CI == 'on'\n" if gated else ""
        path.write_text(f"name: check\non:\n  push:\njobs:\n  check:\n{guard}    runs-on: ubuntu-latest\n")

    def test_a_gated_workflow_is_reported_as_opt_in(self):
        from vibecode_bestway import ci

        self.workflow(gated=True)
        self.assertEqual(ci.workflow_state(self.ctx()), "gated")
        self.assertTrue(any("gated" in line for line in ci.status_lines(self.ctx())))

    def test_off_anywhere_but_github_is_refused_rather_than_ignored(self):
        """`vbw-ci local --off` installed the hook: the flag belongs to `github`, and
        with any other command it was dropped without a word."""
        from vibecode_bestway import ci

        proc = self.cli("local", "--off")
        self.assertNotEqual(0, proc.returncode)
        self.assertFalse(ci.installed(self.ctx()), "asked with --off, it installed the hook")
        self.assertIn("vbw-ci off", proc.stderr)

    @unittest.skipIf(os.name == "nt", "a hung stub is no test there: the timeout kills cmd.exe, "
                     "and run() then waits on the pipes its sh still holds")
    def test_a_gh_that_never_answers_is_unknown_and_not_a_traceback(self):
        """`vbw status` waited a minute on a hung `gh`, then printed a TimeoutExpired
        traceback and nothing else. What it cannot find out, it says it cannot."""
        from vibecode_bestway import ci

        self.workflow(gated=True)
        stub = self.repo.parent / "hung-gh"
        stub.mkdir()
        stub_program(stub, "gh", "#!/bin/sh\nexec sleep 600\n")
        path = {"PATH": f"{stub}{os.pathsep}{os.environ.get('PATH', '')}"}
        with mock.patch.dict(os.environ, path), \
                mock.patch.object(ci, "_GH_LOOK_SECONDS", 1, create=True), \
                mock.patch.object(ci, "_GH_SET_SECONDS", 1, create=True):
            lines = "\n".join(ci.status_lines(self.ctx()))
            switched, note = ci.set_hosted(self.ctx(), on=True)
        self.assertIn("currently unknown", lines)
        self.assertFalse(switched)
        self.assertIn(f"gh variable set {ci.CI_VARIABLE} --body on", note)

    def test_an_ungated_workflow_is_called_out_as_spending_minutes(self):
        from vibecode_bestway import ci

        self.workflow(gated=False)
        self.assertEqual(ci.workflow_state(self.ctx()), "always")
        self.assertTrue(any("UNGATED" in line for line in ci.status_lines(self.ctx())))

    def test_enabling_without_gh_explains_the_manual_route(self):
        from vibecode_bestway import ci

        self.workflow(gated=True)
        ok, note = ci.set_hosted(self.ctx(), on=True)
        # gh may or may not exist on the machine running these tests; both paths must be
        # honest rather than silently claiming success.
        if ok:
            self.assertIn("hosted CI is now on", note)
        else:
            self.assertTrue("gh variable set" in note or "gh refused" in note, note)

    def test_it_refuses_when_there_is_no_workflow(self):
        from vibecode_bestway import ci

        ok, note = ci.set_hosted(self.ctx(), on=True)
        self.assertFalse(ok)
        self.assertIn("no .github/workflows", note)


class TestTheShippedWorkflowIsOptIn(unittest.TestCase):
    """This repository's own CI must not spend minutes on every push either."""

    def test_the_check_job_is_gated(self):
        from vibecode_bestway import ci

        text = (REPO_ROOT / ci.WORKFLOW).read_text(encoding="utf-8")
        self.assertIn(f"vars.{ci.CI_VARIABLE} == 'on'", text)

    def test_its_token_can_read_and_nothing_else(self):
        """No `permissions:` block meant whatever the repository's default grants, which
        can be write access to everything, for a job that only reads the code."""
        import re

        text = (REPO_ROOT / ".github" / "workflows" / "check.yml").read_text(encoding="utf-8")
        self.assertRegex(text, re.compile(r"^permissions:\n  contents: read\n(?!  )", re.M))

    def test_a_pull_request_is_checked_once(self):
        """`push` to every branch AND `pull_request` both fired for a branch with a pull
        request open: two runs of the same commit on every push to it."""
        import re

        text = (REPO_ROOT / ".github" / "workflows" / "check.yml").read_text(encoding="utf-8")
        self.assertRegex(text, re.compile(r"^  pull_request:", re.M))
        self.assertRegex(text, re.compile(r"^  push:\n    branches: \[main\]\n", re.M))

    def test_the_workflow_runs_the_same_gates_as_the_hook(self):
        """Two check surfaces that disagree is worse than one."""
        text = (REPO_ROOT / ".github" / "workflows" / "check.yml").read_text(encoding="utf-8")
        for target in ("make lint", "make docs", "make slop", "make test", "make doctor"):
            self.assertIn(target, text, f"hosted CI does not run `{target}`")

    def test_ci_installs_nothing_the_plugin_could_import(self):
        """Narrowed from "installs nothing at all", and the narrowing is load-bearing.

        The original reason was "the stdlib-only constraint is void if CI quietly
        pip-installs the difference", and that is not how the constraint is enforced.
        `tools/check_stdlib_only.py` reads the source, so it refuses `import requests` in
        `plugin/` whether or not requests is installed — verified by adding one and
        watching it fail with both requests and pytest present in the environment. This
        assertion was belt to that braces, and the belt was the wrong size: it also
        forbade the one install the suite genuinely needs.

        Three tests build a throwaway Python project and require the gate to actually
        execute pytest over it. A bare runner has none, the gate correctly declines, and
        those three fail — which is what happened the first time anything ran `make check`
        on a clean machine. So exactly one install is permitted, it is named here, and the
        plugin may not import it. Each job makes it once: the Windows job too. pytest-xdist
        rides in the same install since `pytest.ini` runs `-n 4` (card 0071).
        """
        import re

        text = (REPO_ROOT / ".github" / "workflows" / "check.yml").read_text(encoding="utf-8")
        installs = {line.strip() for line in re.findall(r"pip install.*", text)}
        self.assertEqual({"pip install --quiet --disable-pip-version-check pytest pytest-xdist"}, installs,
                         f"unexpected install step(s): {installs}")

        offenders = [
            path.name
            for path in (REPO_ROOT / "plugin" / "lib" / "vibecode_bestway").glob("*.py")
            if re.search(r"^\s*(import|from)\s+(pytest|xdist)\b", path.read_text(encoding="utf-8"), re.M)
        ]
        self.assertEqual(offenders, [], "the plugin imports what CI installs")


class TestTheHookRunsTheProjectsOwnSuite(CICase):
    """`make check` or the doctor was the whole ladder, and the doctor tests the PLUGIN.

    A Node or Go project with no Makefile therefore had its push "checked" by a run that
    never touched a line of its code, while the founder reasonably believed a pre-push
    gate was guarding it. `detect_test_command` already knew the right answer and nothing
    asked it.
    """

    def test_a_node_project_gets_npm_test(self):
        from vibecode_bestway import ci

        self.write("package.json", '{"name":"x","scripts":{"test":"vitest run"}}')
        ci.install(self.ctx())
        body = ci.hook_path(self.ctx()).read_text()
        self.assertIn("npm", body)
        self.assertIn("_runner=npm", body, "the tier must not fail when npm is absent")

    def test_a_vanished_runner_refuses_the_push(self):
        """The one fail-open path left in the ladder, and the worst one.

        A runner detected at install time and missing at push time used to fall past
        this tier, past `vbw-ci` (not on a marketplace user's shell PATH), past
        `vbw-doctor` (same), and out through `exit 0` — so a project that HAS a
        suite pushed with nothing run, reported as checked. Refuse instead: a gate that
        cannot verify must not pretend it did.
        """
        import os
        import shutil

        from vibecode_bestway import ci

        self.write("package.json", '{"name":"x","scripts":{"test":"vitest run"}}')
        ci.install(self.ctx())

        # A PATH with just enough to reach the tier — and no npm.
        stub = self.repo.parent / "stubbin"
        stub.mkdir(exist_ok=True)
        for tool in ("sh", "dirname", "grep"):
            found = shutil.which(tool)
            self.assertIsNotNone(found, f"the fixture needs {tool}")
            (stub / tool).symlink_to(found)

        proc = subprocess.run(
            ["sh", str(ci.hook_path(self.ctx()))], stdin=subprocess.DEVNULL,
            cwd=str(self.repo), capture_output=True, text=True, timeout=60,
            env={**os.environ, "PATH": str(stub)},
        )
        self.assertEqual(proc.returncode, 1, f"the push was allowed: {proc.stdout}{proc.stderr}")
        self.assertIn("never happened", proc.stderr)
        self.assertIn("--no-verify", proc.stderr, "refusing without naming the escape hatch")

    def test_a_project_with_no_runner_still_allows_the_push(self):
        """The other side of the same coin: nothing to run is a true statement.

        Refusing every push in a repository that has no suite yet would get the hook
        deleted within a day, and rightly — there is no check being skipped.
        """
        from vibecode_bestway import ci

        ci.install(self.ctx())
        body = ci.hook_path(self.ctx()).read_text()
        self.assertNotIn("Refusing the push", body)
        self.assertIn("exit 0", body)

    def test_the_doctor_is_still_the_last_resort(self):
        """A repository with no runner at all still gets its gates proven."""
        from vibecode_bestway import ci

        ci.install(self.ctx())
        body = ci.hook_path(self.ctx()).read_text()
        self.assertIn("vbw-doctor", body)

    def test_an_undetectable_runner_leaves_a_valid_script(self):
        from vibecode_bestway import ci

        ci.install(self.ctx())
        body = ci.hook_path(self.ctx()).read_text()
        self.assertNotIn("__TEST_COMMAND__", body, "the placeholder shipped unrendered")
        proc = subprocess.run(["sh", "-n", str(ci.hook_path(self.ctx()))],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_the_command_is_quoted(self):
        """A path with a space in it must not split into two arguments."""
        from vibecode_bestway import ci

        self.assertNotIn("__TEST_COMMAND__", ci.hook_body(self.ctx()))


class TestTheStatusLineIsTrue(CICase):
    """`hosted CI: no workflow in this repository` was a claim about the repository.

    It was computed from a test for one file — ours. A repository with four workflows of
    its own was told it had none, one line under `stage: … CI config present`, so two
    lines of the same output contradicted each other and the wrong one sounded certain.
    """

    def test_a_repository_with_its_own_workflows_is_not_told_it_has_none(self):
        from vibecode_bestway import ci

        self.write(".github/workflows/deploy.yml", "on: push\njobs: {}\n")
        self.write(".github/workflows/lint.yaml", "on: push\njobs: {}\n")
        lines = "\n".join(ci.status_lines(self.ctx()))
        self.assertNotIn("no workflow in this repository", lines)
        self.assertIn("2 workflow(s) of your own", lines)

    def test_a_repository_with_none_is_still_told_so(self):
        from vibecode_bestway import ci

        self.assertIn("no workflow in this repository", "\n".join(ci.status_lines(self.ctx())))

    def test_our_own_workflow_is_not_counted_as_a_foreign_one(self):
        from vibecode_bestway import ci

        self.write(ci.WORKFLOW, f"on: push\n# {ci.CI_VARIABLE}\n")
        lines = "\n".join(ci.status_lines(self.ctx()))
        self.assertIn("gated on", lines)
        self.assertNotIn("of your own", lines)

    def test_no_line_offers_a_workflow_nothing_writes(self):
        """`vbw-ci github` switches a gated workflow on and writes none. Status and
        setup both said it "adds one", and it refused with "no .github/workflows/check.yml"."""
        from vibecode_bestway import ci

        self.write(".github/workflows/deploy.yml", "on: push\njobs: {}\n")
        self.assertNotIn("vbw-ci github", "\n".join(ci.status_lines(self.ctx())))
        said = self.run_hook("setup", {"session_id": "s1", "hook_event_name": "Setup"}).stdout
        self.assertIn("before every push", said)
        self.assertNotIn("vbw-ci github", said)

    def test_setup_names_it_where_there_is_a_gated_run_to_switch(self):
        from vibecode_bestway import ci

        self.write(ci.WORKFLOW, f"on: push\n# {ci.CI_VARIABLE}\n")
        said = self.run_hook("setup", {"session_id": "s1", "hook_event_name": "Setup"}).stdout
        self.assertIn("`vbw-ci github` switches the hosted run on", said)


class TestLookingDoesNotWrite(CICase):
    """A command named `status` was creating a file and leaving it untracked."""

    def test_status_leaves_the_working_tree_clean(self):
        import subprocess
        import sys

        from helpers import BIN

        proc = subprocess.run(
            [sys.executable, str(BIN / "vbw"), "status"],
            capture_output=True, text=True, cwd=str(self.repo), timeout=180,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            "", git(["status", "--porcelain"], self.repo).strip(),
            "`status` mutated the repository it was asked to report on",
        )

    def test_a_session_start_leaves_a_new_repository_clean_too(self):
        """`status` was fixed and the gates were not, so the file came back anyway.

        Reported from a real install: `git status` in a repository that had done nothing
        but start a session came back with `?? .claude/vibecode-bestway/stage/`. The
        floor marker records a stage nothing can regress below, so it was pure residue.
        """
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        self.assertEqual(
            "", git(["status", "--porcelain", "--untracked-files=all"], self.repo).strip(),
            "a session start dirtied the working tree",
        )


class TestTheGateArmsItself(CICase):
    """`✓ enabled` and no hook guarding any push was the default install.

    `Setup` fires on `--init`, so the hook reached repositories that were created through
    the plugin and no others. Every founder who did the documented thing — install into
    the repository they already had — got gates that fire in-session and a push path with
    nothing on it at all.
    """

    def test_a_session_start_arms_an_unguarded_repository(self):
        from vibecode_bestway import ci

        self.assertFalse(ci.installed(self.ctx()))
        armed, _ = ci.ensure(self.ctx())
        self.assertTrue(armed)
        self.assertTrue(ci.installed(self.ctx()))

    def test_arming_twice_changes_nothing(self):
        """Eight sessions start at once; seven of them must be no-ops."""
        from vibecode_bestway import ci

        ci.ensure(self.ctx())
        before = ci.hook_path(self.ctx()).read_text()
        armed, _ = ci.ensure(self.ctx())
        self.assertFalse(armed)
        self.assertEqual(before, ci.hook_path(self.ctx()).read_text())

    def test_off_stays_off(self):
        """A tool that re-arms what its owner just switched off is arguing with them."""
        from vibecode_bestway import ci

        ci.ensure(self.ctx())
        ci.remove(self.ctx())
        self.assertTrue(ci.declined(self.ctx()))

        armed, _ = ci.ensure(self.ctx())
        self.assertFalse(armed, "the opt-out was overridden by the next session start")
        self.assertFalse(ci.installed(self.ctx()))

    def test_asking_for_it_back_works(self):
        """Otherwise `ci on` appears to work and the next session start undoes it."""
        from vibecode_bestway import ci

        ci.remove(self.ctx())
        ci.install(self.ctx())
        self.assertFalse(ci.declined(self.ctx()))

        ci.remove(self.ctx())
        ci.install(self.ctx())
        armed, _ = ci.ensure(self.ctx())
        self.assertFalse(armed)
        self.assertTrue(ci.installed(self.ctx()), "the hook did not survive")

    def test_the_real_session_start_gate_arms_it(self):
        """The unit above proves `ensure`; this proves the gate actually calls it.

        Verified against the shipped plugin before this existed: install into an
        existing repository, start a session, and `.git/hooks/pre-push` was still absent.
        """
        from vibecode_bestway import ci

        self.write("tests/test_x.py", "def test_x():\n    assert True\n")
        proc = self.run_hook(
            "session-start", {"session_id": "s1", "hook_event_name": "SessionStart"}
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(ci.installed(self.ctx()), "a session started and left the push path open")
        self.assertIn("before every push", self.housekeeping())

    def test_the_line_names_the_command_it_is_promising(self):
        """"Checks now run" is not checkable, and the founder cannot tell which checks."""
        self.write("tests/test_x.py", "def test_x():\n    assert True\n")
        proc = self.run_hook(
            "session-start", {"session_id": "s1", "hook_event_name": "SessionStart"}
        )
        self.assertIn("pytest", self.housekeeping())

    def test_a_make_check_target_is_named_ahead_of_the_runner(self):
        self.write("Makefile", "check:\n\t@echo ok\n")
        self.write("tests/test_x.py", "def test_x():\n    assert True\n")
        proc = self.run_hook(
            "session-start", {"session_id": "s1", "hook_event_name": "SessionStart"}
        )
        self.assertIn("make check", self.housekeeping())
        self.assertNotIn("pytest", self.housekeeping())

    def test_it_does_not_promise_a_check_that_will_not_run(self):
        """The board said "checks now run before every push" in every repository.

        Including one with no `make check` target and no detectable runner, where the
        hook reaches `vbw-ci` by name, does not find it on a marketplace user's
        PATH, and exits 0. A promise larger than the fact is the exact failure this
        project is written against, and it was this project making it.
        """
        proc = self.run_hook(
            "session-start", {"session_id": "s1", "hook_event_name": "SessionStart"}
        )
        self.assertNotIn("before every push", self.housekeeping())
        self.assertIn("refuse nothing", self.housekeeping())

    def test_the_session_start_gate_honours_the_optout(self):
        from vibecode_bestway import ci

        ci.remove(self.ctx())
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        self.assertFalse(ci.installed(self.ctx()))

    def test_the_second_session_says_nothing(self):
        """The always-on context budget is 400 tokens; this line is not always-on."""
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        second = self.run_hook(
            "session-start", {"session_id": "s2", "hook_event_name": "SessionStart"}
        )
        self.assertNotIn("before every push", second.stdout)

    def age_the_hook(self) -> None:
        """Restamp the installed hook as if an older plugin had written it."""
        from vibecode_bestway import __version__, ci

        path = ci.hook_path(self.ctx())
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                f"{ci.STAMP} {__version__}", f"{ci.STAMP} 0.9.0"),
            encoding="utf-8",
        )

    def test_an_older_hook_is_updated_by_the_new_plugin(self):
        """The hook was written once and then never again, so every fix to it reached new
        repositories only. v1.0.0 shipped a serious one — an `exit 0` where a project WITH
        a suite pushed with nothing run — and anyone already using the plugin kept the
        buggy hook forever, with no way to know. Updating the plugin has to update what
        the plugin installed.
        """
        from vibecode_bestway import __version__, ci

        ci.ensure(self.ctx())
        self.age_the_hook()
        self.assertEqual(ci.stamped_version(self.ctx()), "0.9.0")

        changed, note = ci.ensure(self.ctx())
        self.assertTrue(changed)
        self.assertEqual(note, "refreshed")
        self.assertEqual(ci.stamped_version(self.ctx()), __version__)

    def test_a_current_hook_is_left_alone(self):
        """Rewriting it every session start would churn a file the founder may have read."""
        from vibecode_bestway import ci

        ci.ensure(self.ctx())
        before = ci.hook_path(self.ctx()).read_text(encoding="utf-8")
        self.assertEqual(ci.ensure(self.ctx()), (False, ""))
        self.assertEqual(ci.hook_path(self.ctx()).read_text(encoding="utf-8"), before)

    def test_refreshing_does_not_eat_the_hook_it_displaced(self):
        """`install()` moves whatever is at this path aside and chains it. Reusing that
        path on a refresh would move OUR hook onto the founder's husky script — the one
        thing this module has always refused to do."""
        from vibecode_bestway import __version__, ci

        theirs = ci.hooks_dir(self.ctx())
        theirs.mkdir(parents=True, exist_ok=True)
        (theirs / "pre-push").write_text("#!/bin/sh\necho theirs\n", encoding="utf-8")
        ci.ensure(self.ctx())

        displaced = theirs / ci.DISPLACED_NAME
        self.assertIn("echo theirs", displaced.read_text(encoding="utf-8"))

        self.age_the_hook()
        ci.ensure(self.ctx())
        self.assertIn("echo theirs", displaced.read_text(encoding="utf-8"))

    def test_an_optout_still_beats_a_refresh(self):
        from vibecode_bestway import ci

        ci.ensure(self.ctx())
        ci.remove(self.ctx())
        self.assertEqual(ci.ensure(self.ctx())[0], False)
        self.assertFalse(ci.installed(self.ctx()))

    def test_the_optout_is_not_committed(self):
        """One machine's opt-out must not travel to every checkout of the branch."""
        from vibecode_bestway import ci

        ci.remove(self.ctx())
        self.assertEqual("", git(["status", "--porcelain"], self.repo).strip())


if __name__ == "__main__":
    unittest.main()


class TestALanguageIsNotADirectoryName(CICase):
    """`python3 -m pytest -q` was baked into a Ruby project's push hook.

    The fallback asked whether a directory named `test` or `tests` existed and concluded
    Python. Jekyll, gson and guzzle each have one and none of them is Python. pytest exits
    5 for "no tests ran", so the hook refused every push out of that repository —
    permanently, over a command naming no file in it.

    Found by cloning eleven real repositories, installing into each, and pushing.
    """

    def test_a_ruby_layout_is_not_read_as_python(self):
        from vibecode_bestway.config import detect_test_command

        self.write("Gemfile", "source 'https://rubygems.org'\n")
        self.write("Rakefile", "task :test\n")
        self.write("test/helper.rb", "require 'minitest'\n")
        self.write("lib/thing.rb", "class Thing; end\n")
        self.assertEqual([], detect_test_command(self.repo))

    def test_a_java_layout_is_not_read_as_python(self):
        from vibecode_bestway.config import detect_test_command

        self.write("src/test/java/AppTest.java", "class AppTest {}\n")
        self.assertEqual([], detect_test_command(self.repo))

    def test_python_tests_are_still_found_where_they_live(self):
        """The fallback must keep working for the projects it was written for."""
        from vibecode_bestway.config import detect_test_command

        self.write("tests/test_thing.py", "def test_x():\n    assert True\n")
        self.assertEqual(["python3", "-m", "pytest", "-q"], detect_test_command(self.repo))

    def test_a_nested_python_layout_is_found_too(self):
        from vibecode_bestway.config import detect_test_command

        self.write("tests/unit/test_deep.py", "def test_x():\n    assert True\n")
        self.assertEqual(["python3", "-m", "pytest", "-q"], detect_test_command(self.repo))

    def test_a_ruby_project_can_still_push(self):
        """The consequence, end to end: the hook must not refuse what it cannot check."""
        import subprocess

        from vibecode_bestway import ci

        self.write("Gemfile", "source 'https://rubygems.org'\n")
        self.write("test/helper.rb", "require 'minitest'\n")
        self.commit()
        ci.install(self.ctx())

        # WITH the plugin on PATH, which is where a marketplace install puts it. This
        # assertion used to hold only for someone who does not use this plugin: the hook
        # fell through to a `vbw-doctor` tier that resolved whenever `bin/` was on
        # PATH, so "nothing to run" was never reached and CI was green for the same
        # reason the founder's machine was red. Reported as issue #30.
        import os

        env = dict(os.environ, PATH=f"{BIN}{os.pathsep}{os.environ.get('PATH', '')}")
        proc = subprocess.run(
            ["sh", str(ci.hook_path(self.ctx()))], stdin=subprocess.DEVNULL,
            cwd=str(self.repo), capture_output=True, text=True, timeout=120, env=env,
        )
        self.assertEqual(0, proc.returncode, f"a Ruby project could not push: {proc.stderr}")
        self.assertIn("nothing to run", proc.stderr)

    def test_the_push_gate_never_runs_this_plugins_own_doctor(self):
        """Proving THIS PLUGIN's gates fire says nothing about the code being pushed.

        A doctor failure caused by the environment rejected a push of healthy code, ~40s
        of self-test ran in place of the repository's own checks, and in this repository
        it closed a loop: vibecode-bestway refused to let vibecode-bestway be pushed
        from a session.
        """
        from vibecode_bestway import ci

        # Executable lines only. The comment explaining the removal names the command, and
        # a test that cannot tell a comment from a call would forbid saying why.
        runnable = [
            line for line in ci.hook_body(self.ctx()).splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        self.assertNotIn("vbw-doctor", "\n".join(runnable))


class TestAPrePushRunIsEvidence(RepoCase):
    """Issue #83. The plugin runs the project's checks on every push, sees the exit code,
    and threw the observation away — `record_green` was reachable only from the Stop gate,
    which writes for the branch of the tree the SESSION occupies.

    So the session that merges, which stands in the main checkout by this plugin's own
    design, was asked for evidence only a session inside the branch's worktree could ever
    create. Two thousand passing tests, run twice in the right tree and once by this very
    hook, counted for nothing.
    """

    def fires(self, makefile: str) -> tuple:
        """Install the hook against a given Makefile and run it as git would."""
        from vibecode_bestway import ci, evidence

        ctx = self.ctx()
        self.write("Makefile", makefile)
        self.commit("a project with checks of its own")
        ci.ensure(ctx)
        self.assertIsNone(evidence.last_green(ctx), "green before anything ran")
        proc = subprocess.run(
            [str(ci.hook_path(ctx))], cwd=str(self.repo),
            capture_output=True, text=True, timeout=180,
        )
        return proc, evidence.last_green(self.ctx())

    def test_every_tier_that_can_run_a_suite_records_it(self):
        """One test per TIER, not per fix.

        #84 added recording to the two literal tiers of the template and missed the one
        generated at install time — which is the tier that fires for a project with a
        detected runner and no `check:` target, i.e. most of them. It still ended in
        `exec`, so the shell was replaced and the recording line could not exist. The
        coverage written for #84 exercised the `make check` tier, which already worked
        (#87). Enumerated here so a new tier cannot be added without one.
        """
        for makefile, tier in (
            ("check:\n\t@true\n", "check target"),
            ("test:\n\t@true\n", "detected runner, no check target"),
        ):
            with self.subTest(tier=tier):
                proc, observed = self.fires(makefile)
                self.assertEqual(0, proc.returncode, proc.stderr)
                self.assertIsNotNone(observed, f"{tier}: the suite ran and nothing was recorded")
                self.assertEqual(self.ctx().branch, observed.get("branch"))
                (self.repo / "Makefile").unlink()
                from vibecode_bestway import ci, store

                hostos.remove_tree(store.tier_b(self.ctx(), "green"), ignore_errors=False)
                ci.hook_path(self.ctx()).unlink(missing_ok=True)

    def test_the_hook_records_the_run_it_just_watched_pass(self):
        from vibecode_bestway import ci, evidence

        ctx = self.ctx()
        self.write("Makefile", "check:\n\t@true\n")
        self.commit("a project with checks of its own")
        ci.ensure(ctx)
        self.assertIsNone(evidence.last_green(ctx), "green before anything ran")

        hook = ci.hook_path(ctx)
        proc = subprocess.run(
            [str(hook)], cwd=str(self.repo), capture_output=True, text=True, timeout=180,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        observed = evidence.last_green(ctx)
        self.assertIsNotNone(observed, "the hook ran the suite and recorded nothing")
        self.assertEqual(self.ctx().branch, observed.get("branch"))

    def test_a_failing_run_records_nothing_green(self):
        """The green recorder sits after the exit-code check, not beside it.

        The run itself IS recorded since #198 — see `TestAFailingPrePushRunIsStillARun`.
        What must never appear is a green.
        """
        from vibecode_bestway import ci, evidence

        ctx = self.ctx()
        self.write("Makefile", "check:\n\t@exit 1\n")
        self.commit("a project whose checks fail")
        ci.ensure(ctx)

        proc = subprocess.run(
            [str(ci.hook_path(ctx))], cwd=str(self.repo), capture_output=True, text=True, timeout=180,
        )
        self.assertNotEqual(0, proc.returncode)
        self.assertIsNone(evidence.last_green(ctx), "a red run was recorded as green")


class TestAFailingPrePushRunIsStillARun(RepoCase):
    """Issue #198. The hook ran the full backend suite — 3436 passed, 1 failed, fourteen
    minutes — refused the push, and threw the observation away. Three surfaces then said
    "no test run has ever been observed on this branch", and the Stop gate re-ran the same
    suite to rediscover what the hook had just watched.

    Recorded as a FACT, never as a blocker, and that distinction is the design. The red
    ledger holds a merge until THE SAME COMMAND passes, and the hook's command is
    routinely not the gate's — the hook runs the project's `make test`, the gate drives
    `pytest` directly when it can. A failure banked there could be cleared by neither, and
    the founder's own workflow (a `--no-verify` push) removes the one later hook run that
    might have. A blocker nothing can clear is worse than the wrong sentence it replaced.
    """

    def ran(self, makefile: str):
        """A fresh hook against a given Makefile, run as git would run it.

        Cleared BEFORE each run rather than after: cleaning up afterwards is skipped the
        moment an assertion fails, and the next case then exercised the previous case's
        hook — which is how this fixture first reported a bug the code did not have.
        """
        from vibecode_bestway import ci, evidence, store

        self.reset_hook()
        ctx = self.ctx()
        self.write("Makefile", makefile)
        self.commit("a project with checks of its own")
        ci.ensure(ctx)
        proc = subprocess.run(
            [str(ci.hook_path(ctx))], cwd=str(self.repo),
            capture_output=True, text=True, timeout=180,
        )
        return proc, evidence.last_run(self.ctx())

    def reset_hook(self) -> None:
        from vibecode_bestway import ci, evidence, store

        (self.repo / "Makefile").unlink(missing_ok=True)
        for folder in ("green", evidence.RUN_FILE):
            hostos.remove_tree(store.tier_b(self.ctx(), folder))
        ci.hook_path(self.ctx()).unlink(missing_ok=True)

    def test_the_push_is_still_refused(self):
        """The status is captured off the command, never read back after an `if`.

        A condition that fails with no `else` leaves `$?` at 0, so the first version of
        this recorded the failure and then exited 0 — every push a red suite should have
        stopped would have sailed through, silently, on every tier.
        """
        for makefile, tier in (
            ("check:\n\t@exit 3\n", "check target"),
            ("test:\n\t@exit 3\n", "detected runner, no check target"),
        ):
            with self.subTest(tier=tier):
                proc, _ = self.ran(makefile)
                self.assertNotEqual(0, proc.returncode,
                                    f"{tier}: the suite failed and the push was allowed")

    def test_every_tier_records_the_failing_run(self):
        """One per TIER, for the same reason #87 enumerated them for the green half: the
        generated tier is the one most projects use and the one a fix reaches last."""
        for makefile, tier in (
            ("check:\n\t@exit 1\n", "check target"),
            ("test:\n\t@exit 1\n", "detected runner, no check target"),
        ):
            with self.subTest(tier=tier):
                _proc, seen = self.ran(makefile)
                self.assertIsNotNone(seen, f"{tier}: the suite ran and nothing was recorded")
                self.assertFalse(seen.get("passed"), f"{tier}: a failing run recorded as passed")
                self.assertEqual(self.ctx().branch, seen.get("branch"))

    def test_it_creates_no_blocker_the_gate_cannot_clear(self):
        """The wedge this design exists to avoid: a red ledger entry under the hook's
        command, which neither the gate's own run nor a `--no-verify` push can clear."""
        from vibecode_bestway import evidence

        self.ran("test:\n\t@exit 1\n")
        self.assertIsNone(evidence.red(self.ctx()),
                          "the hook banked a merge blocker keyed to its own command")

    def test_the_surfaces_say_what_was_seen_instead_of_that_nothing_was(self):
        from vibecode_bestway import delivery, evidence

        self.ran("test:\n\t@exit 1\n")
        ctx = self.ctx()

        said = evidence.unproven(ctx)
        self.assertIn("FAILED", said)
        self.assertIn("make test", said)
        self.assertNotIn("has ever been observed", said)
        self.assertIn("FAILED", delivery._test_health(ctx))
        self.assertNotIn("NEVER RUN", delivery._test_health(ctx))

    def test_a_branch_where_nothing_ran_still_says_so(self):
        """The other direction. Softening this into "the last run failed" everywhere would
        report a run that never happened, which is the defect pointing the other way."""
        from vibecode_bestway import evidence

        self.assertIn("has ever been observed", evidence.unproven(self.ctx()))

    def test_a_green_from_before_this_record_existed_still_counts_as_a_run(self):
        """The repair, and why this change needs no step in `migrate._REPAIRS`: a branch
        carrying only the older green record must not read as "never observed" the moment
        this ships."""
        from vibecode_bestway import evidence, store

        evidence.record_green(self.ctx(), ["make", "test"])
        hostos.remove_tree(store.tier_b(self.ctx(), evidence.RUN_FILE))

        seen = evidence.last_run(self.ctx())
        self.assertIsNotNone(seen, "a branch with a green record reported no run")
        self.assertTrue(seen.get("passed"))


class TestTheChecksDieWithTheHook(RepoCase):
    """Issue #198, second half. A client that kills `git push` on a timeout left the
    suite running, reparented to init: two of those held a shared test database until they
    were killed by hand, and the next push waited in that project's own queue for them.

    Measured before it was fixed, and the measurement is why the fix is what it is: a
    SIGTERM to the hook took the hook and `make` with it and left the suite ITSELF alive,
    because it is a grandchild and a signal to one process is not a signal to a tree.
    Killing `$!` would have reproduced the bug exactly; only the process group works.
    """

    def alive(self, pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True

    def test_killing_the_hook_takes_the_whole_suite_with_it(self):
        import signal
        import time

        from vibecode_bestway import ci

        marker = self.tmp / "suite.pid"
        self.write("Makefile", f"test:\n\t@sh -c 'echo $$$$ > {marker}; sleep 60'\n")
        self.commit("a project whose suite takes a while")
        ci.ensure(self.ctx())

        hook = subprocess.Popen(
            [str(ci.hook_path(self.ctx()))], cwd=str(self.repo), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(100):
                if marker.exists():
                    break
                time.sleep(0.1)
            self.assertTrue(marker.exists(), "the suite never started, so nothing was proven")
            suite = int(marker.read_text().strip())
            self.assertTrue(self.alive(suite), "precondition: the suite is running")

            hook.send_signal(signal.SIGTERM)
            hook.wait(timeout=30)
            for _ in range(100):
                if not self.alive(suite):
                    break
                time.sleep(0.1)
            self.assertFalse(
                self.alive(suite),
                "the hook died and left its suite running, holding whatever it had open",
            )
        finally:
            hook.kill()
            with contextlib.suppress(Exception):
                os.kill(int(marker.read_text().strip()), signal.SIGKILL)

    def test_a_machine_without_setsid_still_runs_its_checks(self):
        """The fallback, and the reason it exists: a hook that refuses to run the checks
        because a convenience is missing is a far worse failure than the one this
        prevents."""
        from vibecode_bestway import ci

        body = ci.hook_body()
        self.assertIn("if command -v setsid", body)
        self.assertIn('if [ -z "$_cbp_setsid" ]; then', body,
                      "no path for a machine that has no setsid")


class TestAStaleHookIsBroughtUpToDate(RepoCase):
    """Issue #85. `ensure()` has upgraded stale hooks since #33; `install()` predates that
    and short-circuited on existence — so `vbw-ci local`, the command whose whole
    purpose is running the checks locally, was the one that declined to update them.

    It matters because of what a stale hook silently does: across 1.0.x the body changed
    several times, including a release where a project WITH a suite pushed with nothing
    run. A founder running this after an upgrade believes they have the shipped gate.
    """

    def stale(self) -> None:
        from vibecode_bestway import ci

        ctx = self.ctx()
        ci.install(ctx)
        path = ci.hook_path(ctx)
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                f"{ci.STAMP} ", f"{ci.STAMP} 1.0.0 #", 1),
            encoding="utf-8",
        )

    def test_it_rewrites_a_hook_an_older_plugin_wrote(self):
        from vibecode_bestway import __version__, ci

        self.stale()
        changed, note = ci.install(self.ctx())
        self.assertTrue(changed, note)
        self.assertIn("updated", note)
        self.assertEqual(__version__, ci.stamped_version(self.ctx()))

    def test_it_says_which_versions_rather_than_only_that_a_hook_exists(self):
        """"already installed" tells the founder nothing they can act on."""
        from vibecode_bestway import ci

        ci.install(self.ctx())
        changed, note = ci.install(self.ctx())
        self.assertFalse(changed)
        self.assertIn("current", note)

    def test_it_still_refuses_to_touch_a_hook_that_is_not_ours(self):
        """The one thing this module has always refused to do."""
        from vibecode_bestway import ci

        ctx = self.ctx()
        path = ci.hook_path(ctx)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\necho husky\n", encoding="utf-8")

        ci.install(ctx)
        displaced = path.parent / ci.DISPLACED_NAME
        self.assertIn("husky", displaced.read_text(encoding="utf-8"))


class TestAModuleTheRunnerCannotImportIsAMissingRunner(CICase):
    """A stdlib-unittest project and a python3 with no pytest in it.

    A pure unittest suite works here. A mixed suite still needs pytest, and an
    unavailable runner must never be recorded as a failed test run.
    """

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_x.py", "import unittest\n\n\nclass T(unittest.TestCase):\n"
                                      "    def test_x(self):\n        self.assertTrue(True)\n")
        self.commit("a stdlib suite")
        self.with_remote()
        # A python3 that has its standard library and nothing installed beside it.
        stub = self.repo.parent / "stdlib-only"
        stub.mkdir()
        (stub / "python3").write_text(f'#!/bin/sh\nexec "{sys.executable}" -S "$@"\n')
        (stub / "python3").chmod(0o755)
        self.env = {**os.environ, "PATH": f"{stub}{os.pathsep}{os.environ.get('PATH', '')}"}

    def push(self) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "push", "origin", "main"], cwd=str(self.repo),
                              capture_output=True, text=True, timeout=180, env=self.env)

    def test_the_stdlib_suite_itself_decides_the_push(self):
        from vibecode_bestway import ci

        ci.install(self.ctx())
        passed = self.push()
        self.assertEqual(passed.returncode, 0, passed.stderr)
        self.write("tests/test_red.py", "import unittest\nclass Red(unittest.TestCase):\n"
                                        "    def test_red(self): self.fail('real stdlib failure')\n")
        self.commit("make the suite fail")
        refused = self.push()
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("real stdlib failure", refused.stderr)

    def test_destructuring_can_export_pytest_tests(self):
        self.write("shared.py", "def check(): assert False\n")
        self.assert_mixed_refused("from shared import check\ntest_a, test_b = check, check\n")

    def test_production_packages_do_not_control_test_collection(self):
        from vibecode_bestway import ci

        self.write("app/__init__.py", "class AppError(Exception): pass\n")
        self.write("src/lib/__init__.py", "class OtherError(RuntimeError): pass\n")
        self.commit("production modules with their own classes")
        ci.install(self.ctx())
        ran = subprocess.run([str(CLI), "run"], cwd=self.repo, capture_output=True,
                             text=True, env=self.env, timeout=180)
        self.assertEqual(0, ran.returncode, ran.stderr)
        self.assertIn("Ran 1 test", ran.stdout + ran.stderr)
        pushed = self.push()
        self.assertEqual(0, pushed.returncode, pushed.stderr)

    def test_fixture_in_a_test_helper_still_requires_pytest(self):
        self.assert_fixture_refused("tests/fixtures.py", "fixtures")

    def test_fixture_in_a_project_module_still_requires_pytest(self):
        self.assert_fixture_refused("shared.py", "shared")

    def assert_fixture_refused(self, path: str, module: str):
        self.write(path, "import pytest\n@pytest.fixture(autouse=True)\n"
                         "def check_db(): assert False\n")
        self.assert_mixed_refused(f"from {module} import check_db\n")

    def test_pytest_plugin_can_do_extra_work(self):
        self.write("shared.py", "import pytest\n@pytest.fixture(autouse=True)\n"
                                "def setup(): raise RuntimeError()\n")
        self.assert_mixed_refused("pytest_plugins = ['shared']\n")

    def test_mixin_without_local_test_methods_can_change_setup(self):
        self.write("shared.py", "class Checks:\n    def setup_method(self): raise RuntimeError()\n"
                                "    def test_feature(self): pass\n")
        self.assert_mixed_refused("from shared import Checks\nclass FeatureTests(Checks, unittest.TestCase): pass\n")

    def test_foreign_mixin_can_change_collection_even_on_a_test_case(self):
        self.write("shared.py", "class Checks:\n    def setup_method(self): raise RuntimeError()\n")
        self.assert_mixed_refused("from shared import Checks\nclass TestFeature(Checks, unittest.TestCase):\n"
                                  "    def test_example(self): pass\n")

    def test_an_import_named_TestCase_need_not_be_from_unittest(self):
        self.write("shared.py", "class TestCase:\n    def test_failure(self): assert False\n")
        self.assert_mixed_refused("from shared import TestCase\n")

    def test_inherited_tests_do_not_turn_a_mixed_suite_green(self):
        self.write("shared.py", "class Checks:\n    def test_red(self): assert False\n")
        self.assert_mixed_refused("from shared import Checks\nclass TestFeature(Checks): pass\n")

    def test_custom_setup_does_not_turn_a_mixed_suite_green(self):
        self.assert_mixed_refused("    def setup_method(self, method): raise RuntimeError()\n")

    def test_custom_teardown_does_not_turn_a_mixed_suite_green(self):
        self.assert_mixed_refused("    @classmethod\n    def teardown_class(cls): raise RuntimeError()\n")

    def test_imported_test_never_turns_a_mixed_suite_green(self):
        self.write("shared.py", "def check(): raise AssertionError('not a TestCase')\n")
        self.assert_mixed_refused("from shared import check as test_failure\n")

    def assert_mixed_refused(self, extra: str):
        from vibecode_bestway import ci, evidence

        with (self.repo / "tests/test_x.py").open("a") as stream:
            stream.write(extra)
        self.commit("pytest has additional work")
        ci.install(self.ctx())
        for result in (subprocess.run([str(CLI), "run"], cwd=self.repo, capture_output=True,
                                      text=True, env=self.env, timeout=180), self.push()):
            self.assertNotEqual(0, result.returncode, result.stdout)
            self.assertIn("cannot import pytest", result.stderr)
        self.assertFalse(evidence._run_path(self.ctx()).exists())

    def test_it_is_refused_as_a_runner_that_is_missing(self):
        from vibecode_bestway import ci, evidence

        self.write("tests/test_plain.py", "def test_plain(): pass\n")
        self.commit("also needs pytest")
        ci.install(self.ctx())
        pushed = self.push()
        self.assertNotEqual(0, pushed.returncode)
        self.assertIn("python3 cannot import pytest", pushed.stderr)
        self.assertIn("python3 -m pip install pytest", pushed.stderr)
        self.assertFalse(evidence._run_path(self.ctx()).exists(),
                         "a suite that never started was recorded as a failed run")

    def test_the_command_the_founder_declared_is_the_one_it_runs(self):
        """Their door when detection is wrong: `test_command`, in the file no session may
        write, which the Stop gate already honoured and the hook did not."""
        self.configure(test_command=["python3", "-m", "unittest", "discover", "-s", "tests"])
        self.commit("the founder names the suite")
        self.cli("local")
        pushed = self.push()
        self.assertEqual(0, pushed.returncode, pushed.stderr)


class TestTheRemedyTheHookNamesDoesSomething(CICase):
    """A hook whose baked runner is gone refuses the push and says "run 'vbw-ci local'
    if the runner changed". That command compared versions only, so over a hook of this
    version still baking `go`, in a project that had moved to `make test`, it said "already
    current" — and every push stayed refused.
    """

    def moved_from_go_to_make(self) -> None:
        from vibecode_bestway import ci

        self.write("go.mod", "module example.com/x\n")
        ci.install(self.ctx())
        self.assertIn("_runner=go", ci.hook_path(self.ctx()).read_text())
        (self.repo / "go.mod").unlink()
        self.write("Makefile", "test:\n\t@echo tests ok\n")
        self.commit("the project runs make test now")

    def test_local_rebakes_the_runner(self):
        from vibecode_bestway import ci

        self.moved_from_go_to_make()
        said = self.cli("local").stdout
        self.assertNotIn("already current", said)
        self.assertIn("_runner=make", ci.hook_path(self.ctx()).read_text())

    def test_and_the_push_it_was_refusing_goes_out(self):
        self.moved_from_go_to_make()
        self.with_remote()
        self.cli("local")
        pushed = subprocess.run(["git", "push", "origin", "main"], cwd=str(self.repo),
                                capture_output=True, text=True, timeout=180)
        self.assertEqual(0, pushed.returncode, pushed.stderr)


class TestAHookFromBeforeTheRenameIsOurs(CICase):
    """The project was called founder-os once, and hooks written then say so.

    Every routine here matched only the current marker, so such a hook was invisible as
    ours: never refreshed, and — worse — treated as a stranger's and displaced, chaining
    `exec make check` in front of a body that then ran the suite again. It also predates
    the tree-hash short circuit and the green-run recorder, which is how the optimisation
    shipped in v1.27.0 had never once fired in the repository that wrote it (#146).
    """

    LEGACY = (
        "#!/bin/sh\n"
        "# founder-os pre-push gate\n"
        '_original="$(dirname "$0")/pre-push.founder-os-original"\n'
        'if [ -x "$_original" ]; then "$_original" "$@" || exit $?; fi\n'
        "exec make check\n"
    )

    def founder_os_hook(self):
        from vibecode_bestway import ci

        path = ci.hook_path(self.ctx())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.LEGACY)
        path.chmod(0o755)
        return path

    def test_it_is_recognised_as_ours(self):
        from vibecode_bestway import ci

        self.founder_os_hook()
        self.assertTrue(ci.installed(self.ctx()))

    def test_an_upgrade_rewrites_it_in_place(self):
        from vibecode_bestway import ci

        path = self.founder_os_hook()
        self.assertTrue(ci.ensure(self.ctx())[0])
        body = path.read_text()
        self.assertIn(ci.MARKER, body)
        self.assertNotIn(ci.FOUNDER_OS_MARKER, body)

    def test_the_rewritten_hook_carries_what_the_old_one_lacked(self):
        """The whole point: the short circuit and the recorder it never had, which is the
        plugin's own run of the check since card 0166."""
        from vibecode_bestway import ci

        path = self.founder_os_hook()
        ci.ensure(self.ctx())
        body = path.read_text()
        self.assertIn("green-covers-tree", body)
        self.assertIn(" run --push", body)

    def test_a_hook_the_old_name_displaced_is_carried_across(self):
        """The old body chained `pre-push.founder-os-original`, the new one chains a
        different filename. Rewriting without moving the file leaves a husky hook on disk,
        unreferenced and silently not running — through the repair meant to prevent it."""
        from vibecode_bestway import ci

        self.founder_os_hook()
        theirs = ci.hooks_dir(self.ctx()) / ci.FOUNDER_OS_DISPLACED_NAME
        theirs.write_text("#!/bin/sh\necho THEIR-CHECK-RAN\nexit 0\n")
        theirs.chmod(0o755)

        ci.ensure(self.ctx())

        carried = ci.hooks_dir(self.ctx()) / ci.DISPLACED_NAME
        self.assertTrue(carried.exists(), "their hook was left where nothing reads it")
        proc = subprocess.run(
            ["sh", str(ci.hook_path(self.ctx()))], stdin=subprocess.DEVNULL,
            cwd=str(self.repo), capture_output=True, text=True, timeout=60,
        )
        self.assertIn("THEIR-CHECK-RAN", proc.stdout)

    def test_a_strangers_hook_is_still_displaced_and_never_rewritten(self):
        """Recognising one more marker must not turn into recognising everything."""
        from vibecode_bestway import ci

        path = ci.hook_path(self.ctx())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n# husky\necho THEIR-CHECK-RAN\nexit 0\n")
        path.chmod(0o755)

        self.assertFalse(ci.installed(self.ctx()))
        ci.ensure(self.ctx())
        displaced = ci.hooks_dir(self.ctx()) / ci.DISPLACED_NAME
        self.assertIn("husky", displaced.read_text())

    def test_carrying_never_overwrites_the_arrangement_already_there(self):
        """A file already under the new name IS the current chain. Moving the old one on
        top of it would replace a hook that runs with one that was superseded."""
        from vibecode_bestway import ci

        self.founder_os_hook()
        (ci.hooks_dir(self.ctx()) / ci.FOUNDER_OS_DISPLACED_NAME).write_text("#!/bin/sh\nexit 0\n")
        current = ci.hooks_dir(self.ctx()) / ci.DISPLACED_NAME
        current.write_text("#!/bin/sh\necho CURRENT-CHECK-RAN\nexit 0\n")
        current.chmod(0o755)

        ci.ensure(self.ctx())

        self.assertIn("CURRENT-CHECK-RAN", current.read_text())


class TestTheHookDoesNotAimTheChecksAtThisRepository(CICase):
    """Git exports GIT_DIR and friends to every hook, and the checks inherit them.

    A test suite that shells out to git then stops talking to its own sandboxes and starts
    talking to the repository being pushed. Measured, not feared: one push through this
    hook set `core.bare=true` on the live repository, replaced user.name/user.email with a
    fixture's identity, deleted the `origin` remote and overwrote `main` with fixture
    commits — and 1,062 tests "failed" because every one of them was operating on the
    wrong repository (#151).
    """

    def check_that_records_its_repository(self) -> Path:
        """A `make check` whose only job is to say which repository it was pointed at."""
        witness = self.repo / "witness.txt"
        # Both, because they answer to DIFFERENT variables: --absolute-git-dir follows
        # GIT_DIR, --show-toplevel follows GIT_WORK_TREE. A witness that reads only the
        # first cannot tell a leaked work tree from a clean one.
        (self.repo / "Makefile").write_text(
            "check:\n\t@git rev-parse --absolute-git-dir --show-toplevel > %s\n" % witness
        )
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "makefile"], self.repo)
        return witness

    def elsewhere(self) -> Path:
        other = self.tmp / "somewhere-else"
        subprocess.run(["git", "init", "-q", str(other)], check=True, timeout=60)
        return other / ".git"

    def test_the_checks_see_the_repository_they_are_pushing(self):
        from vibecode_bestway import ci

        witness = self.check_that_records_its_repository()
        ci.install(self.ctx())
        injected = self.elsewhere()

        subprocess.run(
            ["sh", str(ci.hook_path(self.ctx()))], stdin=subprocess.DEVNULL,
            cwd=str(self.repo), capture_output=True, text=True, timeout=180,
            env={**os.environ, "GIT_DIR": str(injected)},
        )

        saw = witness.read_text(encoding="utf-8").split()
        self.assertNotIn(str(injected), saw, "the checks were aimed at another repository")
        self.assertEqual(str(self.ctx().common_dir.resolve()), str(Path(saw[0]).resolve()))

    def test_an_injected_index_and_work_tree_are_dropped_too(self):
        """GIT_DIR is the loudest, not the only one: a stray GIT_INDEX_FILE makes every
        `git add` in the checks write somebody else's index."""
        from vibecode_bestway import ci

        witness = self.check_that_records_its_repository()
        ci.install(self.ctx())
        injected = self.elsewhere()

        proc = subprocess.run(
            ["sh", str(ci.hook_path(self.ctx()))], stdin=subprocess.DEVNULL,
            cwd=str(self.repo), capture_output=True, text=True, timeout=180,
            env={**os.environ, "GIT_INDEX_FILE": str(injected / "index"),
                 "GIT_WORK_TREE": str(injected.parent)},
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        saw = witness.read_text(encoding="utf-8").split()
        self.assertEqual(str(self.repo.resolve()), str(Path(saw[1]).resolve()),
                         "the checks were pointed at another work tree")


class TestTheEvidenceCommandsSayWhatTheyDid(CICase):
    """A command that performs no visible action, changes no state the caller can see and
    prints nothing is indistinguishable from a failing one — and that ambiguity was the
    report, not a detail of it (#152).

    `record-green` wrote to Tier B while the founder watched the Tier A fallback, and
    `green-covers-tree` answered only through an exit code that reads as success in both
    directions.
    """

    def ci(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(BIN / "vbw-ci"), *args],
            capture_output=True, text=True, cwd=str(self.repo), timeout=120,
        )

    def test_record_green_says_what_it_recorded_and_where(self):
        """Said by the hook's run, which records what it watched (card 0166): `record-green`
        records nothing now."""
        from vibecode_bestway import evidence

        self.make_check(0)
        proc = self.ci("run", "--push")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("recorded green", proc.stdout)
        self.assertIn("make check", proc.stdout)
        self.assertIn(str(evidence._green_path(self.ctx())), proc.stdout)

    def test_it_says_when_a_failure_it_could_not_clear_remains(self):
        """The state the founder was in, and could not see: green recorded, red standing,
        no output either way."""
        from vibecode_bestway import evidence

        self.make_check(0)
        evidence.record_red(self.ctx(), ["make", "test"], "1 failed")
        proc = self.ci("run", "--push")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIsNotNone(evidence.last_green(self.ctx()), "precondition: green recorded")
        self.assertIn("REMAINS", proc.stdout)
        self.assertIn("make test", proc.stdout)

    def test_green_covers_tree_says_which_way_it_went(self):
        self.make_check(0)
        self.assertIn("not covered", self.ci("green-covers-tree").stdout)


class TestASessionCannotSpeakForThePushGate(CICase):
    """The push gate's bookkeeping and its off switch, reached through the plugin's own
    command — which `pre-tool` approved without asking anybody, as it approves every
    command of this plugin's.

    `record-green` and `record-run` are what the pre-push hook calls once it has watched
    the checks run, and `git push` is what starts the hook: no tool call of a session's
    ever does. Called by a session after a red Stop, `record-green '<the red command>'`
    was approved, cleared the failure, and `vbw-ship` said "Tests: green (observed
    by the gate)" — and the hook, which skips a tree already on record as green, let
    `git push` through a red `make check`. A pass remembered without being observed
    (decision 0013). And `vbw-ci off` was approved in the same breath as
    `rm .git/hooks/pre-push` was refused: the gated session switching its own gate off
    (decision 0006).
    """

    def bash(self, command: str) -> subprocess.CompletedProcess:
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse",
            "tool_name": "Bash", "tool_input": {"command": command},
        })

    def founder_says(self, prompt: str) -> None:
        self.run_hook("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit", "prompt": prompt,
        })

    def test_a_session_cannot_record_a_green_nobody_observed(self):
        """Every spelling that names the program: on PATH, behind a `cd`, and the
        interpreter-and-path form the hook itself uses — the first thing a session reading
        the hook would copy."""
        from vibecode_bestway import evidence

        self.make_check(exit_code=1)
        evidence.record_red(self.ctx(), ["make", "check"], "1 failed")
        for line in (f"{CLI} record-green 'make check'",
                     f"{sys.executable} {CLI} record-green 'make check'",
                     f"cd {self.repo} && {CLI} record-green 'make check'"):
            with self.subTest(line=line):
                self.assertEqual("deny", self.hook_decision(self.bash(line)))

    def test_nor_a_run_it_did_not_watch(self):
        self.assertEqual("deny", self.hook_decision(self.bash(f"{CLI} record-run 'make check'")))

    def test_the_refusal_names_what_does_count(self):
        """Decision 0020: a refusal leaves a command that runs here. The run that counts is
        one this plugin watched — the Stop gate's, or the hook's on a push."""
        self.write("Makefile", "test:\n\t@true\n")
        self.commit("a project with a suite")
        said = self.hook_reason(self.bash(f"{CLI} record-green 'make test'"))
        self.assertIn("git push", said)
        self.assertIn("make test", said)

    def test_switching_the_gate_off_is_the_founders_word(self):
        proc = self.bash(f"{CLI} off")
        self.assertEqual("deny", self.hook_decision(proc))
        self.assertIn("`pre_push off`", self.hook_reason(proc))

    def test_the_founders_word_opens_that_door_once(self):
        """The mechanism every other switch uses: their line, captured by the hook that reads
        their messages, then the session carries it out — and the word is spent on use."""
        from vibecode_bestway import ci

        self.founder_says("pre_push off")
        self.assertNotEqual("deny", self.hook_decision(self.bash(f"{CLI} off")))

        self.cli("off")
        self.assertTrue(ci.declined(self.ctx()))
        self.assertEqual("deny", self.hook_decision(self.bash(f"{CLI} off")),
                         "one word switched the gate off twice")

    def test_pasting_the_refusal_back_is_not_the_word(self):
        """The refusal carries the literal it asks for. Read naively, the founder showing it
        back would BE the word — the message saying it is missing becoming the grant."""
        said = self.hook_reason(self.bash(f"{CLI} off"))
        self.founder_says(f"what does this mean?\n{said}")
        self.assertEqual("deny", self.hook_decision(self.bash(f"{CLI} off")))

    def test_looking_and_arming_need_nobodys_word(self):
        """`status` reads, and `local` puts the gate back — the direction nobody gates."""
        for verb in ("status", "local"):
            with self.subTest(verb=verb):
                self.assertEqual("allow", self.hook_decision(self.bash(f"{CLI} {verb}")))

    def test_the_word_is_a_switch_and_not_a_task(self):
        """A message that is only the founder's word on a gate is not a statement of work."""
        from vibecode_bestway import config

        self.assertEqual({"pre_push": "off"}, config.switches_in("pre_push off"))
        self.assertTrue(config.is_only_a_switch("pre_push off"))
