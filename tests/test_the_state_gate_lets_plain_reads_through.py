"""The state gate lets a plain read of the plugin's state through (card 0107, B4).

`find` over the state folder, `sed -n` over a record and `du` of the folder write nothing, and the
state gate refused them as writes: 9 of the 12 refusals the replay held that no one had accepted.
A `find` that deletes, runs or writes, and a `sed` that edits in place or whose script writes or
runs, are refused as before.
"""

from __future__ import annotations

from helpers import RepoCase, gate_module

STATE = ".git/claude-bestpractice"
CONFIG = ".claude/claude-bestpractice/config.json"


class StateGateCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.gate = gate_module("pre-tool")
        self.tier_b = self.repo / STATE

    def named(self, command: str) -> str:
        return self.gate.guarded_state_named(command, self.repo, self.tier_b, [self.repo])


class TestAPlainReadGoes(StateGateCase):
    def test_find_sed_and_du_that_only_look_are_let_through(self):
        for command in (f"find {STATE} -name '*.json' -newer {STATE}/sessions",
                        f"find {STATE} -type f -print | head",
                        f"sed -n '1,20p' {STATE}/sessions/a.json",
                        f"sed -E -n 's/x/y/p' {CONFIG}",
                        f"gsed -n p {CONFIG}",
                        f"du -sh {STATE}",
                        f"cd {STATE} && find . -maxdepth 1",
                        f"for f in {STATE}/freezes/*; do head -c 300 \"$f\"; done"):
            with self.subTest(command=command):
                self.assertEqual("", self.named(command))


class TestAReadThatActsIsStillRefused(StateGateCase):
    def test_a_find_that_deletes_runs_or_writes_is_refused(self):
        for action in ("-delete", "-exec rm {} ;", "-execdir rm {} +", "-ok rm {} ;",
                       "-okdir rm {} ;", "-fprint /tmp/x", "-fprint0 /tmp/x",
                       "-fprintf /tmp/x %p", "-fls /tmp/x"):
            with self.subTest(action=action):
                self.assertNotEqual("", self.named(f"find {STATE} -name '*.json' {action}"))

    def test_a_sed_that_edits_in_place_is_refused_however_its_flag_is_spelled(self):
        for flags in ("-i", "-ni", "-Ei", "-i.bak", "-i ''", "-I", "--in-place",
                      "--in-place=.bak", "-n -i"):
            with self.subTest(flags=flags):
                self.assertNotEqual("", self.named(f"sed {flags} 's/a/b/' {CONFIG}"))

    def test_a_sed_whose_script_writes_or_runs_is_refused(self):
        for script in ("w /tmp/out", "s/a/b/w /tmp/out", "e rm -rf x", "1e touch y"):
            with self.subTest(script=script):
                self.assertNotEqual("", self.named(f"sed -n '{script}' {CONFIG}"))

    def test_a_for_loop_that_writes_what_it_lists_is_refused(self):
        self.assertNotEqual("", self.named(f"for f in {STATE}/sessions/*; do :; done; rm -rf {STATE}"))
        self.assertNotEqual("", self.named(f"for f in a b; do echo x > {CONFIG}; done"))

    def test_a_read_that_redirects_into_the_state_is_refused(self):
        self.assertNotEqual("", self.named(f"du -sh . > {CONFIG}"))
        self.assertNotEqual("", self.named(f"sed -n p /tmp/x > {CONFIG}"))
