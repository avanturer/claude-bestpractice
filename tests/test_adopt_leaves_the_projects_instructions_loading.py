"""Card 0132: `claude-bp adopt` offered to exclude the files Claude Code loads as instructions.

`conflicts.competing_instructions` listed the project's AGENTS.md beside `.cursorrules` and
`.windsurfrules` as a rival tool's file ("concatenated into every session; contradictions resolve
arbitrarily", action "exclude"), and `claude-bp adopt` printed
`Add to ~/.claude/settings.json so these stop being concatenated: {"claudeMdExcludes": [".../AGENTS.md"]}`.
`exclusion_settings` took every "instruction-file" conflict whatever its action, so a project's own
CLAUDE.md over the trim line and the founder's ~/.claude/CLAUDE.md were offered the same way.

Claude Code loads AGENTS.md as project instructions since 2.1.277 (where the project has no
CLAUDE.md, beside it under the "Project instructions" option, and wherever a CLAUDE.md imports it
with `@AGENTS.md`), and `claudeMdExcludes` drops it: measured on 2.1.336 by headless sessions,
a CLAUDE.md that is `@AGENTS.md` lost the rules AGENTS.md held. Seen 04.12.2026 in two of the
founder's repositories, one of each shape below; the session declined the advice.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, RepoCase, git

# What a project's rule file looks like by weight: the sizes of the two repositories it was seen in.
RULES = "- Every change measurably moves the product forward; say how in the pull request.\n"


def rules_of(size: int) -> str:
    return "# Project rules\n\n" + (RULES * (size // len(RULES) + 1))[:size]


class AdoptCase(RepoCase):
    def adopt(self, *args: str, home: Path | None = None) -> str:
        env = dict(os.environ)
        if home is not None:
            env.update(HOME=str(home), USERPROFILE=str(home))
        proc = subprocess.run([sys.executable, str(BIN / "claude-bp"), "adopt", *args],
                              capture_output=True, text=True, cwd=str(self.repo), env=env,
                              timeout=120, check=False)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("conflict", proc.stdout, "adopt printed no report at all")
        return proc.stdout

    def assertNotOfferedForExclusion(self, out: str, name: str) -> None:
        self.assertNotIn("claudeMdExcludes", out, f"adopt proposed claudeMdExcludes:\n{out}")
        lines = out.splitlines()
        for at, line in enumerate(lines):
            if name not in line:
                continue
            following = lines[at + 1] if at + 1 < len(lines) else ""
            self.assertNotRegex(following, r"^\s*->\s*exclude\b",
                                f"adopt marked {name} for exclusion:\n{out}")


class TestAdoptLeavesAgentsMdLoading(AdoptCase):
    def test_a_claude_md_that_imports_agents_md_keeps_it(self):
        """Polyplastic_HR_AI's shape: CLAUDE.md is a pointer to AGENTS.md, which holds every rule,
        and the files are hidden from git by .git/info/exclude."""
        self.write("CLAUDE.md", "Project rules are in AGENTS.md. Read them whole before any task.\n\n"
                                "@AGENTS.md\n")
        self.write("AGENTS.md", rules_of(15028))
        self.write(".claude/settings.json", '{"attribution": {"commit": "", "pr": ""}}\n')
        self.commit("instructions")
        exclude = Path(git(["rev-parse", "--git-common-dir"], self.repo))
        exclude = (exclude if exclude.is_absolute() else self.repo / exclude) / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write("/AGENTS.md\n/CLAUDE.md\n/.claude/\n")

        out = self.adopt()
        self.assertNotOfferedForExclusion(out, "AGENTS.md")
        self.assertNotIn("AGENTS.md", out, "the project's own instructions were named a conflict")

    def test_agents_md_beside_claude_md_is_not_offered(self):
        """mtc_media_direct's shape: a CLAUDE.md under the trim line and a larger AGENTS.md."""
        self.write("CLAUDE.md", rules_of(5536))
        self.write("AGENTS.md", rules_of(9922))
        self.write(".claude/settings.json",
                   '{"enabledPlugins": {"claude-bestpractice@claude-bestpractice": false}}\n')
        self.write(".claude/settings.local.json", '{"permissions": {"allow": ["Bash(git checkout *)"]}}\n')
        self.commit("instructions")

        out = self.adopt()
        self.assertNotOfferedForExclusion(out, "AGENTS.md")
        self.assertNotIn("AGENTS.md", out, "the project's own instructions were named a conflict")

    def test_agents_md_alone_is_not_offered(self):
        """No CLAUDE.md: Claude Code loads AGENTS.md as the project's instructions by default."""
        self.write("AGENTS.md", rules_of(4000))
        self.commit("instructions")

        out = self.adopt("--dry-run")
        self.assertNotOfferedForExclusion(out, "AGENTS.md")
        self.assertNotIn("AGENTS.md", out, "the project's own instructions were named a conflict")


class TestAdoptNeverExcludesAClaudeMd(AdoptCase):
    def test_a_large_claude_md_is_told_to_trim_and_never_excluded(self):
        """Over the 8,000-byte line the project's CLAUDE.md is a cost to cut, never a file to drop."""
        self.write("CLAUDE.md", rules_of(9000))
        self.commit("instructions")

        out = self.adopt()
        self.assertNotOfferedForExclusion(out, "CLAUDE.md")
        lines = out.splitlines()
        about = [" ".join(lines[at:at + 2]) for at, line in enumerate(lines) if "CLAUDE.md" in line]
        self.assertIn("trim", " ".join(about), f"the advice to trim it went:\n{out}")

    def test_the_founders_own_claude_md_is_not_offered(self):
        """~/.claude/CLAUDE.md is the founder's own instructions in every project."""
        home = self.tmp / "home"
        (home / ".claude").mkdir(parents=True)
        (home / ".claude" / "CLAUDE.md").write_text(rules_of(3000), encoding="utf-8")

        out = self.adopt(home=home)
        self.assertNotOfferedForExclusion(out, "CLAUDE.md")


class TestNothingClaudeCodeLoadsIsMarkedExclude(RepoCase):
    """Every instruction file Claude Code 2.1.336 loads, at once, read off `conflicts` itself."""

    LOADED = ("AGENTS.md", ".claude/AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md",
              ".claude/rules/testing.md")

    def test_no_file_claude_code_loads_is_marked_exclude(self):
        from claude_bestpractice import conflicts

        for rel in self.LOADED:
            self.write(rel, rules_of(9000))
        self.commit("instructions")
        home = self.tmp / "home"
        (home / ".claude" / "rules").mkdir(parents=True)
        (home / ".claude" / "CLAUDE.md").write_text(rules_of(3000), encoding="utf-8")
        (home / ".claude" / "rules" / "mine.md").write_text(rules_of(3000), encoding="utf-8")

        with mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}):
            found = conflicts.detect(self.ctx())
        excluded = [str(c) for c in found if c.action == "exclude"]
        self.assertEqual([], excluded)
        self.assertEqual({}, conflicts.exclusion_settings(found))


if __name__ == "__main__":
    unittest.main()
