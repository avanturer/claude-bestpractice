"""An agent whose own definition lists no tool but the web's reads no tree (#378, decision 0107).

Such an agent is sent to the web, not to make or judge the change, so `subagent-brief` does not
hand it the founder's words. Read off the definition's `tools:`, the way Claude Code reads it.
"""

from __future__ import annotations

import os
from unittest import mock

from helpers import REPO_ROOT
from test_subagents import SpawnCase

from vibecode_bestway import subagents

RESEARCHER = "vibecode-bestway:web-researcher"


class TestOnlyAnAgentThatCannotReadTheTreeReadsNone(SpawnCase):
    def counted_as_research(self, definition: str | None, kind: str = "helper") -> bool:
        if definition is not None:
            self.write(f".claude/agents/{kind}.md", definition)
        return subagents.reads_no_tree(self.ctx(), kind)

    def test_a_definition_that_names_no_tools_has_them_all(self):
        self.assertFalse(self.counted_as_research("---\nname: helper\nmodel: haiku\n---\nHelp.\n"))

    def test_one_tool_that_reads_files_counts_it_with_the_tree(self):
        self.assertFalse(self.counted_as_research(
            "---\nname: helper\nmodel: haiku\ntools: WebSearch, Read\n---\nHelp.\n"))
        self.assertFalse(self.counted_as_research(
            "---\nname: helper\nmodel: haiku\ntools: WebFetch, Bash\n---\nHelp.\n"))

    def test_a_built_in_agent_has_no_definition_to_say_so(self):
        for kind in ("general-purpose", "Explore", "Plan", "fork"):
            self.assertFalse(subagents.reads_no_tree(self.ctx(), kind), kind)

    def test_the_tools_listed_on_lines_of_their_own_are_read(self):
        self.assertTrue(self.counted_as_research(
            "---\nname: helper\nmodel: haiku\ntools:\n  - WebSearch\n  - \"WebFetch\"\n---\nHelp.\n"))
        self.assertFalse(self.counted_as_research(
            "---\nname: helper\nmodel: haiku\ntools:\n  - WebSearch\n  - Grep\n---\nHelp.\n"))

    def test_a_bracketed_list_is_read(self):
        self.assertTrue(self.counted_as_research(
            "---\nname: helper\nmodel: haiku\ntools: [WebSearch, mcp__exa__web_search_exa]\n---\nH.\n"))

    def test_a_tools_line_in_the_body_is_not_the_definitions(self):
        self.assertFalse(self.counted_as_research(
            "---\nname: helper\nmodel: haiku\n---\ntools: WebSearch\n"))

    def test_the_researcher_this_plugin_ships_reads_no_tree(self):
        with mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_ROOT": str(REPO_ROOT / "plugin")}):
            self.assertTrue(subagents.reads_no_tree(self.ctx(), RESEARCHER))
