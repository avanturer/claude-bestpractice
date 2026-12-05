"""A line past sixteen places it may stand in still keeps the one it stood in for sure (card 0195).

Review of 4dd1b4ac: `_named_in` kept the last sixteen places a line may stand in, so sixteen
`if false; then cd /tmp/xN; fi;` (or five relative ones, thirty-two places) dropped the directory
the line started in, and `rm -f .claude/claude-bestpractice/config.json` after them passed where
origin/main refused it. The place no `cd` that may not run moved is kept whatever is dropped.
"""

from __future__ import annotations

from test_a_copy_source_is_a_read_of_the_state import CONFIG
from test_a_tape_sends_tar_into_the_state import TapeCase


def never(*places: str) -> str:
    return "".join(f"if false; then cd {place}; fi; " for place in places)


class TestTheLineKeepsWhereItStarted(TapeCase):
    def test_past_sixteen_absolute_cds_that_may_not_run(self):
        self.assert_refused(never(*(f"/tmp/x{n}" for n in range(16))) + f"rm -f {CONFIG}",
                            never(*(f"/tmp/x{n}" for n in range(40))) + f"echo x > {CONFIG}")

    def test_past_thirty_two_places_from_relative_cds(self):
        self.assert_refused(never(*"abcde") + f"rm -f {CONFIG}",
                            never(*"abcdefg") + f"echo x > {CONFIG}")

    def test_where_a_cd_that_always_runs_put_it(self):
        outside = self.outside
        self.assert_refused(f"cd {self.repo}; " + never(*(f"/tmp/x{n}" for n in range(20)))
                            + f"rm -f {CONFIG}",
                            f"cd {outside}; cd {self.repo}; " + never(*"abcdef") + f"rm -f {CONFIG}")

    def test_a_cd_that_always_runs_still_leaves_where_it_started(self):
        self.assert_let_through(never(*(f"/tmp/x{n}" for n in range(20))) + f"cd {self.outside}; "
                                + f"rm -f {CONFIG}")
