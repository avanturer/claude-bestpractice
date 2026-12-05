"""A recorded data file is left out of the lines of logic by what it is, never by its folder (card
0196, issue #520, decision 0133).

you_kassa_mcp's #91 changed documents and `docs/live-records/.../tools-list.json`, a server's
recorded `tools/list` answer, and the merge gate refused it as 1115 lines of logic. A folder name
decides nothing (fuddy keeps its article tools under `docs/`): the repository marks such a file
`linguist-documentation` in `.gitattributes`, as it marks one `linguist-generated`; JSON Lines are a
data table by their extension; a JSON config at the root still decides behaviour. The refusal names
the files that gave the most lines and the `.gitattributes` line that leaves one out.
"""

from __future__ import annotations

from helpers import git
from test_a_merge_is_judged_by_its_diff import DiffCase

from claude_bestpractice import mergecheck, pullrequest

RECORD = "docs/live-records/2026-12-05/tools-list.json"


def json_lines(count: int) -> str:
    return "[\n" + "".join(f'  {{"name": "tool_{n}"}},\n' for n in range(count - 2)) + "]\n"


class TestARecordedDataFileIsNotLogic(DiffCase):
    def counted(self) -> int:
        ctx = self.ctx()
        record = pullrequest.outstanding(ctx)[0]
        return mergecheck.logic_lines(ctx, mergecheck._diff_of(ctx, record, "main", "feat/x"))

    def on_the_trunk(self, rel: str, text: str) -> None:
        """`rel` committed on main and the branch brought up to it: the trunk's, not the pull
        request's (a pull request's own `.gitattributes` change takes the full path)."""
        git(["checkout", "-q", "main"], self.repo)
        self.write(rel, text)
        self.commit(f"add {rel}")
        git(["checkout", "-q", "feat/x"], self.repo)
        git(["merge", "-q", "--ff-only", "main"], self.repo)

    def test_a_file_the_repository_marks_documentation_counts_nothing(self):
        self.on_the_trunk(".gitattributes", "docs/live-records/** linguist-documentation\n")
        self.ready({RECORD: json_lines(1115), "docs/guide.md": "# Guide\n" * 40})
        self.assertEqual(0, self.counted())
        self.assert_merges()

    def test_json_lines_are_a_data_table(self):
        self.ready({"docs/live-records/calls.jsonl": '{"a": 1}\n' * 300,
                    "data/events.ndjson": '{"b": 2}\n' * 300, "src/app.py": "x = 1\n"})
        self.assertEqual(1, self.counted())

    def test_code_under_docs_with_no_attribute_counts(self):
        self.ready({"docs/tools/x.py": "".join(f"value_{n} = {n}\n" for n in range(150))})
        self.assertEqual(150, self.counted())

    def test_a_json_config_at_the_root_counts(self):
        self.ready({"plugin.json": json_lines(120), "package.json": json_lines(30)})
        self.assertEqual(150, self.counted())

    def test_the_refusal_names_the_biggest_files_and_the_attribute_that_leaves_one_out(self):
        self.ready({RECORD: json_lines(1115), "src/app.py": "x = 1\n" * 20})
        said = self.refused()
        self.assertIn(mergecheck.UNREVIEWED, said)
        self.assertIn(f"{RECORD} (1115)", said)
        self.assertLess(said.index(RECORD), said.index("src/app.py (20)"))
        self.assertIn("linguist-documentation", said)
        self.assertIn("linguist-generated", said)
