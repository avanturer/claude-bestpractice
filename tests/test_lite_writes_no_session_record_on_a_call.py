"""Card 0222: under lite a call writes no session record and takes no lease, and no gate fails open.

The founder, 06.12.2026: «реши без опыта блен просто должна быть такая же оркестрация как в full без
траты времени на лишнее». Each PreToolUse call on the founder's Windows machine took a median 0.7 s;
under full it adopts, stamps and counts the session's record and leases the file it writes, each a
locked rewrite in Tier B, and the one real crash ror2_mods met there was such a write (#439, a
PermissionError in store.py, fixed in 2.26.0). Under lite the gates read the record the session
start and the founder's message wrote, and write none of it: no adopt, no stamp, no count, no
touch, no lease, at a call, at a refusal or at the Stop. A crash still fails closed, in either
profile: no gate lets a call through because it failed.

A profile is Tier B `profile.json` holding `{"profile": "lite"}` (card 0220); no file is full.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from helpers import BIN, sid
from test_gates import GateCase

from claude_bestpractice import sessions, store

PROFILE = "profile.json"
# A folder made read-only stays writable on Windows and to root: there the crash cannot be made.
CHMOD_BITES = os.name != "nt" and getattr(os, "geteuid", lambda: 0)() != 0
# A token GitHub's scanners know the shape of, put together here so this file carries none.
TOKEN = "ghp_" + "Zx8Lq2Wv9Rt4Yp1NZx8Lq2Wv9Rt4Yp1NAbCd"


class RecordCase(GateCase):

    def setUp(self) -> None:
        super().setUp()
        self.write("src/app.py", "x = 1\n")
        self.commit("the app")

    def lite(self) -> None:
        store.write_json(store.tier_b(self.ctx(), PROFILE), {"profile": "lite"})

    def folder(self):
        return store.tier_b(self.ctx(), "sessions")

    def records(self) -> dict[str, bytes]:
        """Every session record on disk, as bytes."""
        folder = self.folder()
        return {path.name: path.read_bytes() for path in sorted(folder.glob("*.json"))} if folder.is_dir() else {}

    def the_sessions_cannot_be_written(self) -> None:
        folder = self.folder()
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o555)
        self.addCleanup(os.chmod, folder, 0o755)

    def call(self, tool: str, tool_input: dict, session: str = "S") -> subprocess.CompletedProcess:
        return self.gate("pre-tool", {"session_id": session, "hook_event_name": "PreToolUse",
                                      "tool_name": tool, "tool_input": tool_input})

    def unreadable_call(self) -> subprocess.CompletedProcess:
        """The gate handed a payload it cannot read: a crash before anything else it does."""
        return subprocess.run([sys.executable, str(BIN / "pre-tool")], input="{not json", capture_output=True,
                              text=True, cwd=str(self.repo), timeout=120)


class TestALiteCallWritesNoRecord(RecordCase):

    def test_a_write_takes_no_lease_and_leaves_the_record_as_the_start_wrote_it(self):
        self.lite()
        self.start("S")
        before = self.records()
        self.assertIn(sid(self.repo, "S"), "".join(before), "precondition: the start registered S")

        proc = self.before_it_writes("src/app.py", "S")

        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)
        self.assertEqual([], sessions.leases_held_by(self.ctx(), sid(self.repo, "S")))
        self.assertEqual(before, self.records())

    def test_a_session_with_no_record_is_not_given_one_by_a_call(self):
        self.lite()

        proc = self.before_it_writes("src/app.py", "N")

        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)
        self.assertIsNone(sessions.get(self.ctx(), sid(self.repo, "N")))

    def test_the_stop_leaves_the_record_as_it_was(self):
        self.lite()
        self.start("S")
        before = self.records()

        proc = self.stop("S")

        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertEqual(before, self.records())


@unittest.skipUnless(CHMOD_BITES, "a folder made read-only stays writable on Windows and to root")
class TestASessionsFolderThatCannotBeWritten(RecordCase):
    """#439's class: the plugin's own state cannot be written. Under full the gate still dies in
    store.py and fails closed; under lite it never writes there."""

    def test_only_lite_gets_past_it_and_a_crash_still_fails_closed(self):
        self.start("S")
        self.the_sessions_cannot_be_written()
        under_full = self.before_it_writes("src/app.py", "S")
        self.assertEqual(2, under_full.returncode, under_full.stdout + under_full.stderr)
        self.assertIn("gate failed (PermissionError", under_full.stderr)
        self.lite()

        crashed = self.unreadable_call()
        under_lite = self.before_it_writes("src/app.py", "S")

        self.assertEqual(2, crashed.returncode, crashed.stdout + crashed.stderr)
        self.assertIsNone(self.hook_decision(crashed), "a gate that could not read its call decided it")
        self.assertEqual(0, under_lite.returncode, under_lite.stdout + under_lite.stderr)
        self.assertNotIn("gate failed", under_lite.stderr)
        self.assertNotEqual("deny", self.hook_decision(under_lite), under_lite.stdout)

    def test_a_credential_is_refused_for_what_it_is(self):
        self.start("S")
        self.lite()
        self.the_sessions_cannot_be_written()

        proc = self.call("Write", {"file_path": str(self.repo / "src" / "app.py"),
                                   "content": f'TOKEN = "{TOKEN}"\n'})

        self.assertNotIn("gate failed", proc.stderr)
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)
        self.assertIn("credential", self.hook_reason(proc))

    def test_the_stop_ends_the_turn(self):
        self.start("S")
        self.lite()
        self.the_sessions_cannot_be_written()

        proc = self.stop("S")

        self.assertNotIn("gate failed", proc.stderr)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
