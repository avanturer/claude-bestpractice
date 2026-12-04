"""Card 0132, review round 1: a rival tool's file the project's CLAUDE.md imports is loaded.

`competing_instructions` offered `.cursorrules` for `claudeMdExcludes` whatever loaded it, but a
CLAUDE.md that says `@.cursorrules` makes Claude Code load it (`knowledge.at_launch` lists it),
and `claudeMdExcludes` drops an imported file: following adopt removed those rules. A lone
`.cursorrules`, which Claude Code 2.1.336 never loads, is still offered.
"""

from __future__ import annotations

import subprocess
import sys

from helpers import BIN, RepoCase

RULES = "- Every change measurably moves the product forward; say how in the pull request.\n"


def rules_of(size: int) -> str:
    return "# Project rules\n\n" + (RULES * (size // len(RULES) + 1))[:size]


class TestAdoptLeavesAnImportedRivalFileLoading(RepoCase):
    def adopt(self) -> str:
        proc = subprocess.run([sys.executable, str(BIN / "claude-bp"), "adopt", "--dry-run"],
                              capture_output=True, text=True, cwd=str(self.repo),
                              timeout=120, check=False)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        return proc.stdout

    def test_a_cursorrules_the_claude_md_imports_is_not_offered(self):
        self.write("CLAUDE.md", "Rules: @.cursorrules\n")
        self.write(".cursorrules", rules_of(3180))
        self.commit("instructions")

        out = self.adopt()
        self.assertNotIn(".cursorrules", out, f"adopt offered a file CLAUDE.md imports:\n{out}")
        self.assertNotIn("exclude", out)

    def test_a_lone_cursorrules_is_still_offered(self):
        self.write(".cursorrules", rules_of(3180))
        self.commit("instructions")

        out = self.adopt()
        lines = out.splitlines()
        at = next(i for i, line in enumerate(lines) if ".cursorrules" in line)
        self.assertRegex(lines[at + 1], r"^\s*->\s*exclude\b", out)


if __name__ == "__main__":
    import unittest

    unittest.main()
