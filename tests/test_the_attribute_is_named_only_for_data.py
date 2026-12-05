"""A refusal names the `.gitattributes` attribute only for a data file, and a pull request's own
`.gitattributes` change does not leave out what it changes (card 0196, decision 0014).

The review of card 0196 found that every refusal over the short path named
`linguist-generated`/`linguist-documentation`, so 500 lines of `src/app.py` told the session how
to skip review for ordinary code, and the session acts on what a refusal says. The attribute is
named only for the biggest files that are data; a pull request that adds the line leaving out a
file it changes takes the full path all the same.
"""

from __future__ import annotations

from test_a_merge_is_judged_by_its_diff import DiffCase

from claude_bestpractice import mergecheck

RECORD = "docs/live-records/2026-12-05/tools-list.json"


def code(count: int) -> str:
    return "".join(f"value_{n} = {n}\n" for n in range(count))


def json_lines(count: int) -> str:
    return "[\n" + "".join(f'  {{"name": "tool_{n}"}},\n' for n in range(count - 2)) + "]\n"


class TestTheAttributeIsNamedOnlyForData(DiffCase):
    def test_code_past_the_short_path_is_refused_without_the_attribute(self):
        self.ready({"src/app.py": code(500)})
        said = self.refused()
        self.assertIn(mergecheck.UNREVIEWED, said)
        self.assertIn("src/app.py (500)", said)
        self.assertNotIn("linguist-", said)
        self.assertNotIn(".gitattributes", said)

    def test_a_recorded_answer_past_the_short_path_is_refused_with_the_attribute(self):
        self.ready({RECORD: json_lines(1115), "src/app.py": code(20)})
        said = self.refused()
        self.assertIn(mergecheck.UNREVIEWED, said)
        self.assertIn(f"{RECORD} is data", said)
        self.assertIn("linguist-documentation", said)
        self.assertNotIn("src/app.py is data", said)

    def test_a_pull_request_leaving_out_its_own_code_takes_the_full_path(self):
        self.ready({".gitattributes": "src/app.py linguist-documentation\n", "src/app.py": code(500)})
        said = self.refused()
        self.assertIn(mergecheck.UNREVIEWED, said)
        self.assertIn(f"{mergecheck._SELF_LEFT_OUT} (src/app.py)", said)

    def test_a_short_pull_request_leaving_out_its_own_code_takes_the_full_path(self):
        self.ready({".gitattributes": "src/** linguist-generated\n", "src/app.py": code(5)})
        self.assertIn(mergecheck._SELF_LEFT_OUT, self.refused())

    def test_a_gitattributes_line_for_files_it_does_not_change_takes_the_short_path(self):
        self.ready({".gitattributes": "vendor/** linguist-vendored\n", "src/app.py": code(5)})
        self.assert_merges()
