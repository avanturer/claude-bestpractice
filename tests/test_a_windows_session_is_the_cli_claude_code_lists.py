"""On Windows a session is the CLI Claude Code lists in its own registry (card 0225).

Without /proc no CLI could be named on Windows: `claude_process.start_time` read /proc and gave "",
so `registered` found nothing, and `cli_of_this_process` needed CLAUDE_PID among the ancestors
/proc lists. Every Windows record was stamped with the hook's shell (PARENT), whose death proves
nothing, so a session whose CLI had closed stood on every other session's board until the 36-hour
ceiling. The founder's Windows clone of this plugin showed "OTHER LIVE SESSIONS (10)" on 28.11, its
13 records all PARENT; ror2_mods on 30.11 showed "(2)".

What Windows says, measured on the founder's machine on 06.12 (Claude Code 2.1.337, Python 3.12):
- CLAUDE_PID and CLAUDE_CODE_SESSION_ID reach SessionStart, UserPromptSubmit and PreToolUse hooks;
  the session id there equals the hook payload's `session_id` and the registry's `sessionId`;
- the registry file `<config>/sessions/<pid>.json` exists by SessionStart, `claude -p` included;
- its `procStart` is the process creation time GetProcessTimes gives, as a FILETIME (100 ns
  since 1601) in decimal: 134410377806684160 for the founder's ror2 chat, both ways;
- `pidDomain` is "win32:avanturer-pc" where `platform.node()` says "AVANTURER-PC".

Windows is stood in through hostos's seams, as tests/test_hostos.py stands it in: `hostos.windows`,
no /proc, and `hostos.kernel32` answering for the processes the test runs.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from unittest import mock

from helpers import RepoCase, session_record_for, sid

from claude_bestpractice import board, claude_process, hostos, sessions

HOST = "AVANTURER-PC"
DOMAIN = "win32:avanturer-pc"
# The founder's ror2 chat on 06.12: registry procStart and GetProcessTimes, the same number.
CLI, STARTED = 17556, 134410377806684160
# A second chat on the same machine, and the conversations each holds.
SIBLING, SIBLING_STARTED = 11780, 134410554658125737
CHAT = "06d4705e-656b-478e-8365-9d19d029a524"
SIBLING_CHAT = "8905f57b-716f-466d-b75e-f816464df0a0"
# The bash.exe a hook runs under, which exits with the hook: what 2.31 stamped as PARENT.
HOOK_SHELL = 31044
# Ten seconds in FILETIME units: a process Windows started later under a reused pid.
LATER = 10 ** 8


def _put(arg, value: int) -> None:
    """Write `value` where a kernel32 call writes its answer: through `ctypes.byref`, a pointer, or
    the object itself; into a FILETIME's two halves or a 64-bit integer's value."""
    target = getattr(arg, "_obj", None)
    if target is None:
        target = getattr(arg, "contents", arg)
    if hasattr(target, "dwLowDateTime"):
        target.dwLowDateTime, target.dwHighDateTime = value & 0xFFFFFFFF, value >> 32
    else:
        target.value = value


class WindowsKernel:
    """kernel32 as Windows answers for `running`, pid -> creation FILETIME; any other pid is held
    by no process (OpenProcess fails, GetLastError 87), or by one this user may not ask about
    (`denied`, GetLastError 5)."""

    def __init__(self, running: dict[int, int]):
        self.running = running
        self.denied: set[int] = set()
        self.error = 0
        self.OpenProcess = mock.Mock(side_effect=self._open)
        self.GetExitCodeProcess = mock.Mock(side_effect=self._exit_code)
        self.GetProcessTimes = mock.Mock(side_effect=self._times)
        self.CloseHandle = mock.Mock(return_value=1)

    def _open(self, *args):
        pid = args[-1]
        if pid in self.denied:
            self.error = 5
            return 0
        if pid not in self.running:
            self.error = hostos.ERROR_INVALID_PARAMETER
            return 0
        self.error = 0
        return pid

    @staticmethod
    def _handle(handle) -> int:
        return int(getattr(handle, "value", handle) or 0)

    @staticmethod
    def _exit_code(*args):
        _put(args[-1], hostos.STILL_ACTIVE)
        return 1

    def _times(self, handle, created, exited, kernel, user):
        _put(created, self.running[self._handle(handle)])
        for other in (exited, kernel, user):
            _put(other, 0)
        return 1


class OnWindows(RepoCase):
    """The founder's Windows machine: no /proc, kernel32 answering for the CLIs, Claude Code's
    registry in a config dir of the test's own."""

    def setUp(self) -> None:
        super().setUp()
        self.kernel = WindowsKernel({CLI: STARTED, SIBLING: SIBLING_STARTED,
                                     os.getpid(): STARTED - LATER})
        self.config = self.tmp / "config"
        for patch in (
            mock.patch.object(hostos, "windows", return_value=True),
            mock.patch.object(hostos, "PROC", self.tmp / "no-proc"),
            mock.patch.object(hostos, "kernel32", return_value=self.kernel),
            mock.patch.object(hostos, "_last_error", side_effect=lambda: self.kernel.error),
            mock.patch("platform.node", return_value=HOST),
            mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config)}),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def lists(self, pid: int, session: str, started: int, **fields) -> Path:
        """Claude Code's registry file for the CLI `pid`, in the shape 2.1.337 writes on Windows."""
        now = int(time.time() * 1000)
        entry = {"pid": pid, "sessionId": session, "cwd": str(self.repo), "startedAt": now,
                 "procStart": str(started), "version": "2.1.337", "peerProtocol": 1,
                 "kind": "interactive", "entrypoint": "cli", "pidDomain": DOMAIN,
                 "name": "ror2-mods-66", "nameSource": "derived", "status": "idle",
                 "updatedAt": now, **fields}
        registry = claude_process.registry_dir()
        registry.mkdir(parents=True, exist_ok=True)
        path = registry / f"{pid}.json"
        path.write_text(json.dumps(entry), encoding="utf-8")
        return path

    def hook(self, cli: int, chat: str):
        """The environment Claude Code gives a hook of `chat` run by the CLI `cli`."""
        return mock.patch.dict(os.environ, {claude_process.PID_ENV: str(cli),
                                            "CLAUDE_CODE_SESSION_ID": chat})

    def own_record(self, cli: int, chat: str) -> sessions.SessionRecord:
        """What the hook of `chat`, run by `cli`, writes as its session's record."""
        with self.hook(cli, chat):
            return sessions.own_record(self.ctx(), sid(self.repo, chat))

    @staticmethod
    def stamp(rec: sessions.SessionRecord) -> tuple[int, str, str]:
        return rec.pid, rec.pid_trust, rec.pid_fingerprint


class TestWindowsGivesTheStartClaudeCodeLists(OnWindows):
    """Criterion 1: a running process's start, as Claude Code writes procStart on Windows."""

    def test_a_running_process_is_known_by_its_creation_time(self):
        self.assertEqual(str(STARTED), claude_process.start_time(CLI))
        self.assertEqual("", claude_process.start_time(4242))

    def test_this_machines_entry_is_read_though_windows_names_the_machine_in_capitals(self):
        self.lists(CLI, CHAT, STARTED)
        entry = claude_process.registered(CLI)
        self.assertIsNotNone(entry, "the entry Claude Code wrote for a running CLI is not read")
        self.assertEqual(CHAT, entry["sessionId"])

    def test_an_entry_from_another_machine_or_another_process_is_not(self):
        self.lists(CLI, CHAT, STARTED)
        self.assertIsNotNone(claude_process.registered(CLI))
        for case in ({"pidDomain": "win32:another-pc"},
                     {"procStart": str(STARTED + LATER)},
                     {"pidDomain": "linux:027a9efa6c224eef8d25561a55991093:pid:[4026532394]"}):
            with self.subTest(**case):
                self.lists(CLI, CHAT, STARTED, **case)
                self.assertIsNone(claude_process.registered(CLI))


class TestAWindowsHookNamesItsCli(OnWindows):
    """Criteria 1 and 3: the record names the CLI Claude Code lists under this conversation."""

    def test_a_hook_under_a_cli_listed_for_its_conversation_records_that_cli(self):
        self.lists(CLI, CHAT, STARTED)
        rec = self.own_record(CLI, CHAT)
        self.assertEqual((CLI, sessions.PID_TRUST_OWNER, str(STARTED)), self.stamp(rec))

    def test_a_cli_claude_code_does_not_confirm_is_nobodys(self):
        self.lists(CLI, CHAT, STARTED)
        self.assertEqual(sessions.PID_TRUST_OWNER, self.own_record(CLI, CHAT).pid_trust)
        cases = {
            "not listed": ("chat-2", None),
            "listed under another conversation": ("chat-3", {"sessionId": "another-chat"}),
            "listed with another start, a pid Windows reused": (
                "chat-4", {"procStart": str(SIBLING_STARTED + LATER)}),
            "listed by another machine": ("chat-5", {"pidDomain": "win32:another-pc"}),
        }
        for why, (chat, listed) in cases.items():
            with self.subTest(why):
                registry = claude_process.registry_dir() / f"{SIBLING}.json"
                registry.unlink(missing_ok=True)
                if listed is not None:
                    self.lists(SIBLING, chat, SIBLING_STARTED, **listed)
                rec = self.own_record(SIBLING, chat)
                self.assertEqual(sessions.PID_TRUST_PARENT, rec.pid_trust)
                self.assertNotEqual(SIBLING, rec.pid)


class TestAClosedWindowsSessionLeavesTheBoardAtOnce(OnWindows):
    """Criterion 2: a sibling whose CLI has closed is off the board at the next look."""

    def setUp(self) -> None:
        super().setUp()
        self.registry_file = self.lists(SIBLING, SIBLING_CHAT, SIBLING_STARTED)
        self.sibling = self.own_record(SIBLING, SIBLING_CHAT)
        self.lists(CLI, CHAT, STARTED)
        self.me = self.own_record(CLI, CHAT)

    def others(self) -> list[str]:
        return [rec.session_id for rec in
                sessions.live_sessions(self.ctx(), exclude=self.me.session_id)]

    def board(self) -> str:
        others = sessions.live_sessions(self.ctx(), exclude=self.me.session_id)
        return board.render(self.ctx(), self.me, others, 0)

    def test_a_sibling_whose_cli_closed_is_gone_from_the_board(self):
        self.assertIn(self.sibling.session_id, self.others())
        self.assertIn("OTHER LIVE SESSIONS (1)", self.board())
        # Claude Code removes its file as the CLI exits, and Windows holds no process there.
        self.registry_file.unlink()
        del self.kernel.running[SIBLING]
        self.assertNotIn(self.sibling.session_id, self.others())
        self.assertIn("OTHER LIVE SESSIONS: none", self.board())
        self.assertEqual([self.sibling.session_id],
                         [rec.session_id for rec in sessions.reap(self.ctx(), exclude=self.me.session_id)])

    def test_a_pid_windows_gave_to_a_later_process_is_not_the_session(self):
        self.assertIn(self.sibling.session_id, self.others())
        self.registry_file.unlink()
        self.kernel.running[SIBLING] = SIBLING_STARTED + LATER
        self.assertNotIn(self.sibling.session_id, self.others())


class TestWhatWindowsWillNotSayIsNoDeath(OnWindows):
    """Criterion 5: only POSITIVE evidence kills (the `sessions` module docstring). A record the
    hook stamped with its CLI stays live while Windows reports that CLI running with the start the
    record holds, and where Windows will not answer: no kernel32, a process this user may not open.
    Each first checks the hook stamped the CLI (criterion 1), which is what makes a wrong "dead"
    possible at all."""

    def setUp(self) -> None:
        super().setUp()
        self.lists(CLI, CHAT, STARTED)
        self.rec = self.own_record(CLI, CHAT)

    def live(self) -> bool:
        return self.rec.session_id in [rec.session_id for rec in sessions.live_sessions(self.ctx())]

    def test_a_cli_running_with_the_start_it_was_recorded_with_is_live(self):
        self.assertEqual((CLI, sessions.PID_TRUST_OWNER, str(STARTED)), self.stamp(self.rec))
        self.assertTrue(self.live())

    def test_no_kernel32_is_no_death(self):
        self.assertEqual(sessions.PID_TRUST_OWNER, self.rec.pid_trust)
        with mock.patch.object(hostos, "kernel32", return_value=None):
            self.assertTrue(self.live())

    def test_a_process_this_user_may_not_open_is_no_death(self):
        self.assertEqual(sessions.PID_TRUST_OWNER, self.rec.pid_trust)
        del self.kernel.running[CLI]
        self.kernel.denied.add(CLI)
        self.assertTrue(self.live())


class TestARecordTheLastVersionLeftIsTakenOverByItsCli(OnWindows):
    """Criterion 4: an upgrade needs no command; a live session's record heals at its next call."""

    def test_a_record_stamped_with_the_hooks_shell_is_stamped_with_the_cli_at_the_next_call(self):
        old = session_record_for(self.ctx(), sid(self.repo, CHAT), pid=HOOK_SHELL)
        old.pid_trust = sessions.PID_TRUST_PARENT
        sessions.register(self.ctx(), old)
        self.lists(CLI, CHAT, STARTED)
        rec = self.own_record(CLI, CHAT)
        self.assertEqual((CLI, sessions.PID_TRUST_OWNER, str(STARTED)), self.stamp(rec))
        self.assertEqual(self.stamp(rec), self.stamp(sessions.get(self.ctx(), rec.session_id)))
