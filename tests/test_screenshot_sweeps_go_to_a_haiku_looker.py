"""Screenshot sweeps go to a Haiku looker the image-budget refusal names (card 0215).

A/B 05.12: with the image budget alone, Sonnet main sessions handed screenshot checks to agents
they chose themselves, general-purpose on Opus, three fresh ones a run: $4.68 against $1.97
without the budget, $3.20 of it the agents'. `plugin/agents/looker.md` is pinned to Haiku, reads
and renders but writes nothing, and answers in text; the refusal names it and says to continue
the same one with SendMessage rather than start another.
"""

from __future__ import annotations

import json
import re
import unittest

from helpers import BIN

from test_the_main_session_keeps_its_work_for_agents import PNG, _Main

LOOKER = BIN.parent / "agents" / "looker.md"


def front_and_body() -> tuple[dict[str, str], str]:
    _, front, body = LOOKER.read_text(encoding="utf-8").split("---", 2)
    fields = {key.strip(): value.strip() for key, _, value in
              (line.partition(":") for line in front.splitlines()) if key.strip()}
    return fields, body


class TestTheLookerDefinition(unittest.TestCase):
    def test_it_runs_on_haiku_and_can_write_nothing(self):
        fields, _ = front_and_body()
        self.assertEqual("looker", fields.get("name"))
        self.assertEqual("haiku", fields.get("model"))
        tools = {name.strip() for name in fields.get("tools", "").split(",") if name.strip()}
        self.assertEqual({"Read", "Bash", "Glob"}, tools)

    def test_its_description_is_short(self):
        """The Agent tool lists every agent's description on every turn of every chat, and the
        plugin's always-on cap (`make budget`) left eight words: how to reuse it is the refusal's
        to say, not the description's."""
        description = front_and_body()[0].get("description", "")
        self.assertLessEqual(len(description.split()), 8, description)
        self.assertIn("screenshots", description)
        self.assertIn("text", description)

    def test_it_answers_in_text_and_never_with_the_images(self):
        body = front_and_body()[1]
        self.assertIn("text only", body)
        self.assertRegex(body, r"Never (attach|paste)[^.]*images")
        self.assertTrue(re.search(r"one line per defect", body), body)


class TestTheRefusalNamesTheLooker(_Main):
    def test_the_fifth_image_is_sent_to_the_looker_and_the_next_round_to_the_same_one(self):
        shots = []
        for n in range(5):
            path = self.tmp / f"shot-{n}.png"
            path.write_bytes(PNG)
            shots.append(path)
        self.founder_says("проверь все страницы скриншотами")
        for path in shots[:4]:
            self.assertNotEqual("deny", self.decision(self.call("Read", {"file_path": str(path)})))
        proc = self.call("Read", {"file_path": str(shots[4])})
        self.assertEqual("deny", self.decision(proc), proc.stdout + proc.stderr)
        reason = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("bestpractice:looker", reason)
        self.assertIn("SendMessage the same looker instead of starting a new one", reason)


if __name__ == "__main__":
    unittest.main()
