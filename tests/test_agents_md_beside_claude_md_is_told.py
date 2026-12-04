"""A project with both CLAUDE.md and AGENTS.md that does not import it is told at a session's start
(card 0149).

Measured 04.12.2026 in mtc_media_direct: AGENTS.md, 9.9 KB of the project's rules for every AI agent,
beside a 5.5 KB CLAUDE.md that does not import it. Claude Code 2.1.336 loads AGENTS.md "by default
where the project has no CLAUDE.md"; its built-in `cc-plugin-agents-md` option `instructionFiles`
loads it beside CLAUDE.md, leaves it out, or drops the project's instructions. So every session there
ran without those rules and nobody was told. The plugin never rewrites a file the founder commits:
the session is told the exact edit and ships it as work.
"""

from __future__ import annotations

import json
import os
import unittest

from helpers import RepoCase

RULES = "# Rules for every agent\n\n- never push to main\n"
TOLD = "@AGENTS.md"


def options(mode: str, key: str = "instructionFiles") -> str:
    return json.dumps({"pluginConfigs": {"cc-plugin-agents-md@builtin": {"options": {key: mode}}}})


class AgentsMdCase(RepoCase):
    def start(self, env: dict | None = None) -> str:
        proc = self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                               "source": "startup"},
                             env={**os.environ, **env} if env else None)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def assertTold(self, body: str) -> None:
        about = [line for line in body.splitlines() if "AGENTS.md" in line]
        self.assertEqual(1, len(about), f"not one line about AGENTS.md:\n{body}")
        self.assertIn(TOLD, about[0], "the line does not give the edit")
        self.assertIn("CLAUDE.md", about[0])

    def assertNotTold(self, body: str) -> None:
        self.assertNotIn("AGENTS.md", body)


class TestAgentsMdLeftOutIsTold(AgentsMdCase):
    def test_claude_md_that_does_not_import_it(self):
        """mtc_media_direct's shape."""
        self.write("CLAUDE.md", "# Project\n\nBuild with make.\n")
        self.write("AGENTS.md", RULES)
        self.commit("instructions")
        self.assertTold(self.start())

    def test_a_claude_md_under_claude_dir(self):
        self.write(".claude/CLAUDE.md", "# Project\n")
        self.write("AGENTS.md", RULES)
        self.commit("instructions")
        self.assertTold(self.start())

    def test_the_option_set_to_its_default(self):
        self.write("CLAUDE.md", "# Project\n")
        self.write("AGENTS.md", RULES)
        self.write(".claude/settings.json", options("claude-md-or-agents-md"))
        self.commit("instructions")
        self.assertTold(self.start())


class TestAgentsMdLoadedIsNotTold(AgentsMdCase):
    def test_imported_by_claude_md(self):
        self.write("CLAUDE.md", "# Project\n\n@AGENTS.md\n")
        self.write("AGENTS.md", RULES)
        self.commit("instructions")
        self.assertNotTold(self.start())

    def test_imported_by_claude_dir_claude_md(self):
        self.write(".claude/CLAUDE.md", "See @../AGENTS.md\n")
        self.write("AGENTS.md", RULES)
        self.commit("instructions")
        self.assertNotTold(self.start())

    def test_imported_by_claude_local_md(self):
        self.write("CLAUDE.md", "# Project\n")
        self.write("CLAUDE.local.md", "@./AGENTS.md\n")
        self.write("AGENTS.md", RULES)
        self.commit("instructions")
        self.assertNotTold(self.start())

    def test_no_claude_md(self):
        """Claude Code loads AGENTS.md where the project has no CLAUDE.md."""
        self.write("AGENTS.md", RULES)
        self.commit("instructions")
        self.assertNotTold(self.start())

    def test_loaded_beside_by_project_settings(self):
        self.write("CLAUDE.md", "# Project\n")
        self.write("AGENTS.md", RULES)
        self.write(".claude/settings.json", options("claude-md-and-agents-md"))
        self.commit("instructions")
        self.assertNotTold(self.start())

    def test_left_out_on_purpose_by_local_settings(self):
        self.write("CLAUDE.md", "# Project\n")
        self.write("AGENTS.md", RULES)
        self.write(".claude/settings.local.json", options("claude-md"))
        self.commit("instructions")
        self.assertNotTold(self.start())

    def test_loaded_beside_by_the_founders_settings(self):
        self.write("CLAUDE.md", "# Project\n")
        self.write("AGENTS.md", RULES)
        self.commit("instructions")
        config = self.tmp / "config"
        config.mkdir()
        (config / "settings.json").write_text(options("claude-md-and-agents-md"), encoding="utf-8")
        self.assertNotTold(self.start({"CLAUDE_CONFIG_DIR": str(config)}))

    def test_the_older_option_name(self):
        """`projectInstructions` is honoured while `instructionFiles` is at its default."""
        self.write("CLAUDE.md", "# Project\n")
        self.write("AGENTS.md", RULES)
        self.write(".claude/settings.json", options("both", key="projectInstructions"))
        self.commit("instructions")
        self.assertNotTold(self.start())


if __name__ == "__main__":
    unittest.main()
