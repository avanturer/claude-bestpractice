"""Card 0133, criterion 4, with the pick made a second after the commits it copies.

`git cherry-pick` in the same second as the commit it copies, onto the same parent, under the
same name, writes that very commit: the same sha, so the session's branch is then a fast-forward
onto the copied branch, which no card names, and git cannot tell it from a backup branch at the
session's own commit (criterion 5). A second later the pick is a commit of its own whose patch id
another branch holds, which is what a cherry-pick reads as here.
"""

from __future__ import annotations

import time

from helpers import git

from test_what_a_merge_brings_is_not_what_the_session_wrote import ITS_OWN, PICKED, MergeCase


class TestAPickUnderAnotherSha(MergeCase):
    def test_a_pick_a_second_later_goes_on_no_card(self):
        a = self.holds("card A: the release notes", "release/v1", ITS_OWN)
        copied = git(["rev-list", "--reverse", "main..fix/c"], self.repo).split()
        time.sleep(1.1)

        self.in_the_session("git", "cherry-pick", f"{copied[0]}^..{copied[-1]}")
        made = git(["rev-list", "--reverse", "main..HEAD"], self.repo).split()
        proc = self.finished()

        self.assertFalse(set(made) & set(copied), "the pick wrote the copied commits themselves")
        self.assertEqual({ITS_OWN}, self.paths_of(a), proc.stderr)
        for rel in PICKED:
            self.assertEqual([], self.cards_naming(rel), rel)


if __name__ == "__main__":
    import unittest

    unittest.main()
