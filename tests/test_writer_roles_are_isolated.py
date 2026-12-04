"""A role that writes a branch runs in a worktree of its own by its definition (card 0129).

02.12-03.12 twelve writer agents were sent off without `isolation: "worktree"` on the call: they
were pinned to the starting session's tree, worked in /tmp, one could not commit and one lost its
work to a reboot. Claude Code 2.1.336 reads `isolation: worktree` from a plugin agent's
frontmatter and spawns with the call's value, else the definition's, so a brief that forgets it
no longer decides. The reviewer stays in the session's tree: it reviews the diff of the tree the
session integrated, and its brief computes the diff id there.
"""

from __future__ import annotations

import re
import unittest

from helpers import BIN

AGENTS = BIN.parent / "agents"


def isolation_of(name: str) -> str:
    front = (AGENTS / name).read_text(encoding="utf-8").split("---", 2)[1]
    match = re.search(r"^isolation:[ \t]*(.*?)[ \t]*$", front, re.M)
    return match.group(1) if match else ""


class WriterRolesAreIsolatedByTheirDefinition(unittest.TestCase):
    def test_the_roles_that_commit_name_a_worktree_of_their_own(self):
        for name in ("implementer.md", "planner.md"):
            with self.subTest(name):
                self.assertEqual("worktree", isolation_of(name))

    def test_the_reviewer_reads_the_tree_the_session_integrated(self):
        self.assertEqual("", isolation_of("independent-reviewer.md"))


if __name__ == "__main__":
    unittest.main()
