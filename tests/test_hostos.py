"""Windows is handled in one module, `hostos`, and nowhere else (#439, #442, #443).

Each Windows defect was fixed at the call site it was reported at, and the next site of the same
cause shipped it again: `store._pid_alive` learned Windows' own probe while `sessions.pid_alive`
still called every pid alive there, and `atomic_write` was the one replace of ten that a reader
holding the file could fail. These run on any machine with Windows stood in (`hostos.windows`),
and the sweep at the end keeps every platform call in the one module.
"""

from __future__ import annotations

import ast
import errno
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

from helpers import BIN, REPO_ROOT, RepoCase, gate_module

from claude_bestpractice import claude_process, hostos, sessions, store, worktree


def on_windows():
    return mock.patch.object(hostos, "windows", return_value=True)


def denied(times: int, real):
    """A stand-in for an `os` call that raises Windows' sharing violation `times` times, then
    does what the real one does."""
    left = [times]

    def call(*args, **kwargs):
        if left[0] > 0:
            left[0] -= 1
            raise PermissionError(errno.EACCES, "Access is denied", str(args[0]))
        return real(*args, **kwargs)

    return call


class TestAFileAReaderHoldsIsWaitedFor(unittest.TestCase):
    """#439: on Windows a replace onto a file another process has open, and an unlink of one, fail
    with WinError 5 until that process closes it. Every hook reads session records, so a write
    met a sibling's read on any busy machine and the gate crashed."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="claude-bestpractice-hostos-"))
        self.addCleanup(lambda: hostos.remove_tree(self.tmp))
        self.path = self.tmp / "record.json"
        self.path.write_text("old", encoding="utf-8")

    def test_atomic_write_survives_a_reader_on_windows(self):
        with on_windows(), mock.patch("os.replace", side_effect=denied(2, os.replace)):
            store.atomic_write(self.path, "new")
        self.assertEqual("new", self.path.read_text(encoding="utf-8"))
        self.assertEqual(["record.json"], [p.name for p in self.tmp.iterdir()])

    def test_a_denial_that_does_not_end_still_raises(self):
        with on_windows(), mock.patch("os.replace", side_effect=denied(10 ** 6, os.replace)), \
                mock.patch.object(hostos.time, "sleep"):
            with self.assertRaises(PermissionError):
                store.atomic_write(self.path, "new")
        self.assertEqual("old", self.path.read_text(encoding="utf-8"))
        self.assertEqual(["record.json"], [p.name for p in self.tmp.iterdir()], "no temp file left")

    def test_elsewhere_a_denial_is_not_waited_for(self):
        """A PermissionError on POSIX is a real permission, not a reader: raised at once."""
        replace = mock.Mock(side_effect=denied(1, os.replace))
        with mock.patch("os.replace", replace):
            with self.assertRaises(PermissionError):
                hostos.replace(self.tmp / "x", self.path)
        self.assertEqual(1, replace.call_count)

    def test_a_lock_a_reader_holds_is_still_released(self):
        lock = self.tmp / "state.lock"
        with on_windows(), mock.patch("os.unlink", side_effect=denied(2, os.unlink)):
            with store.file_lock(lock, timeout=2):
                pass
        self.assertFalse(lock.exists())

    def test_a_lock_being_deleted_is_busy_not_an_error(self):
        """Creating a file Windows is still deleting gives EACCES, not EEXIST: the lock is busy."""
        lock = self.tmp / "state.lock"
        real = os.open

        def opening(path, flags, *rest):
            if str(path) == str(lock) and not opening.done:
                opening.done = True
                raise PermissionError(errno.EACCES, "Access is denied", str(path))
            return real(path, flags, *rest)

        opening.done = False
        with on_windows(), mock.patch("os.open", side_effect=opening):
            with store.file_lock(lock, timeout=2):
                self.assertTrue(lock.exists())

    def test_a_session_record_a_reader_holds_is_still_removed(self):
        with on_windows(), mock.patch("os.unlink", side_effect=denied(2, os.unlink)):
            hostos.unlink(self.path)
        self.assertFalse(self.path.exists())
        hostos.unlink(self.path)  # gone already: nothing to do, nothing raised


class FakeKernel32:
    """kernel32 as `OpenProcess` answers for `live` pids and none other."""

    def __init__(self, live: set[int]):
        self.live = live
        self.OpenProcess = mock.Mock(side_effect=lambda access, inherit, pid: pid if pid in live else 0)
        self.GetExitCodeProcess = mock.Mock(side_effect=self._exit_code)
        self.CloseHandle = mock.Mock()

    @staticmethod
    def _exit_code(*args):
        args[-1]._obj.value = hostos.STILL_ACTIVE
        return 1


class TestOnePidProbe(unittest.TestCase):
    """#442: `sessions.pid_alive` answered alive for every pid on Windows while `store` had the
    Windows probe, and `worktree._alive` sent `os.kill` there, which interrupts or kills the
    process it asks about. One probe now answers all three."""

    DEAD, LIVE = 424242, 4242

    def probe(self):
        kernel = FakeKernel32({self.LIVE})
        return (on_windows(), mock.patch.object(hostos, "kernel32", return_value=kernel),
                mock.patch.object(hostos, "_last_error", return_value=hostos.ERROR_INVALID_PARAMETER),
                mock.patch("os.kill", side_effect=AssertionError("os.kill on Windows")))

    def test_one_pid_probe(self):
        windows, kernel, error, kill = self.probe()
        with windows, kernel, error, kill as killed:
            for alive in (sessions.pid_alive, hostos.pid_alive, worktree._alive):
                with self.subTest(probe=alive.__qualname__):
                    self.assertFalse(alive(self.DEAD))
                    self.assertTrue(alive(self.LIVE))
            self.assertTrue(store._lock_is_stale(self.lock_held_by(self.DEAD), 3600))
            self.assertFalse(store._lock_is_stale(self.lock_held_by(self.LIVE), 3600))
        killed.assert_not_called()

    def test_no_kernel32_is_alive(self):
        """What Windows will not say reads alive: a wrong reap disarms a session."""
        with on_windows(), mock.patch.object(hostos, "kernel32", return_value=None), \
                mock.patch("os.kill", side_effect=AssertionError("os.kill on Windows")):
            self.assertTrue(sessions.pid_alive(self.DEAD))

    def test_no_signal_is_sent_on_windows(self):
        with on_windows(), mock.patch("os.kill", side_effect=AssertionError("os.kill on Windows")):
            hostos.stop(self.DEAD)
            hostos.stop(self.DEAD, force=True)
            self.assertFalse(hostos.kill_group(self.DEAD))

    def test_on_posix_the_kernel_answers(self):
        self.assertTrue(hostos.pid_alive(os.getpid()))
        self.assertFalse(hostos.pid_alive(0))
        self.assertFalse(hostos.pid_alive(-1))

    def lock_held_by(self, pid: int) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="claude-bestpractice-lock-"))
        self.addCleanup(lambda: hostos.remove_tree(tmp))
        lock = tmp / "x.lock"
        lock.write_text(json.dumps({"pid": pid, "identity": store.lock_identity()}))
        return lock


def doctor():
    """The doctor loaded as a module, registered first: `@dataclass` resolves through it."""
    import importlib.machinery
    import importlib.util
    import sys

    loader = importlib.machinery.SourceFileLoader("doctor_on_windows", str(BIN / "claude-bp-doctor"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


# What a Windows session's environment holds that a child of the doctor needs, or must not get.
WINDOWS_ENV = {
    "SYSTEMROOT": r"C:\Windows", "PATHEXT": ".COM;.EXE;.BAT;.CMD", "COMSPEC": r"C:\Windows\cmd.exe",
    "USERPROFILE": r"C:\Users\founder", "APPDATA": r"C:\Users\founder\AppData\Roaming",
    "LOCALAPPDATA": r"C:\Users\founder\AppData\Local", "CLAUDE_CODE_SESSION_ID": "s",
    "CLAUDE_PID": "1", "CLAUDE_PLUGIN_DATA": "/founder/data", "GH_TOKEN": "t",
    "XDG_CONFIG_HOME": "/founder/.config",
}


class TestTheDoctorsSandboxIsWindowsToo(unittest.TestCase):
    """#443: the doctor's gates ran with HOME, PATH and three more, so on Windows `Path.home()`,
    which reads USERPROFILE there, raised in every gate, and the sandbox it set held HOME alone:
    gh and git read the founder's %APPDATA%."""

    def setUp(self) -> None:
        self.doctor = doctor()
        self.home = Path(tempfile.mkdtemp(prefix="claude-bestpractice-doctor-home-"))
        self.addCleanup(lambda: hostos.remove_tree(self.home))

    def test_gate_env_keeps_windows_variables(self):
        with mock.patch.dict(os.environ, WINDOWS_ENV):
            env = self.doctor.gate_env(self.home)
        self.assert_sandboxed(env)

    def test_isolate_moves_every_home_a_child_reads(self):
        with mock.patch.dict(os.environ, WINDOWS_ENV):
            self.doctor.isolate(self.home)
            self.assert_sandboxed(dict(os.environ))

    def test_the_suite_sandbox_names_the_same_homes(self):
        """`tests/helpers.py` sets its sandbox through the same function."""
        test_home = os.environ["CLAUDE_BP_TEST_HOME"]
        for name in ("HOME", "USERPROFILE"):
            self.assertEqual(test_home, os.environ[name])
        self.assertTrue(os.environ["APPDATA"].startswith(test_home))
        self.assertTrue(os.environ["LOCALAPPDATA"].startswith(test_home))

    def assert_sandboxed(self, env: dict) -> None:
        home = str(self.home)
        for name in ("SYSTEMROOT", "PATHEXT", "COMSPEC"):
            self.assertEqual(WINDOWS_ENV[name], env.get(name), name)
        self.assertEqual(home, env["HOME"])
        self.assertEqual(home, env["USERPROFILE"])
        self.assertTrue(env["APPDATA"].startswith(home), env["APPDATA"])
        self.assertTrue(env["LOCALAPPDATA"].startswith(home), env["LOCALAPPDATA"])
        self.assertEqual(os.devnull, env["GIT_CONFIG_GLOBAL"])
        for name in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "CLAUDE_PLUGIN_DATA", "GH_TOKEN",
                     "XDG_CONFIG_HOME"):
            self.assertNotIn(name, env)


class TestTheSandboxCarriesOnlyWhatAProgramNeedsToStart(unittest.TestCase):
    """Decision 0147 rejects inheriting the founder's variables into the doctor's sandbox, yet
    `sandbox_env` started from the whole environment and dropped a few names: a gate under test
    got the founder's GIT_DIR, GIT_INDEX_FILE and GH_CONFIG_DIR, and whatever else they exported.
    What the system and the interpreter need to start a program is carried; nothing else is."""

    HOME = os.path.join(tempfile.gettempdir(), "sandbox-home")
    FOUNDERS = {
        "GIT_DIR": "/founder/repo/.git", "GIT_INDEX_FILE": "/founder/repo/.git/index",
        "GIT_WORK_TREE": "/founder/repo", "GIT_CONFIG_PARAMETERS": "'core.hookspath'='/founder'",
        "GH_CONFIG_DIR": "/founder/gh", "GH_HOST": "ghe.example", "GH_REPO": "founder/private",
        "GH_TOKEN": "t", "FOUNDER_SECRET": "s3cret", "PYTHONPATH": "/founder/site",
        "XDG_DATA_HOME": "/founder/.local/share", "XDG_CONFIG_HOME": "/founder/.config",
        "HOMEDRIVE": "C:", "HOMEPATH": r"\Users\founder", "SSH_AUTH_SOCK": "/founder/agent",
        "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_CONFIG_DIR": "/founder/.claude",
    }
    NEEDED = {
        "PATH": "/usr/bin", "SYSTEMROOT": r"C:\Windows", "SYSTEMDRIVE": "C:",
        "WINDIR": r"C:\Windows", "COMSPEC": r"C:\Windows\cmd.exe", "PATHEXT": ".COM;.EXE",
        "TEMP": r"C:\Temp", "TMP": r"C:\Temp", "TMPDIR": "/tmp", "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
    }

    def test_none_of_the_founders_variables_reach_the_sandbox(self):
        env = hostos.sandbox_env(self.HOME, base={**self.FOUNDERS, **self.NEEDED})
        self.assertEqual([], sorted(set(self.FOUNDERS) & set(env)))

    def test_nor_from_this_processs_own_environment(self):
        with mock.patch.dict(os.environ, {**self.FOUNDERS, **self.NEEDED}):
            env = hostos.sandbox_env(self.HOME)
            hostos.enter_sandbox(self.HOME)
            entered = dict(os.environ)
        self.assertEqual([], sorted(set(self.FOUNDERS) & set(env)))
        self.assertEqual([], sorted(set(self.FOUNDERS) & set(entered)))

    def test_what_windows_and_the_interpreter_need_is_carried(self):
        env = hostos.sandbox_env(self.HOME, base={**self.FOUNDERS, **self.NEEDED})
        for name, value in self.NEEDED.items():
            self.assertEqual(value, env.get(name), name)
        self.assertEqual(self.HOME, env["HOME"])
        self.assertEqual(self.HOME, env["USERPROFILE"])

    def test_a_name_is_matched_in_any_case_as_windows_does(self):
        env = hostos.sandbox_env(self.HOME, base={"Path": "C:\\bin", "SystemRoot": "C:\\Windows",
                                                  "Git_Dir": "/founder/.git"})
        self.assertEqual("C:\\bin", env.get("Path"))
        self.assertEqual("C:\\Windows", env.get("SystemRoot"))
        self.assertNotIn("Git_Dir", env)

    def test_what_the_caller_keeps_is_carried_and_nothing_beside_it(self):
        env = hostos.sandbox_env(self.HOME, keep=("CLAUDE_BP_", "GH_HOST"),
                                 base={**self.FOUNDERS, "CLAUDE_BP_X": "1"})
        self.assertEqual("1", env["CLAUDE_BP_X"])
        self.assertEqual("ghe.example", env["GH_HOST"])
        for name in ("GH_CONFIG_DIR", "CLAUDE_CODE_SESSION_ID", "GIT_DIR"):
            self.assertNotIn(name, env)

    def test_git_reads_only_the_sandboxs_config(self):
        env = hostos.sandbox_env(self.HOME, base=self.FOUNDERS)
        self.assertEqual(os.devnull, env["GIT_CONFIG_GLOBAL"])
        self.assertEqual("1", env["GIT_CONFIG_NOSYSTEM"])
        self.assertNotIn("GIT_CONFIG_GLOBAL", hostos.sandbox_env(self.HOME, git=False,
                                                                 base=self.FOUNDERS))


class TestTheDoctorWhereNoProcIs(RepoCase):
    """#443: where no /proc lists a process's parents, Windows and macOS, `CLAUDE_PID` cannot be
    checked against them, and `claude_process` names no CLI there by design (decision 0134). The
    doctor failed that check on every such machine."""

    def test_a_cli_that_cannot_be_checked_is_not_a_failure(self):
        config_dir = self.tmp / "claude-config"
        (config_dir / "sessions").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config_dir), "CLAUDE_PID": "4242"}), \
                mock.patch.object(claude_process, "ancestors", return_value=None):
            result = doctor().check_claude_code_names_its_cli()
        self.assertTrue(result.ok, result.detail)

    def test_where_proc_is_a_cli_named_wrongly_still_fails(self):
        if not hostos.has_proc():
            self.skipTest("the ancestry is read off /proc")
        config_dir = self.tmp / "claude-config"
        (config_dir / "sessions").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config_dir), "CLAUDE_PID": "999999999"}):
            result = doctor().check_claude_code_names_its_cli()
        self.assertFalse(result.ok, result.detail)


class TestTheDoctorWhereNoShIsOnPath(unittest.TestCase):
    """Card 0294: Git for Windows puts only `Git\\cmd` on PATH, so there is no `sh`; install.ps1's
    doctor failed `check_sessions_see_each_other` with FileNotFoundError and refused the install."""

    def test_sessions_started_through_an_intermediate_still_see_each_other(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        tmp = Path(held.name)
        git_cmd = tmp / "Git" / "cmd"
        git_cmd.mkdir(parents=True)
        (git_cmd / "git").symlink_to(shutil.which("git"))
        doc = doctor()
        env = {**hostos.sandbox_env(tmp / "home"), "PATH": str(git_cmd)}
        with mock.patch.dict(os.environ, env, clear=True):
            result = doc.check_sessions_see_each_other(doc.make_repo(tmp))
        self.assertTrue(result.ok, result.detail)


class TestAPathTheGateComparesIsGitsForm(RepoCase):
    """pre-tool spoke a written file as `str(relative_to(...))`, which is `src\\a.py` on Windows,
    where every lease, card and protected path it is compared with is git's `src/a.py`."""

    def test_the_target_of_a_write_is_written_with_forward_slashes(self):
        gate = gate_module("pre-tool")
        source = Path(gate.__file__).read_text(encoding="utf-8")
        found = re.findall(r"str\([^()\n]*\.relative_to\([^\n]*", source)
        self.assertEqual([], found)


# Where a later session may still call one of these directly, with the reason. Empty is the aim.
ALLOWED = {
    "hostos.py": "the one module",
}
_OS_CALLS = {"replace", "rename", "kill", "killpg"}
_PROC_LITERAL = re.compile(r"^/proc(?:/|$)")


def _python_sources() -> list[Path]:
    lib = sorted((REPO_ROOT / "plugin" / "lib").rglob("*.py"))
    bins = [path for path in sorted((REPO_ROOT / "plugin" / "bin").iterdir())
            if path.is_file() and not path.suffix
            and path.read_bytes()[:40].startswith(b"#!") and b"python" in path.read_bytes()[:40]]
    return lib + bins


def _os_call(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os":
        return f"os.{node.attr}" if node.attr in _OS_CALLS else ""
    if isinstance(node, ast.ImportFrom) and node.module == "os":
        return ", ".join(f"from os import {a.name}" for a in node.names if a.name in _OS_CALLS)
    return ""


def _ctypes(node: ast.AST) -> str:
    if isinstance(node, ast.Import) and any(a.name.split(".")[0] == "ctypes" for a in node.names):
        return "import ctypes"
    if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "ctypes":
        return "from ctypes import"
    return ""


def _path_move(node: ast.AST) -> str:
    """`Path.replace(target)` or `Path.rename(target)`: one argument, which no `str` method takes."""
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("replace", "rename") and len(node.args) == 1
            and not node.keywords and not isinstance(node.args[0], ast.Starred)):
        return f"Path.{node.func.attr}"
    return ""


# The questions about a path that raise for a name no file can have (#452): `hostos` asks each.
_PATH_QUESTIONS = {"is_file", "is_dir", "exists", "is_symlink", "resolve"}


def _path_question(node: ast.AST) -> str:
    """`<path>.is_file()` and its siblings, or `os.path.realpath(…)`: a word of a shell line or a
    tool's path past 255 bytes, or holding a NUL, raised in them and crashed the gate."""
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return ""
    func = node.func
    if func.attr in _PATH_QUESTIONS and not node.args and not node.keywords:
        return "" if _the_programs_own(func.value) else f"Path.{func.attr}"
    return "os.path.realpath" if func.attr == "realpath" and _os_path(func.value) else ""


def _os_path(node: ast.AST) -> bool:
    return (isinstance(node, ast.Attribute) and node.attr == "path"
            and isinstance(node.value, ast.Name) and node.value.id == "os")


def _the_programs_own(node: ast.AST) -> bool:
    """`Path(__file__)`: where this program is, which no input names. A gate finds its library by
    it before `hostos` can be imported."""
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Path"
            and len(node.args) == 1 and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "__file__")


def _proc(node: ast.AST) -> str:
    """A path literal under /proc, an f-string's literal part included."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and _PROC_LITERAL.match(node.value):
        return repr(node.value)
    return ""


def _platform_calls(tree: ast.AST) -> list[tuple[int, str]]:
    return [(getattr(node, "lineno", 0), said) for node in ast.walk(tree)
            for said in (sense(node) for sense in (_os_call, _ctypes, _path_move, _proc,
                                                    _path_question)) if said]


class TestEveryPlatformCallIsInOneModule(unittest.TestCase):
    """The recurrence guard: a replace, a rename, a signal, ctypes, a read of /proc or a question
    about a path (`is_file`, `is_dir`, `exists`, `is_symlink`, `resolve`, `os.path.realpath`)
    written anywhere but `hostos` is the class of #439, #442 and #452 coming back."""

    def test_no_platform_call_outside_hostos(self):
        found = {}
        for path in _python_sources():
            if path.name in ALLOWED:
                continue
            calls = _platform_calls(ast.parse(path.read_text(encoding="utf-8"), str(path)))
            if calls:
                found[str(path.relative_to(REPO_ROOT))] = calls
        self.maxDiff = None
        self.assertEqual({}, found, "use claude_bestpractice.hostos instead")

    def test_the_sweep_sees_each_form(self):
        source = ("import os, ctypes\nfrom pathlib import Path\nos.replace(a, b)\nos.kill(1, 0)\n"
                  "Path('a').rename(b)\np.replace(q)\nopen(f'/proc/{pid}/stat')\nPath('/proc')\n"
                  "'text'.replace('a', 'b')\np.is_file()\nPath(a).resolve()\nos.path.realpath(a)\n"
                  "hostos.is_file(p)\nentry.is_file(follow_symlinks=False)\nPath(__file__).resolve()\n")
        self.assertEqual(10, len(_platform_calls(ast.parse(source))), _platform_calls(ast.parse(source)))

    def test_no_path_is_compared_as_a_string_prefix(self):
        """`str(path) + "/"` as a prefix is POSIX-only: Windows paths use backslashes (#443)."""
        pattern = re.compile(r"str\([^\n]*\)\s*\+\s*[\"']/[\"']")
        found = [f"{path.relative_to(REPO_ROOT)}:{n}" for path in _python_sources()
                 for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                 if pattern.search(line)]
        self.assertEqual([], found)


if __name__ == "__main__":
    unittest.main()
