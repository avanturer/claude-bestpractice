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
                        f"sed -n -e '1p' {CONFIG}", f"sed -ne 1p {CONFIG}", f"sed -l 80 -n p {CONFIG}",
                        f"sed --line-length 80 -n p {CONFIG}", f"sed --expr=1p -n {CONFIG}"):
            with self.subTest(command=command):
                self.assertEqual("", self.named(command))


class TestAPowerShellReadGoes(StateGateCase):
    """Card 0295: under Codex on Windows the line is PowerShell, whose readers and their aliases
    write nothing, in any case of their name."""

    def test_its_readers_are_let_through(self):
        for reader in ("Get-ChildItem -Force -Name", "gci", "ls", "dir", "Get-Content", "gc",
                       "cat", "type", "Test-Path", "Select-String -Pattern x -Path", "Get-Item",
                       "Resolve-Path", "get-content -Raw"):
            with self.subTest(reader=reader):
                self.assertEqual("", self.named(f"{reader} {CONFIG}"))
                self.assertEqual("", self.named(f"{reader} .claude"))

    def test_a_cmdlet_that_writes_is_still_refused(self):
        for command in (f"Remove-Item -Recurse -Force {CONFIG}", f"Set-Content {CONFIG} x",
                        "Remove-Item -Recurse .claude", f"Get-Content x > {CONFIG}"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))


class TestAReadThatActsIsStillRefused(StateGateCase):
    def test_a_find_that_deletes_runs_or_writes_is_refused(self):
        for action in ("-delete", "-exec rm {} ;", "-execdir rm {} +", "-ok rm {} ;",
                       "-okdir rm {} ;", "-fprint /tmp/x", "-fprint0 /tmp/x",
                       "-fprintf /tmp/x %p", "-fls /tmp/x"):
            with self.subTest(action=action):
                self.assertNotEqual("", self.named(f"find {STATE} -name '*.json' {action}"))

    def test_a_sed_that_edits_in_place_is_refused_however_its_flag_is_spelled(self):
        for flags in ("-i", "-ni", "-Ei", "-i.bak", "-i ''", "-I", "--in-place",
                      "--in-place=.bak", "-n -i", "--in", "--i", "--in-pl=.bak"):
            with self.subTest(flags=flags):
                self.assertNotEqual("", self.named(f"sed {flags} 's/a/b/' {CONFIG}"))

    def test_a_sed_whose_script_writes_or_runs_is_refused(self):
        for script in ("w /tmp/out", "s/a/b/w /tmp/out", "e rm -rf x", "1e touch y"):
            for spelled in (f"sed -n '{script}'", f"sed -ne '{script}'", f"sed -n -e '{script}'",
                            f"sed -n --expr '{script}'", f"sed -n --e='{script}'",
                            f"sed --line-length 80 -n '{script}'", f"sed --line 80 -n '{script}'"):
                with self.subTest(command=spelled):
                    self.assertNotEqual("", self.named(f"{spelled} {CONFIG}"))

    def test_a_sed_whose_script_is_in_a_file_is_refused(self):
        """The file may hold `w` or `e`, and the line does not show it."""
        for flags in ("-f x.sed", "-nf x.sed", "-Ef x.sed", "--file=x.sed", "--file x.sed",
                      "--fil x.sed", "--fi=x.sed"):
            with self.subTest(flags=flags):
                self.assertNotEqual("", self.named(f"sed {flags} {CONFIG}"))

    def test_a_for_loop_over_the_state_is_refused(self):
        """Its body gets each path as `$f`, which no reading of the line resolves."""
        self.assertNotEqual("", self.named(
            f'for f in {STATE}/sessions/*; do rm -rf "$f"; done'))

    def test_a_read_that_redirects_into_the_state_is_refused(self):
        self.assertNotEqual("", self.named(f"du -sh . > {CONFIG}"))
        self.assertNotEqual("", self.named(f"sed -n p /tmp/x > {CONFIG}"))
