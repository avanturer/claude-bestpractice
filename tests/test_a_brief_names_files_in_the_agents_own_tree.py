"""The Orchestrator style tells the main session its briefs name files relative to the root.

Measured in the ror2_mods chat of 07-08.12.2026 (Claude Code 2.1.337, lite): Claude Code refused 35
commands and edits of the 9 implementers as aimed at the shared checkout. In every one of the 20
that named the shared checkout, its path came from the brief the main session wrote: 9 of 9 briefs
gave `C:\\claude-projects\\ror2_mods` as "Repository", one as the tree to work in, and that agent
edited the shared checkout's files 4 times and `cd`-ed there once. The plugin's own text named that
path only in the founder's-words line of the agent brief, which no agent acted on. The main session
did not know the implementer works in a tree of its own: the style it writes briefs under never said.
"""

from __future__ import annotations

import unittest

from helpers import REPO_ROOT

STYLE = REPO_ROOT / "plugin" / "output-styles" / "orchestrator.md"


class TestABriefNamesFilesInTheAgentsOwnTree(unittest.TestCase):
    def setUp(self):
        self.body = " ".join(STYLE.read_text(encoding="utf-8").split())

    def test_it_says_the_planner_and_the_implementer_work_in_a_tree_of_their_own(self):
        self.assertIn("work in a tree of their own", self.body)

    def test_it_says_a_brief_names_files_relative_to_the_repository_root(self):
        self.assertIn("relative to the repository root", self.body)

    def test_it_says_why_the_shared_checkouts_absolute_path_fails_them(self):
        self.assertIn("Claude Code refuses", self.body)


if __name__ == "__main__":
    unittest.main()
