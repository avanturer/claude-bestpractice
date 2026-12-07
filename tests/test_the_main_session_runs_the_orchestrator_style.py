"""The plugin forces its Orchestrator output style on the main session of every project (card 0232).

Measured 07.12 on one card, A/B: without the style the main session wrote all the code itself (0
agents); with it 3 of 3 sessions handed the code to the implementer or the planner. Claude Code
finds `plugin/output-styles/` with no manifest entry and applies a style marked
`force-for-plugin: true`; `keep-coding-instructions: true` keeps its own coding guidance beside it.
The body names the agents it hands work to, so a rename of one of them shows here.
"""

from __future__ import annotations

import unittest

from helpers import REPO_ROOT

STYLE = REPO_ROOT / "plugin" / "output-styles" / "orchestrator.md"


def split(text: str) -> tuple[dict[str, str], str]:
    """The frontmatter's top-level keys and the body after it."""
    if not text.startswith("---\n"):
        return {}, text
    head, _, body = text[4:].partition("\n---\n")
    meta = {}
    for line in head.splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.startswith(" "):
            meta[key.strip()] = value.strip()
    return meta, body


class TestTheOrchestratorStyle(unittest.TestCase):
    def setUp(self):
        self.assertTrue(STYLE.is_file(), f"{STYLE} is missing")
        self.meta, self.body = split(STYLE.read_text(encoding="utf-8"))

    def test_its_frontmatter_forces_it_and_keeps_the_coding_instructions(self):
        self.assertEqual(self.meta.get("name"), "Orchestrator")
        self.assertEqual(self.meta.get("force-for-plugin"), "true")
        self.assertEqual(self.meta.get("keep-coding-instructions"), "true")
        self.assertTrue(self.meta.get("description"))

    def test_its_body_names_every_agent_it_hands_work_to(self):
        for agent in ("bestpractice:planner", "bestpractice:implementer",
                      "bestpractice:independent-reviewer", "Explore",
                      "bestpractice:web-researcher"):
            self.assertIn(agent, self.body)

    def test_every_plugin_agent_it_names_exists(self):
        for name in ("planner", "implementer", "independent-reviewer", "web-researcher"):
            self.assertTrue((REPO_ROOT / "plugin" / "agents" / f"{name}.md").is_file(), name)


if __name__ == "__main__":
    unittest.main()
