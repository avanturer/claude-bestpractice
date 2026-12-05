"""A `cd` that runs in a subshell moves nothing past it, and one after `&&` or `||` may not run (card 0197).

`(cd x); rm <state>`, `false && cd x; rm <state>` and `f() (cd x)` moved the whole line to x, so a
write into the plugin's state from where the line stood passed. A `cd` in parentheses or in a
pipeline runs in a shell of its own; one after `&&` or `||` moves what its list runs after it, and
what follows the list may stand where the line stood. Past the cap on the places a line may stand
in none is dropped any more (review of 61af7709: a plain `cd` in an `if` body, pushed out by sixteen
later ones that may not run, let a write through): a relative word is then also judged from every
directory a guarded file is in.
"""

from __future__ import annotations

from test_a_copy_source_is_a_read_of_the_state import CONFIG, STATE
from test_a_tape_sends_tar_into_the_state import TapeCase


def never(*places: str) -> str:
    return "".join(f"if false; then cd {place}; fi; " for place in places)


class TestACdThatRunsApartMovesNothing(TapeCase):
    def test_a_cd_in_a_subshell(self):
        out = self.outside
        self.assert_refused(f"(cd {out}); rm -f {CONFIG}", f"(cd {out}); echo x > {CONFIG}",
                            f"(cd {out} && ls); rm -f {CONFIG}", f"( cd {out} ) && rm -f {CONFIG}",
                            f"(cd {out}) | cat; rm -f {CONFIG}", f"(cd {out}) & rm -f {CONFIG}",
                            f"(cd {out}); (rm -f {CONFIG})", f"((cd {out}); ls); rm -f {CONFIG}")

    def test_a_function_whose_body_is_a_subshell(self):
        out = self.outside
        self.assert_refused(f"f() (cd {out}); rm -f {CONFIG}", f"f() (cd {out}); f; rm -f {CONFIG}",
                            f"f() (cd {out}); f && echo x > {CONFIG}")

    def test_a_cd_in_a_pipeline_or_in_the_background(self):
        out = self.outside
        self.assert_refused(f"cd {out} | cat; rm -f {CONFIG}", f"echo | cd {out}; rm -f {CONFIG}",
                            f"cd {out} & rm -f {CONFIG}", f"cd {out} && ls & rm -f {CONFIG}")

    def test_a_cd_still_moves_the_rest_of_its_subshell(self):
        self.assert_refused(f"(cd {STATE}; rm -f config.json)", f"(cd {STATE} && rm -f config.json)",
                            f"(cd {self.outside}; cd {self.repo}; rm -f {CONFIG})")
        self.assert_let_through(f"(cd {self.outside} && rm -f {CONFIG})",
                                f"(cd {STATE}); cd {self.outside}; rm -f config.json")


class TestACdAfterAnAndOrOrMayNotRun(TapeCase):
    def test_what_follows_its_list_is_judged_from_where_the_line_stood_too(self):
        out = self.outside
        self.assert_refused(f"false && cd {out}; rm -f {CONFIG}", f"true || cd {out}; rm -f {CONFIG}",
                            f"false && cd {out}; echo x > {CONFIG}",
                            f"false && cd {out} && ls; rm -f {CONFIG}",
                            f"false && cd {out} || rm -f {CONFIG}",
                            f"ls && cd {out} && cd /tmp; rm -f {CONFIG}")

    def test_ordinary_cd_chains_are_judged_where_they_run(self):
        out = self.outside
        self.assert_let_through(f"cd {out} && rm -f {CONFIG}", f"cd {out}; rm -f {CONFIG}",
                                f"ls && cd {out} && rm -f {CONFIG}",
                                f"cd {STATE} && cd {out} && rm -f config.json",
                                f"git status && cd {out} && echo x > {CONFIG}")
        self.assert_refused(f"cd {out} && cd {self.repo} && rm -f {CONFIG}",
                            f"ls && cd {STATE} && rm -f config.json")


class TestNoPlaceIsDroppedPastTheCap(TapeCase):
    def test_a_cd_in_an_if_body_that_ran_is_kept(self):
        """Review of 61af7709: the `cd` into the repository after `then :;` was dropped by sixteen
        later `cd`s that may not run."""
        out = self.outside
        self.assert_refused(f"cd {out}; if true; then :; cd {self.repo}; fi; "
                            + never(*(f"/tmp/x{n}" for n in range(16))) + f"rm -f {CONFIG}",
                            f"cd {out}; if true; then :; cd {self.repo}; fi; "
                            + never(*(f"/tmp/x{n}" for n in range(40))) + f"echo x > {CONFIG}")

    def test_a_place_past_the_cap_is_judged_from_where_the_state_is(self):
        out = self.outside
        self.assert_refused(f"cd {out}; " + never(*"abcde") + never(f"{self.repo}/{STATE}")
                            + never(*(f"/tmp/x{n}" for n in range(16))) + "rm -f config.json",
                            f"cd {out}; " + never(*(f"/tmp/x{n}" for n in range(20)))
                            + never(f"{self.repo}/{STATE}") + "echo x > config.json")

    def test_a_cd_that_always_runs_past_the_cap_still_moves_the_line(self):
        self.assert_let_through(never(*"abcdefg") + f"cd {self.outside}; rm -f {CONFIG}",
                                never(*"abcdefg") + f"cd {self.outside}; rm -f config.json")
