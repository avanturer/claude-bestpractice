"""The state gate reads `python3 -m json.tool` as json.tool's own grammar (card 0140).

`python3 -m json.tool .git/claude-bestpractice/reviews/<branch>.json` only reads: json.tool
writes only to a second operand. The gate took every interpreter for a writer of each word it
named and refused it (04.12, one call lost). With an output file it is still refused, and a module
the gate does not know is refused as before.
"""

from __future__ import annotations

from helpers import RepoCase, gate_module

REVIEW = ".git/claude-bestpractice/reviews/release-v2.29.5.json"
CONFIG = ".claude/claude-bestpractice/config.json"


class ModuleRunCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.gate = gate_module("pre-tool")
        self.tier_b = self.repo / ".git/claude-bestpractice"

    def named(self, command: str) -> str:
        return self.gate.guarded_state_named(command, self.repo, self.tier_b, [self.repo])


class TestJsonToolThatReadsGoes(ModuleRunCase):
    def test_json_tool_over_one_file_is_let_through(self):
        for command in (f"python3 -m json.tool {REVIEW}",
                        f"python -m json.tool {REVIEW}",
                        f"/usr/bin/python3.13 -m json.tool {REVIEW}",
                        f"python3 -mjson.tool {REVIEW}",
                        f"python3 -m json.tool --sort-keys --indent 2 {REVIEW}",
                        f"python3 -m json.tool --indent=2 {CONFIG}",
                        f"python3 -m json.tool --ind 4 {REVIEW} | head",
                        f"python3 -m json {REVIEW}",
                        f"python3 -m json.tool < {REVIEW}"):
            with self.subTest(command=command):
                self.assertEqual("", self.named(command))


class TestAModuleRunThatWritesIsStillRefused(ModuleRunCase):
    def test_json_tool_with_an_output_file_is_refused(self):
        for command in (f"python3 -m json.tool /tmp/in.json {REVIEW}",
                        f"python3 -m json.tool {REVIEW} {REVIEW}",
                        f"python3 -m json.tool --indent 2 /tmp/in.json {CONFIG}",
                        f"python3 -m json.tool /tmp/in.json > {CONFIG}"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))

    def test_another_module_or_inline_code_is_refused(self):
        for command in (f"python3 -m shutil {REVIEW}",
                        f"python3 -c 'import os' {REVIEW}",
                        f"python3 script.py {REVIEW}",
                        f"python3 -X dev -m zipfile -c out.zip {REVIEW}"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))

    def test_a_flag_before_the_module_is_refused(self):
        """`-i` runs what stdin holds once json.tool returns; so no flag of Python's is taken."""
        for command in (f"python3 -i -m json.tool {REVIEW} < /tmp/evil.py",
                        f"python3 -i -m json.tool {REVIEW} <<'EOF'\nimport os\nEOF",
                        f"python3 -im json.tool {REVIEW}",
                        f"python3 -I -m json.tool {REVIEW}",
                        f"python3 -X dev -m json.tool {REVIEW}"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))
