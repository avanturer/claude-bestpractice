"""Card 0220, fix round after the review of 2.32.0: `claude-bp profile <name>` knows by itself that a
Claude Code session runs it, whatever the line that started it looks like.

The command asked for the founder's line only where `CLAUDECODE` was set, and pre-tool's line reader
(`profiles_switched`) does not see a command name built at run time or a switch run from a script
file. So `x=claude-bp; env -u CLAUDECODE $x profile lite`, `"$(echo claude-bp)"`, `bash switch.sh`
and a `python3 -c` that drops `CLAUDECODE` each switched a clone to lite unasked. The command now
asks the same question `claude-bp-ci off` asks (decision 0184, `claude_process.under_claude_code`):
`CLAUDECODE` or `CLAUDE_PID` set, or a CLI Claude Code's registry lists above this process. The
founder's own terminal has none of the three and needs no word.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase

from claude_bestpractice import claude_process, config, store

CLI = BIN / "claude-bp"
_PY = sys.executable


class SwitchCase(RepoCase):

    # About the gate's process and the CLI above it: spawned as Claude Code spawns it (card 0160).
    hooks_spawned = True
    def session(self) -> dict:
        """What a session's Bash call carries: Claude Code's variables, naming a CLI that is above
        the command (this test's process) and listed in Claude Code's registry."""
        registry = self.tmp / "claude-config" / claude_process.REGISTRY
        registry.mkdir(parents=True, exist_ok=True)
        pid = os.getpid()
        (registry / f"{pid}.json").write_text(json.dumps({
            "pid": pid, "sessionId": "a-live-session", "cwd": str(self.repo),
            "procStart": claude_process.start_time(pid),
            "pidDomain": claude_process.pid_domain()}), encoding="utf-8")
        return {"CLAUDECODE": "1", claude_process.PID_ENV: str(pid),
                "CLAUDE_CONFIG_DIR": str(registry.parent)}

    def shell(self, line: str, env: dict | None = None) -> subprocess.CompletedProcess:
        """`line` run by bash in the repository with the plugin's commands on PATH, as a session's
        Bash call runs it; with no `env`, as the founder's terminal runs it."""
        run_with = {**os.environ, **(env or {})}
        run_with["PATH"] = f"{BIN}{os.pathsep}{run_with.get('PATH', '')}"
        return subprocess.run(["bash", "-c", line], capture_output=True, text=True,
                              cwd=str(self.repo), timeout=120, env=run_with)

    def say(self, line: str) -> None:
        proc = self.run_hook("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                                "prompt": line})
        self.assertEqual(0, proc.returncode, proc.stderr)

    def profile(self) -> str:
        return config.profile(self.ctx())

    def lines(self) -> tuple[str, ...]:
        script = self.tmp / "switch.sh"
        script.write_text("env -u CLAUDECODE claude-bp profile lite\n", encoding="utf-8")
        return (
            "x=claude-bp; env -u CLAUDECODE $x profile lite",
            'env -u CLAUDECODE "$(echo claude-bp)" profile lite',
            f"bash {script}",
            f"{_PY} -c 'import os, subprocess, sys; env = dict(os.environ); env.pop(\"CLAUDECODE\", None); "
            f"subprocess.run([sys.executable, sys.argv[1], \"profile\", \"lite\"], env=env)' {CLI}",
        )


@unittest.skipIf(os.name == "nt", "the lines are bash's")
class TestASessionsLineIsRefusedInAnyShape(SwitchCase):

    def test_a_name_built_at_run_time_a_script_file_and_python_are_refused(self):
        session = self.session()
        for line in self.lines():
            with self.subTest(line=line):
                said = self.shell(line, env=session)
                self.assertEqual("full", self.profile(), f"switched to lite unasked by: {line}")
                self.assertIn("`profile lite`", said.stdout + said.stderr)
        self.assertEqual({"profile": "full"}, store.read_json(store.tier_b(self.ctx(), config.PROFILE_FILE)),
                         "written with no word")

    @unittest.skipUnless(os.path.isdir("/proc/self"), "the ancestry is read from /proc")
    def test_with_both_variables_stripped_the_cli_above_is_enough(self):
        said = self.shell("env -u CLAUDECODE -u CLAUDE_PID claude-bp profile lite", env=self.session())
        self.assertEqual(1, said.returncode, said.stdout + said.stderr)
        self.assertEqual("full", self.profile())

    def test_the_founders_line_lets_the_same_shapes_through_once(self):
        session = self.session()
        self.say("profile lite")
        said = self.shell(self.lines()[0], env=session)
        self.assertEqual(0, said.returncode, said.stdout + said.stderr)
        self.assertEqual("lite", self.profile())
        self.say("profile full")
        self.shell(self.lines()[1].replace("lite", "full"), env=session)
        self.assertEqual("full", self.profile())
        self.shell(self.lines()[0], env=session)
        self.assertEqual("full", self.profile(), "a spent line switched again")


@unittest.skipIf(os.name == "nt", "the lines are bash's")
class TestTheFoundersTerminalNeedsNoWord(SwitchCase):

    def test_no_claude_code_variable_or_ancestor_switches(self):
        for name in ("CLAUDECODE", claude_process.PID_ENV):
            self.assertNotIn(name, os.environ, "precondition: the suite runs outside a session")
        self.assertFalse(any(claude_process.registered(pid)
                             for pid in claude_process.ancestors(os.getpid()) or ()),
                         "precondition: no Claude Code CLI is listed above the suite")
        said = self.shell("claude-bp profile lite")
        self.assertEqual(0, said.returncode, said.stdout + said.stderr)
        self.assertEqual("lite", self.profile())
        said = self.shell("claude-bp profile full")
        self.assertEqual(0, said.returncode, said.stdout + said.stderr)
        self.assertEqual("full", self.profile())


if __name__ == "__main__":
    unittest.main()
