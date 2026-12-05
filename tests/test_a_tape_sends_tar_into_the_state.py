"""A TAPE value sending `tar` into the plugin state is refused in every command shape (card 0195).

`tar` (GNU and bsdtar) with no `-f` writes its archive to the file TAPE names, so
`TAPE=<state>/config.json tar -c /tmp/x` writes into the plugin's state. A first fix (f3cc15d,
reverted) judged TAPE only in a simple command: not behind a shell keyword (`then`, `do`, `{`, a
function body), not for `TAPE+=`, and a relative value where it was assigned rather than where
`tar` runs. A keyword in front also hid a `cd` and a read from every other check of the state gate.
"""

from __future__ import annotations

from test_a_copy_source_is_a_read_of_the_state import CONFIG, STATE, CopyCase


class TapeCase(CopyCase):
    def assert_refused(self, *commands: str) -> None:
        for command in commands:
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))

    def assert_let_through(self, *commands: str) -> None:
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual("", self.named(command))


class TestATapeIntoTheStateIsRefused(TapeCase):
    def test_in_a_simple_command(self):
        self.assert_refused(f"TAPE={CONFIG} tar -c /tmp/x", f"TAPE+={CONFIG} tar -c /tmp/x",
                            f"env TAPE={CONFIG} tar -c /tmp/x", f"sudo env TAPE={CONFIG} tar -c /tmp/x",
                            f"time TAPE={CONFIG} tar -c /tmp/x", f"TAPE='{CONFIG}' bsdtar -c /tmp/x",
                            f"TAPE={CONFIG} bash -c 'tar -c /tmp/x'")

    def test_behind_a_shell_keyword(self):
        self.assert_refused(f"if true; then TAPE={CONFIG} tar -c /tmp/x; fi",
                            f"if false; then :; else TAPE+={CONFIG} tar -c /tmp/x; fi",
                            f"if false; then :; elif TAPE={CONFIG} tar -c /tmp/x; then :; fi",
                            f"for i in 1; do TAPE={CONFIG} tar -c /tmp/x; done",
                            f"while TAPE={CONFIG} tar -c /tmp/x; do break; done",
                            f"{{ TAPE={CONFIG} tar -c /tmp/x; }}",
                            f"! TAPE={CONFIG} tar -c /tmp/x",
                            f"f() {{ TAPE={CONFIG} tar -c /tmp/x; }}; f",
                            f"function f {{ TAPE={CONFIG} tar -c /tmp/x; }}; f",
                            f"coproc c {{ TAPE={CONFIG} tar -c /tmp/x; }}",
                            f"if true; then env TAPE={CONFIG} tar -c /tmp/x; fi")

    def test_exported_in_an_earlier_command(self):
        self.assert_refused(f"export TAPE={CONFIG}; tar -c /tmp/x",
                            f"export TA\"PE\"='{CONFIG}'; tar -c /tmp/x",
                            f"declare -x TAPE={CONFIG} && bash -c 'tar -c /tmp/x'",
                            f"export TAPE={STATE}; export TAPE+=/config.json; tar -c /tmp/x",
                            f"if true; then export TAPE={CONFIG}; fi; tar -c /tmp/x",
                            f"TAPE={CONFIG}; tar -c /tmp/x")

    def test_a_relative_value_is_resolved_where_tar_runs(self):
        self.assert_refused(f"export TAPE=config.json; cd {STATE} && tar -c /tmp/x",
                            f"export TAPE=config.json; if true; then cd {STATE}; fi; tar -c /tmp/x",
                            f"cd {STATE} && TAPE=config.json tar -c /tmp/x")


class TestATapeOutsideGoes(TapeCase):
    def test_a_tape_outside_keeps_the_archived_state_a_read(self):
        """TAPE moves where `tar` writes, not what it does to its sources."""
        self.assert_let_through(f"TAPE=/tmp/o.tar tar -c {STATE}", f"env TAPE=/tmp/o.tar tar -c {STATE}",
                                f"export TAPE=/tmp/o.tar; tar -c {STATE}",
                                f"if true; then TAPE=/tmp/o.tar tar -c {STATE}; fi")

    def test_a_relative_value_assigned_here_and_written_elsewhere_goes(self):
        self.assert_let_through(f"export TAPE={CONFIG}; cd {self.outside} && tar -c /tmp/x",
                                f"cd {STATE}; export TAPE=config.json; cd {self.outside}; tar -c /tmp/x")

    def test_a_value_is_judged_only_where_it_is_tar_s(self):
        self.assert_let_through(f"FOO={STATE} echo hi", f"export FOO={CONFIG}; echo hi",
                                f"TAPE={CONFIG} echo hi", f"export TAPE={CONFIG}; echo hi",
                                f"export TAPE={CONFIG}; unset TAPE; tar -c /tmp/x",
                                f"TAPE={CONFIG} true; tar -c /tmp/x")


class TestAKeywordHidesNoOtherCheck(TapeCase):
    def test_a_cd_behind_a_keyword_moves_the_line(self):
        self.assert_refused(f"if true; then cd {STATE}; fi; rm -f config.json",
                            f"{{ cd {STATE}; rm -f config.json; }}",
                            f"while true; do cd {STATE} && rm -f config.json; break; done")

    def test_a_cd_that_may_not_run_leaves_the_line_where_it_was_too(self):
        """A `cd` behind a keyword or in a function body may never run: what follows is judged from
        where the line stood and where the `cd` goes, refused from either (review of eea9c2d4)."""
        tmp = "/tmp"
        self.assert_refused(f"f() {{ cd {tmp}; }}; rm -f {CONFIG}",
                            f"function f {{ cd {tmp}; }}; rm -f {CONFIG}",
                            f"if [ -d /nope ]; then cd {tmp}; fi; rm -f {CONFIG}",
                            f"if [ -d /nope ]; then cd {tmp}; fi; echo x > {CONFIG}",
                            f"f() {{ cd {tmp}; }}; echo x > {CONFIG}",
                            f"function f {{ cd {tmp}; }}; echo x > {CONFIG}",
                            f"while false; do cd {tmp}; done; rm -f {CONFIG}",
                            f"while false; do cd {tmp}; done; echo x > {CONFIG}",
                            f"if true; then :; else cd {tmp}; fi; rm -f {CONFIG}",
                            f"if true; then :; else cd {tmp}; fi; echo x > {CONFIG}",
                            f"f() {{ :; cd {tmp}; }}; rm -f {CONFIG}",
                            f"case a in b) cd {tmp};; esac; rm -f {CONFIG}",
                            f"export TAPE={CONFIG}; if false; then cd {tmp}; fi; tar -c /tmp/x")

    def test_a_cd_that_always_runs_still_moves_the_line_whole(self):
        self.assert_let_through(f"if true; then cd {self.outside}; fi; cd {self.outside}; rm -f {CONFIG}",
                                f"if true; then cd {STATE}; fi; cd {self.outside}; rm -f config.json")

    def test_a_read_behind_a_keyword_stays_a_read(self):
        self.assert_let_through(f"if true; then cat {CONFIG}; fi",
                                f"{{ head {CONFIG}; }}",
                                f"if true; then tar -cf {self.outside}/s.tar {STATE}; fi",
                                f"while true; do cp -a {STATE}/. {self.outside}; break; done")

    def test_a_write_behind_a_keyword_is_still_refused(self):
        self.assert_refused(f"if true; then rm -f {CONFIG}; fi", f"{{ echo x > {CONFIG}; }}",
                            f"if true; then cp /tmp/x {CONFIG}; fi")
