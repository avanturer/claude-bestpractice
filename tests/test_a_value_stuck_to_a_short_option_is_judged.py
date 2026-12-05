"""A value stuck to a short option is judged as the path it names (card 0194).

When the state gate asks every word of a line (any `cp` or `tar` shape it cannot read, and every
other program not on its read list), a value written directly after a short option was one word
with it, `-f<path>`, resolved as a file named "-f<path>": `bsdtar -cHf<state>/config.json /tmp/x`
and `cp -st<state> /tmp/x` wrote into the plugin's state and went through. Each tail of such a
word after an option letter is now judged as a path too. A stuck value naming no guarded file
(`-m"msg"`, `-n5`, `-j4`) is not refused, nor a spaced `-C <dir>` outside the state.
"""

from __future__ import annotations

from test_a_copy_source_is_a_read_of_the_state import CONFIG, STATE, TIER_B
from test_a_copy_source_is_a_read_of_the_state import CopyCase as StuckCase


class TestAStuckValueNamingTheStateIsRefused(StuckCase):
    def test_the_two_lines_of_the_card_are_refused(self):
        for command in (f"bsdtar -cHf{CONFIG} /tmp/x", f"cp -st{STATE} /tmp/x"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))

    def test_any_stuck_spelling_of_a_guarded_path_is_refused(self):
        absolute = f"{self.repo}/{CONFIG}"
        for command in (f"bsdtar -cLf{CONFIG} /tmp/x", f"tar -cHf{CONFIG} /tmp/x",
                        f"bsdtar -cHf./{CONFIG} /tmp/x", f"bsdtar -cHf{absolute} /tmp/x",
                        f"cp -lt{STATE} /tmp/x", f"cp -st{self.repo}/{STATE} /tmp/x",
                        f"install -t{STATE} /tmp/x", f"ln -st{STATE} /tmp/x",
                        f"bsdtar -cHf{TIER_B}/sessions /tmp/x",
                        f"cd .claude && cp -st./claude-bestpractice /tmp/x"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))

    def test_the_gate_denies_the_card_line(self):
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"bsdtar -cHf{CONFIG} /tmp/x"}, "cwd": str(self.repo)})
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)


class TestAStuckValueNamingNoStateGoes(StuckCase):
    def test_common_stuck_values_are_not_refused(self):
        out = self.outside
        for command in (f'gh pr create -t"state" -b"notes on {CONFIG}"',
                        f'git tag -a v1 -m"the state lives in {STATE}"',
                        'npm version patch -m"release %s"', "pytest -n5 -q tests",
                        "python3 -m pytest -x -n4 tests", f"make -C {out} -j4 test",
                        f"make -C{out} test", "xargs -n5 echo", f"tar -cf{out}/s.tar {STATE}",
                        f"cp -st{out} /tmp/x",
                        f"tar -czf {out}/s.tgz -C.claude claude-bestpractice"):
            with self.subTest(command=command):
                self.assertEqual("", self.named(command))
