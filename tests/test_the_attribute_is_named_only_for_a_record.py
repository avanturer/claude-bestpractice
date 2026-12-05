"""The attribute is named only for a record-like data file, and a git that cannot read attributes
at a revision takes the full path for a `.gitattributes` change (card 0196).

Review of 4dd1b4ac: the hint called a root `package.json` (and `pom.xml`, `tsconfig.json`, any
config) data and told the session how to leave it out of review; it also said "a pull request that
adds the line is reviewed all the same", true only when that pull request changes the file the line
marks. On a git before 2.40 (`check-attr` with no `--source`) both reads of
`_left_out_by_itself` fell back to the tree checked out, so a pull request exempting its own code
passed in silence.
"""

from __future__ import annotations

from unittest import mock

from test_a_merge_is_judged_by_its_diff import DiffCase
from test_the_attribute_is_named_only_for_data import RECORD, code, json_lines

from claude_bestpractice import mergecheck, pullrequest

# A known config name anywhere, and any file at the repository root.
NOT_RECORDS = ("package.json", "web/package.json", "web/package-lock.json", "tsconfig.json",
           "app/tsconfig.base.json", "app/jest.config.json", "api/composer.json", "pom.xml",
           "svc/pom.xml", "android/app/src/main/AndroidManifest.xml", "mobile/app.json",
           "mobile/eas.json", "ext/manifest.json", "conf/settings.local.json", ".vscode/launch.json",
           "data.json")


class TestTheAttributeIsNamedOnlyForARecord(DiffCase):
    def test_a_root_package_json_is_no_data(self):
        self.ready({"package.json": json_lines(152)})
        said = self.refused()
        self.assertIn(mergecheck.UNREVIEWED, said)
        self.assertIn("package.json (152)", said)
        self.assertNotIn("linguist-", said)
        self.assertNotIn(".gitattributes", said)

    def test_a_config_anywhere_is_no_data(self):
        for path in NOT_RECORDS:
            with self.subTest(path=path):
                self.assertEqual("", mergecheck._left_out_hint({path: 500}))

    def test_a_recorded_answer_is_data_and_the_hint_says_when_the_line_counts(self):
        self.ready({RECORD: json_lines(1115), "package.json": json_lines(200)})
        said = self.refused()
        self.assertIn(f"{RECORD} is data", said)
        self.assertIn("linguist-documentation", said)
        self.assertNotIn("package.json is data", said)
        self.assertIn("the same pull request changes", said)


class TestAGitWithNoSourceTakesTheFullPath(DiffCase):
    def judged(self) -> mergecheck.Judged:
        """The merge judged in this process, where the git it asks can be made an old one."""
        return mergecheck.judge(self.ctx(), pullrequest.outstanding(self.ctx())[0], "main",
                                "feat/x", "s1", "")

    def test_a_gitattributes_change_that_cannot_be_compared_takes_the_full_path(self):
        self.ready({".gitattributes": "src/app.py linguist-documentation\n", "src/app.py": code(5)})
        with mock.patch.object(mergecheck, "_attributes_at_a_revision", return_value=False):
            said = "\n".join(self.judged().problems)
        self.assertIn(mergecheck.UNREVIEWED, said)
        self.assertIn(mergecheck._NOT_COMPARED, said)
        self.assertNotIn(mergecheck._SELF_LEFT_OUT, said)

    def test_with_no_gitattributes_change_the_short_path_stays(self):
        self.ready({"src/app.py": code(5)})
        with mock.patch.object(mergecheck, "_attributes_at_a_revision", return_value=False):
            self.assertEqual([], self.judged().problems)
