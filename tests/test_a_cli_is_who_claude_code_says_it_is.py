"""A session is who Claude Code says it is (card 0046, decision 0134).

The CLI a hook runs under was found by name: the nearest process whose argv said `claude`. A
wrapper started as `exec -a claude` was taken for the CLI and trusted as the session's owner; a
CLI started by its real path (`~/.local/share/claude/versions/2.1.332`) was passed over, so the
walk went on to the next `claude` above it, which for a `claude -p` a chat ran is the chat.
Claude Code says which CLI it is in `CLAUDE_PID` on every hook it runs, and lists every CLI it
runs in `<config dir>/sessions/<pid>.json`. The stand-in CLI here does both, as Claude Code does,
and calls itself whatever the test says; the last class reads the Claude Code this suite runs
under, where it runs under one.
"""

from __future__ import annotations

import json
import os
import pwd
import shlex
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import LIB, RepoCase, session_record_for, sid

from claude_bestpractice import claude_process, sessions, worktree

# A Claude Code CLI as far as a hook can tell: it lists itself in the registry under the
# conversation it is given ("" lists nothing), and runs the command it is given the way it
# runs a hook, one shell down with its own pid as CLAUDE_PID.
STANDS_IN = """
import json, os, subprocess, sys
from claude_bestpractice import claude_process
session, command = sys.argv[1], sys.argv[2]
if session:
    registry = claude_process.registry_dir()
    registry.mkdir(parents=True, exist_ok=True)
    (registry / f"{os.getpid()}.json").write_text(json.dumps({
        "pid": os.getpid(), "sessionId": session, "kind": "interactive",
        "procStart": claude_process.start_time(os.getpid()),
        "pidDomain": claude_process.pid_domain()}))
hook = {**os.environ, "CLAUDE_PID": str(os.getpid())}
done = subprocess.run(["sh", "-c", command + "; exit 0"], env=hook, capture_output=True, text=True)
print(json.dumps({"pid": os.getpid(), "out": done.stdout, "err": done.stderr}))
"""

# A process that is not Claude Code, calling itself whatever it is started as, running a command.
WRAPS = """
import json, os, subprocess, sys
done = subprocess.run(["sh", "-c", sys.argv[1] + "; exit 0"], capture_output=True, text=True)
print(json.dumps({"pid": os.getpid(), "out": done.stdout, "err": done.stderr}))
"""

# What a hook asks: the CLI it runs under, and how sure it is.
ASKS = [sys.executable, "-c",
        "from claude_bestpractice import sessions; print(*sessions.resolve_owner())"]


def named(name: str, *argv: str) -> list[str]:
    """`argv` run as a process whose own argv[0] is `name`, as `exec -a` starts one.

    Below 3.11 Python finds its stdlib from argv[0], so a relocated build (uv's) started under
    another name has none; `PYTHONHOME` names it. 3.11 reads /proc/self/exe instead."""
    home = [] if sys.version_info >= (3, 11) else ["env", f"PYTHONHOME={sys.base_prefix}"]
    return [*home, "bash", "-c", 'exec -a "$0" "$@"', name, *argv]


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "processes are read through /proc")
class ProcessCase(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile

        self.tmp = Path(tempfile.mkdtemp(prefix="claude-bp-cli-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, ignore_errors=True)
        self.config = self.tmp / "config"
        (self.tmp / "stands_in.py").write_text(STANDS_IN, encoding="utf-8")
        (self.tmp / "wraps.py").write_text(WRAPS, encoding="utf-8")
        self.env = {**os.environ, "PYTHONPATH": str(LIB), "CLAUDE_CONFIG_DIR": str(self.config)}

    def cli(self, name: str, session: str, command: list[str]) -> list[str]:
        return named(name, sys.executable, str(self.tmp / "stands_in.py"), session,
                     shlex.join(command))

    def wrapper(self, name: str, command: list[str]) -> list[str]:
        return named(name, sys.executable, str(self.tmp / "wraps.py"), shlex.join(command))

    def run_tree(self, argv: list[str]) -> dict:
        done = subprocess.run(argv, capture_output=True, text=True, env=self.env, timeout=60)
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def owner(self, said: dict) -> tuple[int, str]:
        pid, trust = said["out"].split()
        return int(pid), trust


class TestTheCliIsTheOneClaudeCodeNames(ProcessCase):
    def test_a_cli_started_by_its_real_path_is_the_owner(self):
        said = self.run_tree(self.cli("/home/u/.local/share/claude/versions/2.1.332", "chat", ASKS))
        self.assertEqual((said["pid"], sessions.PID_TRUST_OWNER), self.owner(said), said["err"])

    def test_a_wrapper_calling_itself_claude_is_no_cli(self):
        said = self.run_tree(self.wrapper("claude", ASKS))
        self.assertEqual(sessions.PID_TRUST_PARENT, self.owner(said)[1])

    def test_under_such_a_wrapper_the_cli_above_it_is_the_owner(self):
        said = self.run_tree(self.cli("2.1.332", "chat", self.wrapper("claude", ASKS)))
        inner = json.loads(said["out"])
        self.assertEqual((said["pid"], sessions.PID_TRUST_OWNER), self.owner(inner))

    def test_a_claude_p_the_chat_ran_is_its_own_cli(self):
        """Started by its real path, a `claude -p` was passed over and the chat named."""
        said = self.run_tree(self.cli("claude", "chat",
                                      self.cli("/opt/claude/versions/2.1.332", "worker", ASKS)))
        worker = json.loads(said["out"])
        self.assertNotEqual(said["pid"], worker["pid"])
        self.assertEqual((worker["pid"], sessions.PID_TRUST_OWNER), self.owner(worker))

    def test_a_cli_no_longer_above_the_process_is_none_of_its(self):
        """`CLAUDE_PID` is inherited by everything below; one left behind names nothing."""
        stranger = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(stranger.wait)
        self.addCleanup(stranger.kill)
        with mock.patch.dict(os.environ, {claude_process.PID_ENV: str(stranger.pid)}):
            self.assertEqual((os.getppid(), sessions.PID_TRUST_PARENT), sessions.resolve_owner())


class RegistryCase(RepoCase):
    """A registry of the test's own, as Claude Code keeps one, read in this process."""

    def setUp(self) -> None:
        super().setUp()
        self.config = self.tmp / "config"
        patched = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config)})
        patched.start()
        self.addCleanup(patched.stop)

    def lists(self, pid: int, session: str, **fields) -> None:
        entry = {"pid": pid, "sessionId": session, "procStart": claude_process.start_time(pid),
                 "pidDomain": claude_process.pid_domain(), **fields}
        registry = claude_process.registry_dir()
        registry.mkdir(parents=True, exist_ok=True)
        (registry / f"{pid}.json").write_text(json.dumps(entry), encoding="utf-8")

    def sleeper(self) -> subprocess.Popen:
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "processes are read through /proc")
class TestTheRegistryIsReadAsItIsWritten(RegistryCase):
    def test_a_running_cli_is_found(self):
        self.lists(os.getpid(), "s1")
        self.assertEqual("s1", claude_process.registered(os.getpid())["sessionId"])

    def test_a_file_a_gone_process_left_under_a_reused_pid_is_not(self):
        self.lists(os.getpid(), "s1", procStart="1")
        self.assertIsNone(claude_process.registered(os.getpid()))

    def test_a_pid_of_another_namespace_is_not(self):
        self.lists(os.getpid(), "s1", pidDomain="linux:another-machine:pid:[1]")
        self.assertIsNone(claude_process.registered(os.getpid()))

    def test_an_older_file_without_a_namespace_is(self):
        self.lists(os.getpid(), "s1")
        path = claude_process.registry_dir() / f"{os.getpid()}.json"
        entry = json.loads(path.read_text())
        del entry["pidDomain"]
        path.write_text(json.dumps(entry))
        self.assertEqual("s1", claude_process.registered(os.getpid())["sessionId"])

    def test_a_file_caught_half_written_is_nothing(self):
        claude_process.registry_dir().mkdir(parents=True)
        (claude_process.registry_dir() / f"{os.getpid()}.json").write_text("")
        self.assertIsNone(claude_process.registered(os.getpid()))


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "processes are read through /proc")
class TestAConversationItsCliLeftIsNotLive(RegistryCase):
    """`/clear` and `/resume` move a running CLI to a new conversation; the registry says so
    of the very process, wherever a gate asks, not only at a session start (#253)."""

    def record(self, harness: str = "s1") -> sessions.SessionRecord:
        rec = session_record_for(self.ctx(), sid(self.repo, harness))
        sessions.register(self.ctx(), rec)
        return sessions.get(self.ctx(), rec.session_id)

    def live(self) -> list[str]:
        return [rec.session_id for rec in sessions.live_sessions(self.ctx())]

    def test_a_cli_listed_under_another_conversation_has_left_it(self):
        rec = self.record()
        self.lists(rec.pid, "s2")
        self.assertNotIn(rec.session_id, self.live())
        self.assertEqual([rec.session_id], [r.session_id for r in sessions.reap(self.ctx())])

    def test_a_cli_listed_under_its_own_is_in_it(self):
        rec = self.record()
        self.lists(rec.pid, "s1")
        self.assertIn(rec.session_id, self.live())

    def test_a_cli_not_listed_says_nothing(self):
        rec = self.record()
        self.assertIn(rec.session_id, self.live())

    def test_another_process_under_that_pid_says_nothing(self):
        rec = self.record()
        self.lists(rec.pid, "s2", procStart="1")
        self.assertIn(rec.session_id, self.live())

    def test_a_file_not_written_since_the_record_is_behind_it(self):
        """A SessionStart after `/clear` registers the new conversation before Claude Code has
        rewritten the file, which still names the one the CLI left."""
        rec = self.record()
        self.lists(rec.pid, "s0", updatedAt=int((rec.heartbeat_at - 5) * 1000))
        self.assertIn(rec.session_id, self.live())
        self.lists(rec.pid, "s0", updatedAt=int((rec.heartbeat_at + 5) * 1000))
        self.assertNotIn(rec.session_id, self.live())

    def test_a_pid_that_is_not_the_cli_proves_nothing(self):
        rec = sessions.touch(self.ctx(), self.record().session_id,
                             pid_trust=sessions.PID_TRUST_PARENT)
        self.lists(rec.pid, "s2")
        self.assertFalse(sessions.superseded(rec))

    def test_a_pid_read_in_another_namespace_proves_nothing(self):
        """The same number there is another process, or none."""
        rec = sessions.touch(self.ctx(), self.record().session_id, pid_identity="elsewhere/")
        self.lists(rec.pid, "s2")
        self.assertFalse(sessions.superseded(rec))


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "processes are read through /proc")
class TestARecordNamesTheCliItsHookRunsUnder(RegistryCase):
    """The CLI writing a record is the one Claude Code names, and a record naming a process that
    is not this conversation's CLI takes it: one written where the CLI was started by its real
    path (unresolved), and one naming a wrapper that called itself `claude`."""

    def setUp(self) -> None:
        super().setUp()
        self.me = sid(self.repo, "s1")
        cli = mock.patch.dict(os.environ, {claude_process.PID_ENV: str(os.getppid())})
        cli.start()
        self.addCleanup(cli.stop)
        self.lists(os.getppid(), "s1")

    def stamped(self, pid: int, trust: str) -> sessions.SessionRecord:
        rec = session_record_for(self.ctx(), self.me, pid=pid)
        rec.pid_trust = trust
        sessions.register(self.ctx(), rec)
        return sessions.own_record(self.ctx(), self.me)

    def test_one_left_unresolved_is_stamped_with_it(self):
        rec = self.stamped(os.getppid(), sessions.PID_TRUST_PARENT)
        self.assertEqual((os.getppid(), sessions.PID_TRUST_OWNER), (rec.pid, rec.pid_trust))

    def test_one_naming_a_process_that_is_no_cli_is_stamped_with_it(self):
        wrapper = self.sleeper()
        rec = self.stamped(wrapper.pid, sessions.PID_TRUST_OWNER)
        self.assertEqual(os.getppid(), rec.pid)

    def test_one_naming_another_cli_of_this_conversation_is_left_to_it(self):
        """Decision 0091: a record whose own CLI still runs is that CLI's."""
        other = self.sleeper()
        self.lists(other.pid, "s1")
        rec = self.stamped(other.pid, sessions.PID_TRUST_OWNER)
        self.assertEqual(other.pid, rec.pid)


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "processes are read through /proc")
class TestARemovedTreesClisAreTheOnesClaudeCodeLists(RegistryCase):
    def in_the_tree(self, name: str) -> subprocess.Popen:
        proc = subprocess.Popen(named(name, sys.executable, "-c", "import time; time.sleep(60)"),
                                cwd=str(self.tree))
        self.addCleanup(proc.wait)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        time.sleep(0.3)
        return proc

    def setUp(self) -> None:
        super().setUp()
        self.tree = self.add_worktree("feat-x")

    def remove(self) -> None:
        with mock.patch.object(worktree, "STOP_GRACE_SECONDS", 0.5):
            self.assertTrue(worktree._release(self.ctx(), (str(self.tree), "feat-x"), Path()))

    def test_a_cli_it_lists_is_spared_whatever_it_is_called(self):
        cli = self.in_the_tree("2.1.332")
        self.lists(cli.pid, "s1")
        self.remove()
        self.assertIsNone(cli.poll())

    def test_a_process_calling_itself_claude_is_stopped(self):
        impostor = self.in_the_tree("claude")
        self.remove()
        self.assertIsNotNone(impostor.wait(timeout=10))


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "processes are read through /proc")
class TestTheDoctorReadsTheRegistry(RegistryCase):
    """Its format is Claude Code's and undocumented: a release that renames a field goes red."""

    def check(self):
        import importlib.machinery
        import importlib.util

        from helpers import BIN

        loader = importlib.machinery.SourceFileLoader("doctor_reads_cli", str(BIN / "claude-bp-doctor"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        sys.modules[loader.name] = module
        self.addCleanup(sys.modules.pop, loader.name, None)
        loader.exec_module(module)
        return module.check_claude_code_names_its_cli()

    def test_no_registry_is_said_and_passes(self):
        result = self.check()
        self.assertTrue(result.ok, result.detail)
        self.assertIn("no registry", result.detail)

    def test_a_running_cli_listed_as_it_should_be_passes(self):
        self.lists(os.getpid(), "s1")
        self.assertTrue(self.check().ok)

    def test_a_field_gone_from_a_running_clis_file_fails_and_is_named(self):
        self.lists(os.getpid(), "s1")
        path = claude_process.registry_dir() / f"{os.getpid()}.json"
        entry = json.loads(path.read_text())
        entry["startedTicks"] = entry.pop("procStart")
        path.write_text(json.dumps(entry))
        result = self.check()
        self.assertFalse(result.ok)
        self.assertIn(f"{os.getpid()}.json has no procStart", result.detail)

    def test_a_cli_named_but_not_listed_fails(self):
        self.lists(self.sleeper().pid, "s1")
        with mock.patch.dict(os.environ, {claude_process.PID_ENV: str(os.getppid()),
                                          "CLAUDE_CODE_SESSION_ID": "s1"}):
            result = self.check()
        self.assertFalse(result.ok)
        self.assertIn(f"CLI {os.getppid()} is not listed", result.detail)

    def test_a_cli_listed_under_another_conversation_fails(self):
        self.lists(os.getppid(), "s2")
        with mock.patch.dict(os.environ, {claude_process.PID_ENV: str(os.getppid()),
                                          "CLAUDE_CODE_SESSION_ID": "s1"}):
            result = self.check()
        self.assertFalse(result.ok)
        self.assertIn("listed under s2, not s1", result.detail)


def _environment(pid: int) -> dict[str, str]:
    try:
        raw = Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return {}
    pairs = (entry.partition(b"=") for entry in raw.split(b"\0") if entry)
    return {os.fsdecode(key): os.fsdecode(value) for key, _, value in pairs}


def _what_claude_code_gave_this_suite() -> tuple[int, dict[str, str]]:
    """The nearest process above this one whose environment Claude Code wrote, and that
    environment: the suite's own was emptied of it by `helpers`."""
    pid = claude_process.parent_of(os.getpid())
    while pid > 1:
        environment = _environment(pid)
        if claude_process.PID_ENV in environment:
            return pid, environment
        pid = claude_process.parent_of(pid)
    return 0, {}


@unittest.skipUnless(_what_claude_code_gave_this_suite()[0], "not run under Claude Code")
class TestTheClaudeCodeThisSuiteRunsUnder(unittest.TestCase):
    """Against the program itself: the CLI the Claude Code running this suite names in
    `CLAUDE_PID` is the one its registry lists, with its start time and its conversation."""

    def setUp(self) -> None:
        self.given = _what_claude_code_gave_this_suite()[1]
        config = self.given.get("CLAUDE_CONFIG_DIR") or str(
            Path(pwd.getpwuid(os.getuid()).pw_dir) / ".claude")
        patched = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": config,
                                               claude_process.PID_ENV: self.given["CLAUDE_PID"]})
        patched.start()
        self.addCleanup(patched.stop)

    def test_the_cli_it_names_is_the_one_it_lists(self):
        pid = int(self.given["CLAUDE_PID"])
        entry = claude_process.registered(pid)
        self.assertIsNotNone(entry, f"Claude Code lists no CLI {pid} with its start time")
        self.assertEqual(self.given.get("CLAUDE_CODE_SESSION_ID"), entry["sessionId"])

    def test_a_hook_here_is_owned_by_it(self):
        self.assertEqual((int(self.given["CLAUDE_PID"]), sessions.PID_TRUST_OWNER),
                         sessions.resolve_owner())

    def test_every_cli_it_lists_as_running_is_read(self):
        for path in claude_process.registry_dir().glob("*.json"):
            try:
                entry = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                continue
            pid = int(entry.get("pid") or 0)
            if sessions.pid_alive(pid) and claude_process.start_time(pid) == entry.get("procStart"):
                with self.subTest(pid=pid):
                    self.assertEqual(entry, claude_process.registered(pid))


if __name__ == "__main__":
    unittest.main()
