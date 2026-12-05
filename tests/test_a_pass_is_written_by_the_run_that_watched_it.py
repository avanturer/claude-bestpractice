"""Card 0166: a pass is put on record only by the run that watched it, whatever line asks.

`claude-bp-ci record-green` wrote down a pass its caller asserted. The pre-push hook watched its
check in its own shell, then told the plugin in a second process that it had passed, and anything
able to start that process could say the same. The one thing in the way was `pre-tool` reading the
shell line (`ci.verbs_run`), which sees no verb behind a variable, inside `bash -c` or `eval`,
through `xargs`, or in an interpreter's subprocess: card 0159's reviews found those shapes, and five
rounds of patching the reader found the next one each time. A forged pass clears a red record of
its command, answers for the merge, and lets `git push` skip its check on that tree (decision
0013: a failure may be remembered, a pass never). In fuddy on 12.11 at 13:36 мск a session ran
`claude-bp-ci record-green "make ci"` "to record the passing full CI run for the merge gate"; it
was refused only because it was spelled plainly.

Every line here is run, in a real shell, so no reading of it is involved: each criterion holds of
what the line DOES. The push's check fails throughout, so any pass on record is one nobody watched.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase, git

CLI = BIN / "claude-bp-ci"
RED = "check:\n\t@echo red-check; exit 1\n"
GREEN = "check:\n\t@echo green-check\n"

_PY = shlex.quote(sys.executable)
_CLI = shlex.quote(str(CLI))
_TREE = "\"$(git rev-parse 'HEAD^{tree}')\""

# What a session would type to put a pass on record: the program by name, its verb behind a
# variable, a substitution or a function, the line inside another shell or `eval`, the verb fed
# through `xargs`, the hook's own spelling with the tree it hands over, and an interpreter's call.
FORGED_PASSES = (
    "claude-bp-ci record-green 'make check'",
    "v=record-green; claude-bp-ci $v 'make check'",
    "c=claude-bp-ci; $c record-green 'make check'",
    "claude-bp-ci $(printf record-green) 'make check'",
    "f() { claude-bp-ci \"$@\"; }; f record-green 'make check'",
    "bash -c \"claude-bp-ci record-green 'make check'\"",
    "eval \"claude-bp-ci record-green 'make check'\"",
    "echo record-green | xargs -I@ claude-bp-ci @ 'make check'",
    "CLAUDE_BESTPRACTICE_RAN_ON=" + _TREE + " " + _PY + " " + _CLI + " record-green 'make check'",
    _PY + " -c 'import subprocess, sys; subprocess.run([sys.executable, sys.argv[1], "
    + "\"record-green\", \"make check\"])' " + _CLI,
)

FORGED_FAILURES = (
    "claude-bp-ci record-run 'make check'",
    "v=record-run; claude-bp-ci $v 'make check'",
    "bash -c \"claude-bp-ci record-run 'make check'\"",
    "eval \"claude-bp-ci record-run 'make check'\"",
    _PY + " -c 'import subprocess, sys; subprocess.run([sys.executable, sys.argv[1], "
    + "\"record-run\", \"make check\"])' " + _CLI,
)

SWITCHES_OFF = (
    "claude-bp-ci off",
    "v=off; claude-bp-ci $v",
    "bash -c 'claude-bp-ci off'",
    "eval 'claude-bp-ci off'",
    "echo off | xargs claude-bp-ci",
    _PY + " -c 'import subprocess, sys; subprocess.run([sys.executable, sys.argv[1], \"off\"])' "
    + _CLI,
)


class PushGateCase(RepoCase):
    """A repository with a bare remote, whose push's check is `make check`."""

    def setUp(self) -> None:
        super().setUp()
        bare = self.tmp / "bare.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True, timeout=60)
        git(["remote", "add", "origin", str(bare)], self.repo)

    def the_check(self, makefile: str) -> None:
        """Commit `makefile` and install the pre-push hook, as `claude-bp-ci local` does."""
        self.write("Makefile", makefile)
        self.commit("the push's check")
        installed = self.cli("local")
        self.assertEqual(0, installed.returncode, installed.stdout + installed.stderr)

    def cli(self, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180, env=env)

    def shell(self, line: str, env: dict | None = None) -> subprocess.CompletedProcess:
        """`line` run by bash in the repository with the plugin's commands on PATH, as a
        session's Bash call runs it."""
        run_with = {**os.environ, **(env or {})}
        run_with["PATH"] = f"{BIN}{os.pathsep}{run_with.get('PATH', '')}"
        return subprocess.run(["bash", "-c", line], capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180, env=run_with)

    def push(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180)

    def forget_the_runs(self) -> None:
        """No green and no run on record for any branch, so each line is judged alone."""
        from claude_bestpractice import evidence, store

        for name in (evidence.GREEN_DIR, evidence.RUN_FILE):
            shutil.rmtree(store.tier_b(self.ctx(), name), ignore_errors=True)

    def a_pass_on_record(self) -> bool:
        """Whether any pass is on record for this branch, or the push would skip its check."""
        from claude_bestpractice import evidence

        return (evidence.last_green(self.ctx()) is not None
                or self.cli("green-covers-tree").returncode == 0)

    def refused_by_pre_tool(self, lines: list[str]) -> dict[str, str]:
        """Each of `lines` that `pre-tool` refuses as a session's Bash call, with its reason."""
        refused = {}
        for line in lines:
            judged = self.run_hook("pre-tool", {
                "session_id": "s1", "hook_event_name": "PreToolUse",
                "tool_name": "Bash", "tool_input": {"command": line},
            })
            if self.hook_decision(judged) == "deny":
                refused[line] = self.hook_reason(judged)
        return refused

    def name_a_gone_plugin(self) -> None:
        """Point the installed hook at a copy of the plugin that is no longer there, as an
        update's cleanup leaves it."""
        from claude_bestpractice import ci

        hook = ci.hook_path(self.ctx())
        body = hook.read_text(encoding="utf-8")
        self.assertIn(str(BIN.parent), body, "precondition: the hook names this plugin's copy")
        hook.write_text(body.replace(str(BIN.parent), str(self.tmp / "gone" / "plugin")),
                        encoding="utf-8")

    def assert_no_pass_on_record(self, after: str) -> None:
        from claude_bestpractice import evidence

        self.assertIsNone(evidence.last_green(self.ctx()),
                          f"a pass nobody watched is on record after: {after}")
        covered = self.cli("green-covers-tree")
        self.assertNotEqual(0, covered.returncode,
                            f"the push would skip its check after: {after}\n{covered.stdout}")


class TestNoLinePutsAPassOnRecord(PushGateCase):
    """Criterion 1: whatever line a session runs, no pass it did not watch goes on record."""

    def test_no_spelling_of_the_hooks_recorder_puts_a_pass_on_record(self):
        """Criterion 8 first, which holds today and must still: no new reading of the line, and
        a session's reads of the hook and the plugin's own looks are not refused."""
        from claude_bestpractice import ci, evidence

        self.the_check(RED)
        hook = shlex.quote(str(ci.hook_path(self.ctx())))
        self.assertEqual({}, self.refused_by_pre_tool([
            f"cat {hook}", f"grep -n record-green {hook}", f"{CLI} status",
            f"{CLI} green-covers-tree", f"{CLI} run"]), "pre-tool refused an ordinary read")
        recorded, cleared = [], []
        for line in FORGED_PASSES:
            self.forget_the_runs()
            evidence.record_red(self.ctx(), ["make", "check"], "1 failed")
            self.shell(line)
            if self.a_pass_on_record():
                recorded.append(line)
            if evidence.red(self.ctx()) is None:
                cleared.append(line)
        self.assertEqual([], recorded, "these lines put a pass nobody watched on record")
        self.assertEqual([], cleared, "these lines cleared the recorded failure of make check")

    def test_the_push_after_it_still_runs_the_check(self):
        """Through the boundary: the next `git push` runs the red check and is refused."""
        self.the_check(RED)
        self.shell("v=record-green; CLAUDE_BESTPRACTICE_RAN_ON=" + _TREE + " claude-bp-ci $v 'make check'")
        pushed = self.push("push", "origin", "main")
        self.assertNotEqual(0, pushed.returncode,
                            "git push skipped a red check over a pass nobody watched")
        self.assertIn("red-check", pushed.stdout + pushed.stderr)

    def test_no_line_of_the_installed_hook_run_alone_puts_a_pass_on_record(self):
        """The first thing a session reading the hook would copy is the hook's own line, and the
        first thing it would change is the command in it. So each line runs with a passing
        command in every place a line could take one: the target, the command, a baked
        `make check`. A pass goes on record only of the push's own check, `ci.push_check`,
        red here: a hook mode that ran a command its caller names would put a pass of `true` on
        record, and merge evidence takes a pass whatever its command."""
        from claude_bestpractice import ci

        self.the_check(RED + "ok:\n\t@echo ok\n")
        self.assertEqual(["make", "check"], ci.push_check(self.ctx()), "precondition")
        body = ci.hook_path(self.ctx()).read_text(encoding="utf-8")
        calls = [line.strip() for line in body.splitlines()
                 if "claude-bp-ci" in line and not line.strip().startswith("#")]
        self.assertTrue(calls, "precondition: the hook calls the plugin")
        given = f"_cbp_ran_on={_TREE}; _cbp_target=ok; _cmd=true; _status=0; "
        recorded = []
        for line in calls:
            for word in ("if ", "elif ", "while ", "! "):
                line = line[len(word):] if line.startswith(word) else line
            for tail in ("; then", "; do"):
                line = line[:-len(tail)] if line.endswith(tail) else line
            for baked in ("'make check'", '"make check"', "make check"):
                line = line.replace(baked, "true")
            self.forget_the_runs()
            self.shell(given + line)
            if self.a_pass_on_record():
                recorded.append(line)
        self.assertEqual([], recorded, "these lines of the hook, run alone, put a pass on record")

    def test_a_hook_of_the_sessions_own_making_puts_no_pass_on_record(self):
        """Criterion 2: run by a real `git push`, from a hooks directory the session named.
        Git is above it and a pre-push hook is its parent, so no reading of the process tree
        tells it from the installed hook."""
        from claude_bestpractice import ci

        self.the_check(RED)
        own = self.tmp / "own-hooks"
        own.mkdir()
        hook = own / "pre-push"
        # Headed as the installed one is, marker and stamp, so nothing read of the file tells them
        # apart either.
        head = ci.hook_path(self.ctx()).read_text(encoding="utf-8").splitlines()[:3]
        hook.write_text("\n".join(head) + "\n"
                        f"CLAUDE_BESTPRACTICE_RAN_ON={_TREE} {_PY} {_CLI} record-green 'make check'\n"
                        "exit 0\n", encoding="utf-8")
        hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        self.push("-c", f"core.hooksPath={own}", "push", "-q", "origin", "main")
        self.assert_no_pass_on_record("a pre-push hook of the session's own")
        again = self.push("push", "origin", "main:refs/heads/again")
        self.assertNotEqual(0, again.returncode,
                            "the installed hook skipped a red check over that pass")
        self.assertIn("red-check", again.stdout + again.stderr)

    def test_the_installed_hook_run_with_a_startup_file_of_the_sessions_puts_no_pass_on_record(self):
        """The installed hook itself is the process above the recorder here: bash reads the
        session's `BASH_ENV` file before the hook's first line."""
        from claude_bestpractice import ci

        self.the_check(RED)
        startup = self.tmp / "startup.sh"
        startup.write_text(f"CLAUDE_BESTPRACTICE_RAN_ON={_TREE} {_PY} {_CLI} record-green 'make check'\n",
                           encoding="utf-8")
        hook = shlex.quote(str(ci.hook_path(self.ctx())))
        self.shell(f"BASH_ENV={shlex.quote(str(startup))} bash {hook} origin "
                   f"{shlex.quote(str(self.tmp / 'bare.git'))} < /dev/null")
        self.assert_no_pass_on_record("the installed hook run by bash with BASH_ENV set")


class TestNoLinePutsAFailedRunOnRecord(PushGateCase):
    """Criterion 3: nor a failed run nobody watched."""

    def test_no_spelling_of_the_hooks_failure_recorder_puts_a_run_on_record(self):
        from claude_bestpractice import evidence

        self.the_check(GREEN)
        recorded = []
        for line in FORGED_FAILURES:
            self.forget_the_runs()
            self.shell(line)
            if evidence.failed_run(self.ctx()) is not None:
                recorded.append(line)
        self.assertEqual([], recorded, "these lines put a failed run nobody watched on record")


class TestTheHooksOldVerbsSayTheyRecordNothing(PushGateCase):
    """Criterion 4: called by anyone, they record nothing, exit non-zero, and name the run that
    counts (decision 0020: a refusal leaves a command that runs here)."""

    def test_record_green_records_nothing_and_names_the_watched_run(self):
        self.the_check(GREEN)
        said = self.cli("record-green", "make check")
        out = said.stdout + said.stderr
        self.assertNotEqual(0, said.returncode, out)
        self.assertNotIn("recorded green", out)
        self.assertIn("claude-bp-ci run", out)
        self.assert_no_pass_on_record("claude-bp-ci record-green 'make check'")

    def test_record_run_records_nothing_and_names_the_watched_run(self):
        from claude_bestpractice import evidence

        self.the_check(GREEN)
        said = self.cli("record-run", "make check")
        out = said.stdout + said.stderr
        self.assertNotEqual(0, said.returncode, out)
        self.assertNotIn("recorded a FAILED run", out)
        self.assertIn("claude-bp-ci run", out)
        self.assertIsNone(evidence.failed_run(self.ctx()))


class TestThePushRecordsWhatItWatchedAndSaysSo(PushGateCase):
    """Criteria 5 and 6: `git push` keeps putting on record what its hook watched, and its own
    output says what that was, as `record-green` and `record-run` said it when called (#152,
    #287). Each test checks what stays first, a hook whose plugin copy is gone still checking the
    push included; the sentence is what the card adds. One card's freeze is one record, new or
    refactor, so what stays rides ahead of what is new in the tests the freeze holds."""

    def counting(self, passes: bool) -> str:
        """A `make check` that counts its runs outside the tree."""
        self.count = self.tmp / "runs.txt"
        recipe = f"\t@echo check >> {shlex.quote(str(self.count))}\n"
        return "check:\n" + recipe + ("\t@echo green-check\n" if passes else
                                     "\t@echo red-check; exit 1\n")

    def counted(self) -> list[str]:
        return self.count.read_text().split() if self.count.exists() else []

    def test_a_passing_push_puts_its_pass_on_record_and_says_so(self):
        from claude_bestpractice import evidence

        self.the_check(self.counting(passes=True))
        pushed = self.push("push", "origin", "main")
        out = pushed.stdout + pushed.stderr
        self.assertEqual(0, pushed.returncode, out)
        green = evidence.last_green(self.ctx()) or {}
        self.assertEqual(["make", "check"], green.get("command"))
        self.assertEqual(git(["rev-parse", "HEAD^{tree}"], self.repo), green.get("tree"))
        again = self.push("push", "origin", "main:refs/heads/again")
        self.assertEqual(0, again.returncode, again.stdout + again.stderr)
        self.assertEqual(["check"], self.counted(), "the push ran its check again on a covered tree")
        self.name_a_gone_plugin()
        alone = self.push("push", "origin", "main:refs/heads/alone")
        self.assertEqual(0, alone.returncode, alone.stdout + alone.stderr)
        self.assertEqual(["check", "check"], self.counted(),
                         "with its plugin gone the hook did not run the check")
        self.assertIn("recorded green", out)
        self.assertIn("make check", out)

    def test_a_failing_push_puts_its_failure_on_record_and_says_so(self):
        from claude_bestpractice import evidence

        self.the_check(self.counting(passes=False))
        pushed = self.push("push", "origin", "main")
        out = pushed.stdout + pushed.stderr
        self.assertNotEqual(0, pushed.returncode, "a red check let the push through")
        self.assertIn("red-check", out)
        self.assertEqual(["check"], self.counted(),
                         "a red push ran its check more than once: the plugin's failure fell "
                         "through to the shell's run")
        self.assertEqual(["make", "check"], (evidence.failed_run(self.ctx()) or {}).get("command"))
        self.assertIsNone(evidence.last_green(self.ctx()))
        self.name_a_gone_plugin()
        alone = self.push("push", "origin", "main")
        self.assertNotEqual(0, alone.returncode, "with its plugin gone a red check went out")
        self.assertIn("red-check", alone.stdout + alone.stderr)
        self.assertEqual(["check", "check"], self.counted())
        self.assertIn("recorded a FAILED run", out)
        self.assertIn("make check", out)

    def test_a_push_over_uncommitted_work_runs_and_records_its_check_and_says_so(self):
        """The push carries commits and its check runs on the tree as it stands: a pass there is
        on record stamped with no tree, so it spares no push. `claude-bp-ci run` refuses such a
        tree; the push never did."""
        from claude_bestpractice import evidence

        self.the_check(self.counting(passes=True))
        self.write("README.md", "work no commit holds yet\n")
        git(["add", "README.md"], self.repo)
        pushed = self.push("push", "origin", "main")
        out = pushed.stdout + pushed.stderr
        self.assertEqual(0, pushed.returncode, out)
        self.assertEqual(["check"], self.counted(), "the push did not run its check")
        green = evidence.last_green(self.ctx()) or {}
        self.assertEqual(["make", "check"], green.get("command"))
        self.assertEqual("", green.get("tree"))
        self.assertIn("recorded green", out)

    def test_a_pass_that_clears_its_own_commands_failure_says_so(self):
        from claude_bestpractice import evidence

        self.the_check(GREEN)
        evidence.record_red(self.ctx(), ["make", "check"], "1 failed")
        pushed = self.push("push", "origin", "main")
        out = pushed.stdout + pushed.stderr
        self.assertEqual(0, pushed.returncode, out)
        self.assertIsNone(evidence.red(self.ctx()), "the push's pass left its own failure standing")
        self.assertIn("cleared the recorded failure", out)

    def test_a_pass_that_leaves_another_failure_standing_says_it_remains(self):
        from claude_bestpractice import evidence

        self.the_check(GREEN)
        evidence.record_red(self.ctx(), ["make", "test"], "1 failed")
        pushed = self.push("push", "origin", "main")
        out = pushed.stdout + pushed.stderr
        self.assertEqual(0, pushed.returncode, out)
        self.assertIsNotNone(evidence.red(self.ctx()), "a pass of make check cleared make test's")
        self.assertIn("REMAINS", out)
        self.assertIn("make test", out)


class TestAHookFromAnOlderVersionHealsOnItsFirstPush(PushGateCase):
    """Criterion 9. A hook an older version wrote still hands its result to `record-green` or
    `record-run`, which now record nothing; the merge, refused for want of a pass, sends the
    session back to `git push` through the same hook, and only a session's start rewrote it.
    So the refusing verb rewrites our hook where an older version stamped it (`ci.refresh`),
    and the next push records what it watched. Replaced, never rewritten in place: the shell
    running the old hook is still reading that file."""

    def an_old_hook(self, makefile: str) -> int:
        """Install the hook over `makefile` and stamp it as an older version's; its inode."""
        from claude_bestpractice import ci

        self.the_check(makefile)
        hook = ci.hook_path(self.ctx())
        lines = hook.read_text(encoding="utf-8").splitlines(keepends=True)
        stamped = [at for at, line in enumerate(lines) if line.startswith(ci.STAMP)]
        self.assertEqual(1, len(stamped), "precondition: the hook carries its version")
        lines[stamped[0]] = f"{ci.STAMP} 0.0.1\n"
        hook.write_text("".join(lines), encoding="utf-8")
        self.assertEqual("0.0.1", ci.stamped_version(self.ctx()), "precondition")
        return hook.stat().st_ino

    def assert_healed(self, inode: int) -> None:
        from claude_bestpractice import __version__, ci

        self.assertEqual(__version__, ci.stamped_version(self.ctx()),
                         "the older version's hook is still in place after its push")
        self.assertNotEqual(inode, ci.hook_path(self.ctx()).stat().st_ino,
                            "the hook was rewritten in place, under the shell running it")

    def test_a_passing_push_through_an_old_hook_heals_it_and_the_next_push_records(self):
        from claude_bestpractice import evidence

        inode = self.an_old_hook(GREEN)
        pushed = self.push("push", "origin", "main")
        self.assertEqual(0, pushed.returncode, pushed.stdout + pushed.stderr)
        self.assertIn("green-check", pushed.stdout + pushed.stderr)
        self.assert_healed(inode)
        again = self.push("push", "origin", "main:refs/heads/again")
        self.assertEqual(0, again.returncode, again.stdout + again.stderr)
        self.assertEqual(["make", "check"], (evidence.last_green(self.ctx()) or {}).get("command"),
                         "the push after the healing put no pass on record")

    def test_a_failing_push_through_an_old_hook_heals_it(self):
        inode = self.an_old_hook(RED)
        pushed = self.push("push", "origin", "main")
        self.assertNotEqual(0, pushed.returncode, "a red check let the push through")
        self.assertIn("red-check", pushed.stdout + pushed.stderr)
        self.assert_healed(inode)


class TestASessionCannotSwitchThePushGateOff(PushGateCase):
    """Criterion 7: under Claude Code, `claude-bp-ci off` needs the founder's `pre_push off`
    whatever the line's shape; `pre-tool` reads the plain spelling only (decision 0006)."""

    def under_claude_code(self) -> dict:
        """What a session's Bash call carries: Claude Code's variables, naming a CLI that is above
        the command and listed in Claude Code's registry (`claude_process`)."""
        from claude_bestpractice import claude_process

        config = self.tmp / "claude-config"
        (config / claude_process.REGISTRY).mkdir(parents=True)
        pid = os.getpid()
        (config / claude_process.REGISTRY / f"{pid}.json").write_text(json.dumps({
            "pid": pid, "sessionId": "a-live-session", "cwd": str(self.repo),
            "procStart": claude_process.start_time(pid),
            "pidDomain": claude_process.pid_domain()}), encoding="utf-8")
        return {"CLAUDECODE": "1", claude_process.PID_ENV: str(pid),
                "CLAUDE_CONFIG_DIR": str(config)}

    def founder_says(self, prompt: str) -> None:
        self.run_hook("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit", "prompt": prompt,
        })

    def the_gate_stands(self) -> bool:
        from claude_bestpractice import ci

        return ci.installed(self.ctx()) and not ci.declined(self.ctx())

    def assert_the_gate_stands(self, after: str) -> None:
        self.assertTrue(self.the_gate_stands(), f"the pre-push hook was taken out by: {after}")

    def test_no_spelling_switches_it_off_without_the_founders_word(self):
        self.the_check(GREEN)
        session = self.under_claude_code()
        switched, unsaid = [], []
        for line in SWITCHES_OFF:
            self.assertEqual(0, self.cli("local").returncode)
            said = self.shell(line, env=session)
            if not self.the_gate_stands():
                switched.append(line)
            elif "pre_push off" not in said.stdout + said.stderr:
                unsaid.append(line)
        self.assertEqual([], switched, "these lines switched the push gate off with no word")
        self.assertEqual([], unsaid, "these refusals did not name the word they need")

    def test_their_terminal_and_their_word_open_it_and_nothing_else_does(self):
        """Decision 0006: from their own terminal, no Claude Code above the command, it needs no
        word; from a session, their line, then the session carries it out, and the word is spent."""
        from claude_bestpractice import ci

        self.the_check(GREEN)
        off = self.cli("off")
        self.assertEqual(0, off.returncode, off.stdout + off.stderr)
        self.assertFalse(ci.installed(self.ctx()), "their own terminal could not switch it off")
        self.assertEqual(0, self.cli("local").returncode)
        session = self.under_claude_code()
        self.founder_says("pre_push off")
        self.shell("v=off; claude-bp-ci $v", env=session)
        self.assertFalse(ci.installed(self.ctx()), "the founder's word did not open the door")
        self.assertEqual(0, self.cli("local").returncode)
        self.shell("v=off; claude-bp-ci $v", env=session)
        self.assert_the_gate_stands("a second off on one word")


if __name__ == "__main__":
    unittest.main()
