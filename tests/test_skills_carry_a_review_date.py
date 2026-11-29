"""A skill says when it was last checked, and one past its recheck date is named (#365).

`landing-not-slop` said glassmorphism "dates a page instantly" a year after Apple made Liquid
Glass the navigation layer of its platforms. The file had not changed; the world had.
"""

from __future__ import annotations

import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from claude_bestpractice import skills

TODAY = datetime.date(2026, 11, 14)

# The packs this marketplace lists beside the plugin, in this checkout.
PACKS = Path(__file__).resolve().parent.parent / "packs"


def skill_file(folder: Path, name: str, frontmatter: str) -> Path:
    path = folder / name / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(f"---\nname: {name}\ndescription: test\n{frontmatter}---\n\n# Body\n")
    return path


class TestTheFrontmatterIsRead(unittest.TestCase):
    def test_a_key_under_metadata_is_named_through_it(self):
        fields = skills.meta('---\nname: x\nmetadata:\n  reviewed: "2026-11-14"\n'
                             "  recheck-after-days: '120'\n---\nbody")
        self.assertEqual("2026-11-14", fields["metadata.reviewed"])
        self.assertEqual("120", fields["metadata.recheck-after-days"])
        self.assertEqual("x", fields["name"])

    def test_a_block_scalar_is_skipped_not_misread(self):
        fields = skills.meta("---\ndescription: |\n  reviewed: 2020-01-01\nname: y\n---\n")
        self.assertNotIn("description", fields)
        self.assertNotIn("description.reviewed", fields)
        self.assertEqual("y", fields["name"])

    def test_no_frontmatter_is_no_fields(self):
        self.assertEqual({}, skills.meta("# just a heading\n"))


class TestEveryShippedSkillIsDated(unittest.TestCase):
    def test_each_says_when_it_was_checked(self):
        """The plugin's own and every pack's."""
        shipped = [skill.path for skill in skills.ours()] + sorted(PACKS.glob("*/skills/*/SKILL.md"))
        self.assertTrue(len(shipped) > len(skills.ours()), "no pack skill was found")
        for path in shipped:
            self.assertEqual([], skills.malformed(path, datetime.date.today()), path)

    def test_the_glass_row_follows_the_platform(self):
        """The row that contradicted Apple's guidance tells functional glass from glass on
        every surface, keeps a solid fallback, and is marked as a verdict about the year."""
        text = (PACKS / "design" / "skills" / "landing-not-slop" / "SKILL.md"
                ).read_text(encoding="utf-8")
        self.assertNotIn("dates a page instantly", text)
        row = next(line for line in text.splitlines() if line.startswith("| Glass on every"))
        self.assertIn("†", row)
        self.assertIn("Reduce Transparency", row)
        self.assertIn("navigation", row)


class TestTheFrontmatterIsYaml(unittest.TestCase):
    """`meta` reads more than YAML does: seven pack skills carried a description Claude Code
    2.1.332 could not parse, and it loaded each with every field dropped."""

    def test_an_unquoted_colon_is_refused(self):
        self.assertTrue(skills.not_yaml("---\nname: v\ndescription: Make video: clips\n---\n"))

    def test_an_indicator_is_refused(self):
        self.assertTrue(skills.not_yaml("---\ndescription: *star\n---\n"))
        self.assertTrue(skills.not_yaml("---\ndescription: @at # with a comment\n---\n"))

    def test_a_flow_collection_and_a_comment_are_yaml(self):
        """Named, they were advised into quotes, which make `[Read, Grep]` a string. Read as YAML
        reads them: a comment is no part of the value, and a list is skipped."""
        text = ("---\nname: v\nallowed-tools: [Read, Grep]\nshape: {a: 1}\n"
                "license: MIT # see LICENSE\ndescription: a # b\n"
                'metadata:\n  tags: [x, y]\n  reviewed: "2026-11-14" # checked\n---\n')
        self.assertEqual([], skills.not_yaml(text))
        fields = skills.meta(text)
        self.assertEqual("MIT", fields["license"])
        self.assertEqual("a", fields["description"])
        self.assertEqual("2026-11-14", fields["metadata.reviewed"])
        self.assertNotIn("allowed-tools", fields)
        self.assertNotIn("metadata.tags", fields)

    def test_a_value_that_only_opens_on_a_bracket_is_refused(self):
        """`[Beta] Weekly reports` is no list: YAML refuses it, and the skill loads bare."""
        for value in ("[Beta] Weekly reports", "{x} thing"):
            with self.subTest(value=value):
                self.assertTrue(skills.not_yaml(f"---\nname: v\ndescription: {value}\n---\n"))

    def test_a_value_the_vendor_wrote_reads_back_as_it_was(self):
        """`tools/vendor_skill.py` writes a description with `json.dumps`, which escapes `"` and
        `\\`: read with only its outer quotes cut, it came back with the backslashes."""
        said = 'say "hi" to C:\\temp\\ — then: go\tnow'
        text = (f"---\nname: v\ndescription: {json.dumps(said, ensure_ascii=False)}\n"
                "other: 'it''s'\n---\n")
        self.assertEqual([], skills.not_yaml(text))
        self.assertEqual(said, skills.meta(text)["description"])
        self.assertEqual("it's", skills.meta(text)["other"])

    def test_quoted_block_and_map_values_pass(self):
        text = ('---\nname: v\ndescription: "Make video: clips"\nother: \'a: b\'\n'
                'body: |\n  free: text\nmetadata:\n  reviewed: "2026-11-14"\n---\n')
        self.assertEqual([], skills.not_yaml(text))

    def test_the_vendor_writes_a_description_quoted(self):
        source = (Path(__file__).resolve().parent.parent / "tools" / "vendor_skill.py"
                  ).read_text(encoding="utf-8")
        self.assertIn("json.dumps(entry['description']", source)


class TestADateIsHeldToItsFormat(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp())

    def test_a_skill_with_no_date_is_refused(self):
        path = skill_file(self.folder, "a", "")
        self.assertTrue(skills.malformed(path, TODAY))

    def test_a_date_nobody_could_have_checked_on_is_refused(self):
        path = skill_file(self.folder, "b", 'metadata:\n  reviewed: "2027-01-01"\n')
        self.assertIn("in the future", skills.malformed(path, TODAY)[0])

    def test_a_recheck_that_is_not_a_number_of_days_is_refused(self):
        path = skill_file(self.folder, "c",
                          'metadata:\n  reviewed: "2026-01-01"\n  recheck-after-days: "soon"\n')
        self.assertTrue(skills.malformed(path, TODAY))

    def test_a_well_dated_skill_passes(self):
        path = skill_file(self.folder, "d",
                          'metadata:\n  reviewed: "2026-01-01"\n  recheck-after-days: "90"\n')
        self.assertEqual([], skills.malformed(path, TODAY))


class TestAStaleSkillIsNamed(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp())
        skill_file(self.folder, "trends", 'metadata:\n  reviewed: "2026-01-01"\n'
                                          '  recheck-after-days: "120"\n')
        skill_file(self.folder, "principles", 'metadata:\n  reviewed: "2020-01-01"\n')
        skill_file(self.folder, "current", 'metadata:\n  reviewed: "2026-11-01"\n'
                                         '  recheck-after-days: "120"\n')
        patched = mock.patch.object(skills, "SHIPPED", self.folder)
        patched.start()
        self.addCleanup(patched.stop)

    def test_only_the_one_past_its_date_is_due(self):
        self.assertEqual(["trends"], [skill.name for skill in skills.overdue(skills.ours(), TODAY)])

    def test_a_skill_on_no_outside_facts_never_ages(self):
        principles = next(skill for skill in skills.ours() if skill.name == "principles")
        self.assertIsNone(principles.due())

    def test_status_names_it_with_its_dates(self):
        said = skills.overdue_line(TODAY)
        self.assertIn("trends (reviewed 2026-01-01, due 2026-05-01)", said)
        self.assertNotIn("principles", said)
        self.assertNotIn("current (", said)

    def test_nothing_is_said_when_nothing_is_due(self):
        self.assertEqual("", skills.overdue_line(datetime.date(2026, 2, 1)))
