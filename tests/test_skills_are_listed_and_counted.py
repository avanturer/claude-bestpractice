"""What `claude-bp skills` keeps of the skill health check: the plain listing (decision 0141).

A read is counted only for a skill a session here can load, under the name it loads by, and each
loadable skill is listed with its source and how it was read (#364).
"""

from __future__ import annotations

from claude_bestpractice import skills, skilluse

from test_gates import GateCase


class SkillsHereCase(GateCase):
    def skill(self, name: str, text: str) -> None:
        self.write(f".claude/skills/{name}/SKILL.md", text)


class TestAReadIsCountedForASkillThatLoads(SkillsHereCase):
    def test_a_read_of_a_copy_nothing_lists_counts_nothing(self):
        """`packs/growth/skills/aso/SKILL.md` read here: only `growth:aso` loads."""
        self.write("packs/growth/skills/aso/SKILL.md", "---\nname: aso\n---\nList it.\n")
        skilluse.read_directly(self.ctx(), str(self.repo / "packs/growth/skills/aso/SKILL.md"))
        self.assertEqual({}, skilluse.counts(self.ctx()))
        self.assertEqual([], skilluse.vanished(self.ctx(), skills.inventory(self.repo)))

    def test_another_trees_copy_of_a_listed_skill_counts_under_its_name(self):
        self.skill("deploy", "---\nname: deploy\n---\nShip it.\n")
        elsewhere = self.tmp / "other-tree" / ".claude" / "skills" / "deploy" / "SKILL.md"
        elsewhere.parent.mkdir(parents=True)
        elsewhere.write_text("---\nname: deploy\n---\nShip it.\n")
        skilluse.read_directly(self.ctx(), str(elsewhere))
        self.assertEqual({"deploy": (0, 1)}, skilluse.counts(self.ctx()))


class TestEverySkillIsListedWithWhereFromAndHowRead(SkillsHereCase):
    def test_each_line_names_the_skill_its_source_and_its_counts(self):
        self.skill("deploy", "---\nname: deploy\n---\nShip it.\n")
        skilluse.used(self.ctx(), "deploy")
        lines = skilluse.inventory_lines(self.ctx(), self.tmp / "home")
        line = next(line for line in lines if line.startswith("deploy"))
        self.assertIn("project", line)
        self.assertIn("used 1, read by file 0", line)
