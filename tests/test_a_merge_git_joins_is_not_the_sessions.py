"""Card 0133: a file git merges cleanly from two branches is not what the session wrote.

Every card of this repository writes CHANGELOG.md. Two branches merged one after the other, one
adding a line at the top of such a file and the other at its end, leave a merge result that
differs from every parent in it, though git joined it with no hand on it: the review of 6972411
found it read as a conflict the session resolved, and filed on the card the session held. The
file here is a registry of source, as CHANGELOG.md is exempt from the board by default.
"""

from __future__ import annotations

from helpers import add_origin, git

from test_gates import GateCase
from test_what_a_merge_brings_is_not_what_the_session_wrote import ITS_OWN, MergeCase

JOINED = "src/registry.py"
NOTES = [f"ENTRY_{n} = {n}" for n in range(1, 21)]


class TestTwoMergesIntoOneFile(MergeCase):
    """main carries a 20-line registry; fix/b writes a line at its top, fix/c at its end."""

    def setUp(self) -> None:
        GateCase.setUp(self)
        self.write(ITS_OWN, "notes\n")
        self.write(JOINED, "\n".join(NOTES) + "\n")
        self.commit("a project to work on")
        add_origin(self.repo, self.tmp)
        for branch, rel, notes in (("fix/b", "b.py", ["B = 1", *NOTES]),
                                   ("fix/c", "c.py", [*NOTES, "C = 1"])):
            git(["switch", "-q", "-c", branch, "main"], self.repo)
            self.write(rel, f"# {branch}\n")
            self.write(JOINED, "\n".join(notes) + "\n")
            self.commit(f"{branch}: its work and its line")
        git(["switch", "-q", "-c", "release/v1", "main"], self.repo)
        self.start()

    def test_a_file_both_merges_wrote_is_on_no_card_of_the_session(self):
        a = self.holds("card A: the release notes", "release/v1", ITS_OWN)

        self.in_the_session("git", "merge", "--no-ff", "-m", "Merge fix/b", "fix/b")
        self.in_the_session("git", "merge", "--no-ff", "-m", "Merge fix/c", "fix/c")
        proc = self.finished()

        joined = (self.repo / JOINED).read_text()
        self.assertTrue(joined.startswith("B = 1") and joined.endswith("C = 1\n"), joined)
        self.assertEqual({ITS_OWN}, self.paths_of(a), proc.stderr)


if __name__ == "__main__":
    import unittest

    unittest.main()
