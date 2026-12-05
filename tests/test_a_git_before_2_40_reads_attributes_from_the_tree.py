"""Whether this git's `check-attr` takes `--source` is read from `git version` (card 0196).

Review of 61af7709: nothing tested the comparison in `_attributes_at_a_revision`, and a body of
`return True` passed every test. A git before 2.40 given `--source` fails, so a wrong yes makes
both reads of `_left_out_by_itself` come back empty and a pull request exempting its own code
passes in silence; an answer that is not a version is taken to lack it.
"""

from __future__ import annotations

import unittest
from unittest import mock

from claude_bestpractice import mergecheck

SAID = {
    "git version 2.39.3 (Apple Git-146)": False,
    "git version 2.39.5": False,
    "git version 1.99.0": False,
    "git version 2.40.0": True,
    "git version 2.53.0": True,
    "git version 3.0.0": True,
    "git version 10.0.0": True,
    "garbage": False,
    "": False,
    None: False,
}


class TestAGitBefore240ReadsAttributesFromTheTree(unittest.TestCase):
    def test_the_version_decides(self):
        for said, takes_source in SAID.items():
            with self.subTest(said=said):
                with mock.patch.object(mergecheck, "_git", return_value=said) as git:
                    self.assertIs(mergecheck._attributes_at_a_revision(mock.sentinel.ctx),
                                  takes_source)
                git.assert_called_once_with(mock.sentinel.ctx, ["version"])


if __name__ == "__main__":
    unittest.main()
