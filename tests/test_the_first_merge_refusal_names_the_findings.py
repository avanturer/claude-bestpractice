"""The first merge refusal names every condition one `+merge` answers (card 0157).

Live in fuddy on 05.12: a merge of #1354 was refused at 00:39:24 for want of `+merge`, the
founder answered at 00:46:19, and a second refusal at 00:46:21 named the Makefile change and asked
for `+merge` again after that warning: a second round trip, because the final check ran only
once the word was found. The word must still come after the warning it answers; what changes is
that the first refusal is that warning.
"""

from __future__ import annotations

import unittest

from test_a_merge_is_judged_by_its_diff import DiffCase

from claude_bestpractice import mergecheck, pullrequest


class TheFirstRefusalNamesTheFindings(DiffCase):
    def unaccepted(self, files: dict[str, str]) -> None:
        """`DiffCase.ready` without the founder's word."""
        self.start()
        for rel, text in files.items():
            self.write(rel, text)
        self.commit("the work")
        self.green()
        self.open_a_pr()

    def test_a_refusal_for_no_word_lists_what_decides_green(self):
        self.unaccepted({"src/app.py": "x = 1\n", "Makefile": "check:\n\ttrue\n"})
        said = self.refused()
        self.assertIn("no `+merge`", said)
        self.assertIn(pullrequest.DECIDES_GREEN + "Makefile", said)

    def test_one_word_after_it_merges(self):
        """The founder's one answer to the first refusal is the answer to the finding too."""
        self.unaccepted({"src/app.py": "x = 1\n", "Makefile": "check:\n\ttrue\n"})
        self.refused()
        self.accept()
        self.assert_merges()

    def test_a_word_before_the_warning_still_does_not_answer_it(self):
        """Said before the finding was shown, the word covers the merge and not the finding."""
        self.unaccepted({"src/app.py": "x = 1\n", ".github/workflows/ci.yml": "on: push\n"})
        self.accept()
        said = self.refused()
        self.assertIn(pullrequest.DECIDES_GREEN, said)
        self.accept()
        self.assert_merges()

    def test_the_sessions_own_items_are_listed_as_its_own(self):
        """A review the session owes is named in the first refusal, and not as the founder's."""
        self.unaccepted({"src/app.py": "".join(f"v_{n} = {n}\n" for n in range(120))})
        said = self.refused()
        self.assertIn(mergecheck.UNREVIEWED, said)

    def test_with_nothing_found_the_refusal_is_as_it_was(self):
        self.unaccepted({"src/app.py": "x = 1\n"})
        said = self.refused()
        self.assertIn("no `+merge`", said)
        self.assertNotIn("The final check found", said)


if __name__ == "__main__":
    unittest.main()
