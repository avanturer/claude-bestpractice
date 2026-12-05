"""Every role of the plugin names its model, so the founder's CLAUDE_CODE_SUBAGENT_MODEL never
decides one (card 0114).

Claude Code takes a subagent's model from the call's `model`, then the definition's `model`,
then `CLAUDE_CODE_SUBAGENT_MODEL`, then the session's own (env-vars reference: "Two sources take
precedence over it: a model Claude passes when it spawns the agent, and a `model` field in the
agent's definition", 2.1.251+). The founder's settings set that variable to `opus`, so a role
whose definition named none would run on Opus whatever its work needs. Probe 02.12 under that
variable and a Sonnet chat: implementer, independent-reviewer and planner ran on Opus and
web-researcher on Sonnet, each as its definition names; general-purpose, which has no definition
of ours, ran on Opus until the hooks module named it Sonnet.
"""

from __future__ import annotations

import re
import unittest

from helpers import BIN

AGENTS = sorted((BIN.parent / "agents").glob("*.md"))


def model_of(path) -> str:
    front = path.read_text(encoding="utf-8").split("---", 2)[1]
    match = re.search(r"^model:[ \t]*(.*?)[ \t]*$", front, re.M)
    return match.group(1) if match else ""


class EveryRoleNamesItsModel(unittest.TestCase):
    # What goes into a branch, and what judges it, is written on Opus; reading the web on Sonnet
    # (decision 0118).
    MODELS = {"planner.md": "opus", "implementer.md": "opus",
              "independent-reviewer.md": "opus", "web-researcher.md": "sonnet",
              # Looking at screenshots and saying what is wrong, at a twentieth of Sonnet's price
              # (card 0215).
              "looker.md": "haiku"}

    def test_every_role_names_a_tier_claude_code_takes(self):
        from claude_bestpractice import spend

        tiers = {tier for tier, _ in spend.MODEL_TIERS}
        self.assertTrue(AGENTS, "no definitions found: the glob is broken")
        for path in AGENTS:
            with self.subTest(path.name):
                self.assertIn(model_of(path), tiers,
                              "no model named: CLAUDE_CODE_SUBAGENT_MODEL would decide this role")

    def test_each_role_runs_on_the_model_its_work_needs(self):
        self.assertEqual(sorted(self.MODELS), sorted(path.name for path in AGENTS),
                         "a role was added or removed: say here which model it runs on")
        for name, model in self.MODELS.items():
            with self.subTest(name):
                self.assertEqual(model, model_of(BIN.parent / "agents" / name))


if __name__ == "__main__":
    unittest.main()
