"""Card 0132: `claude-bp adopt` never offers a rival tool's file an instruction file imports.

`competing_instructions` offered `.cursorrules` and `.windsurfrules` for `claudeMdExcludes`
whatever loaded them. Claude Code 2.1.336 loads neither on its own, only where an instruction file
imports it (`@.cursorrules` in CLAUDE.md, a rule, .claude/CLAUDE.md, ~/.claude/CLAUDE.md), and
`claudeMdExcludes` drops an imported file: following adopt removed those rules. Since then adopt
offers no rival file at all; this keeps the imported shapes from coming back.
"""

from __future__ import annotations

import subprocess
import sys

from helpers import BIN, RepoCase

RULES = "- Every change measurably moves the product forward; say how in the pull request.\n"


def rules_of(size: int) -> str:
    return "# Project rules\n\n" + (RULES * (size // len(RULES) + 1))[:size]


class TestAdoptLeavesAnImportedRivalFileLoading(RepoCase):
    def test_a_rival_file_an_instruction_file_imports_is_not_offered(self):
        self.write("CLAUDE.md", "Rules: @.cursorrules\n")
        self.write(".claude/rules/editor.md", "Editor rules: @../../.windsurfrules\n")
        self.write(".cursorrules", rules_of(3180))
        self.write(".windsurfrules", rules_of(3180))
        self.commit("instructions")

        proc = subprocess.run([sys.executable, str(BIN / "claude-bp"), "adopt", "--dry-run"],
                              capture_output=True, text=True, cwd=str(self.repo),
                              timeout=120, check=False)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        for name in (".cursorrules", ".windsurfrules", "claudeMdExcludes", "exclude"):
            self.assertNotIn(name, proc.stdout, f"adopt offered a file an instruction file imports:\n{proc.stdout}")


if __name__ == "__main__":
    import unittest

    unittest.main()
