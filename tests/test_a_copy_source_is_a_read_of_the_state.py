"""A path that is only a `cp` or `tar` source is a read of the plugin state (card 0186, #510).

`cp -a .claude/claude-bestpractice/. <outside>` was refused as "a command that is not a plain read":
the state was the copy's source, and only the destination is written. `tar -c` of it reads it the
same way. A copy, move or archive that writes INTO the state, a move that takes it away, a copy that
links to it (`-l`, `-s`) and a `tar` that deletes what it archives are refused as before.
"""

from __future__ import annotations

from helpers import RepoCase, gate_module

STATE = ".claude/claude-bestpractice"
CONFIG = f"{STATE}/config.json"
TIER_B = ".git/claude-bestpractice"


class CopyCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.gate = gate_module("pre-tool")
        self.tier_b = self.repo / TIER_B
        self.outside = self.tmp / "outside"
        self.outside.mkdir()

    def named(self, command: str) -> str:
        return self.gate.guarded_state_named(command, self.repo, self.tier_b, [self.repo])


class TestASourceIsRead(CopyCase):
    def test_a_copy_or_archive_of_the_state_goes(self):
        out = self.outside
        for command in (f"cp -a {STATE}/. {out}", f"cp -a {STATE}/. {out}/",
                        f"cp {CONFIG} {out}/config.json", f"cp -r {STATE} {TIER_B}/sessions {out}",
                        f"cp -t {out} {CONFIG}", f"cp --target-directory={out} {CONFIG}",
                        f"cp -at {out} {STATE}", f"cp -S .bak -a {STATE}/. {out}",
                        f"cp -- {CONFIG} {out}", f"cd {STATE} && cp -a . {out}",
                        f"tar -cf {out}/s.tar {STATE}", f"tar czf {out}/s.tgz {STATE}",
                        f"tar -czf {out}/s.tgz -C .claude claude-bestpractice",
                        f"tar --create --file={out}/s.tar {STATE}",
                        f"tar --create --file {out}/s.tar {STATE} {TIER_B}",
                        f"tar -c {STATE} | gzip > {out}/s.tgz", f"tar -cf - {STATE} | wc -c",
                        f"tar -C {STATE} -cf {out}/s.tar .",
                        f"tar -cf{out}/s.tar {STATE}"):
            with self.subTest(command=command):
                self.assertEqual("", self.named(command))


class TestAFlagItKnowsKeepsTheSourceARead(CopyCase):
    def test_a_long_flag_that_takes_no_value_keeps_the_copy_a_read(self):
        out = self.outside
        for command in (f"cp --archive --verbose {STATE}/. {out}", f"cp -a {STATE}/. {out} --preserve",
                        f"cp --sparse=always -a {STATE}/. {out}",
                        f"tar --create --gzip --file {out}/s.tgz {STATE}",
                        f"tar -czf {out}/s.tgz --exclude-vcs {STATE}",
                        f"tar -czf {out}/s.tgz --exclude=x {STATE}"):
            with self.subTest(command=command):
                self.assertEqual("", self.named(command))


class TestAWriteIntoTheStateIsStillRefused(CopyCase):
    def test_a_copy_move_or_archive_into_the_state_is_refused(self):
        out = self.outside
        for command in (f"cp /tmp/x {CONFIG}", f"cp -a {out}/. {STATE}", f"cp -a {STATE}/. {STATE}",
                        f"cp -t {STATE} /tmp/x", f"cp --target-directory={STATE} /tmp/x",
                        f"cp -t{STATE} /tmp/x", f"cp -at{STATE} /tmp/x",
                        f"cp --target-dir {STATE} /tmp/x",
                        f"mv /tmp/x {CONFIG}", f"mv {CONFIG} {out}", f"mv {STATE} {out}",
                        f"tar -xf {out}/s.tar -C {STATE}", f"tar xf {out}/s.tar {CONFIG}",
                        f"tar -cf {CONFIG} /tmp/x", f"tar cf {CONFIG} /tmp/x",
                        f"tar --create --file={CONFIG} /tmp/x", f"tar --create --file {CONFIG} /tmp/x",
                        f"tar -cf{CONFIG} /tmp/x", f"tar -rf {CONFIG} /tmp/x",
                        f"tar -u -f {out}/s.tar {STATE}",
                        f"tar -cf {out}/s.tar {STATE} > {CONFIG}"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))

    def test_a_long_option_it_does_not_know_does_not_hide_the_destination(self):
        """GNU `cp` takes a value as the next word after `--sparse` and `--no-preserve`, and options
        after its operands: the last word is then that value, and the destination is before it. A
        long option the gate does not know, spaced from what may be its value, asks every word."""
        for command in (f"cp /tmp/x {CONFIG} --sparse always", f"cp /tmp/x {CONFIG} --no-preserve mode",
                        f"cp /tmp/x {CONFIG} --spa always", f"cp /tmp/x {CONFIG} --no-pres mode",
                        f"cp -a /tmp/x {STATE} --sparse never", f"cp --sparse always /tmp/x {CONFIG}",
                        f"cp --sparse=always /tmp/x {CONFIG}", f"cp /tmp/x {CONFIG} --whatever x",
                        f"tar -c /tmp/x --whatever x -f {CONFIG}"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))

    def test_a_tar_letter_gnu_and_bsdtar_read_apart_asks_every_word(self):
        """GNU `tar` takes a value after `-H` and `-L`, bsdtar none (and one after `-s`, which
        GNU does not): `bsdtar -cLf <archive>` writes the word GNU would read as a member."""
        for command in (f"bsdtar -cLf {CONFIG} /tmp/x", f"tar -cLf {CONFIG} /tmp/x",
                        f"bsdtar -cHf {CONFIG} /tmp/x", f"bsdtar cLf {CONFIG} /tmp/x",
                        f"bsdtar -c -L -f {CONFIG} /tmp/x", f"bsdtar -cs x -f {CONFIG} /tmp/x"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))

    def test_a_copy_that_links_to_the_state_is_refused(self):
        """A hard or symbolic link to a guarded file is that file, written through another name."""
        out = self.outside
        for flags in ("-l", "-s", "-al", "-as", "--link", "--symbolic-link", "--li", "--sym"):
            with self.subTest(flags=flags):
                self.assertNotEqual("", self.named(f"cp {flags} {CONFIG} {out}/c.json"))

    def test_a_tar_that_deletes_or_runs_what_it_reads_is_refused(self):
        out = self.outside
        for flags in ("--remove-files", "--remove", "--use-compress-program=sh",
                      "-I sh", "--checkpoint-action=exec=sh", "--to-command=sh", "-F sh",
                      "--info-script=sh", "--new-volume-script=sh"):
            with self.subTest(flags=flags):
                self.assertNotEqual("", self.named(f"tar -cf {out}/s.tar {flags} {STATE}"))

    def test_a_tar_its_environment_tells_to_delete_what_it_reads_is_refused(self):
        """GNU `tar` puts TAR_OPTIONS in front of its own words: `--remove-files` there deletes the
        state it archives. A line that sets it anywhere asks every word of its `tar`."""
        out = self.outside
        for command in (f"TAR_OPTIONS=--remove-files tar -cf {out}/s.tar {STATE}",
                        f"env TAR_OPTIONS=--remove-files tar -cf {out}/s.tar {STATE}",
                        f"export TAR_OPTIONS=--remove-files; tar -cf {out}/s.tar {STATE}",
                        f"export TAR_\"OPTIONS\"=--remove-files; tar -cf {out}/s.tar {STATE}",
                        f"declare -x TAR_OPTIONS=--remove-files && bash -c 'tar -cf {out}/s.tar {STATE}'"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))

    def test_a_tar_its_environment_sends_into_the_state_is_refused(self):
        """`tar` with no `-f` writes its archive to the file TAPE names: a TAPE assigned a guarded
        file, inline, after `env`, `export`ed or declared in any command of the line, is a path
        the line writes (card 0194)."""
        for command in (f"TAPE={CONFIG} tar -c /tmp/x", f"env TAPE={CONFIG} tar -c /tmp/x",
                        f"export TAPE={CONFIG}; tar -c /tmp/x",
                        f"export TA\"PE\"='{CONFIG}'; tar -c /tmp/x",
                        f"declare -x TAPE={CONFIG} && bash -c 'tar -c /tmp/x'",
                        f"sudo env TAPE={CONFIG} tar -c /tmp/x"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))

    def test_a_tape_outside_keeps_the_archived_state_a_read(self):
        """TAPE moves where `tar` writes, not what it does to its sources; a value is judged only
        where it is TAPE's."""
        for command in (f"TAPE=/tmp/o.tar tar -c {STATE}", f"env TAPE=/tmp/o.tar tar -c {STATE}",
                        f"export TAPE=/tmp/o.tar; tar -c {STATE}",
                        f"FOO={STATE} echo hi", f"export FOO={CONFIG}; echo hi"):
            with self.subTest(command=command):
                self.assertEqual("", self.named(command))


class TestTheIncidentLine(CopyCase):
    def test_the_line_510_was_refused_for_goes_through_the_gate(self):
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"cp -a {STATE}/. {self.outside}"}, "cwd": str(self.repo)})
        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)

    def test_a_copy_into_the_state_is_still_refused_by_the_gate(self):
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"cp -a {self.outside}/. {STATE}"}, "cwd": str(self.repo)})
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)
