"""What Windows does differently from POSIX, answered in one place (#439, #442, #443).

Every call whose behaviour differs on Windows goes through here: replacing and removing a file
another process may hold open, asking whether a pid is alive, signalling a process, reading
`/proc`, loading `kernel32`, and the environment a sandboxed child runs in. Written at each call
site, every Windows fix reached the site it was reported at and the next site shipped the same
defect: the store's own pid probe had Windows' while `sessions.pid_alive` called every pid
alive there, and `atomic_write` retried nothing where nine other replaces did not either.

`tests/test_hostos.py` fails on `os.replace`, `os.rename`, `os.kill`, `os.killpg`, `ctypes`, a
`/proc` path literal or a one-argument `.replace`/`.rename` anywhere under `plugin/` but here.
Standard library only, and nothing from this package: everything else imports this.
"""

from __future__ import annotations

import contextlib
import errno
import os
import signal
import stat
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Callable


def windows() -> bool:
    """Is this Windows? Asked at each call, never cached, so a test stands Windows in anywhere."""
    return os.name == "nt"


def _posix() -> bool:
    return os.name == "posix" and not windows()


# --------------------------------------------------------------------------- files

# Windows refuses to replace or remove a file while another process holds it open without
# FILE_SHARE_DELETE, which is how Python opens every file: PermissionError, WinError 5 or 32,
# until the holder closes it. Every hook reads session records, so a write met a sibling's read
# on any busy machine and the gate crashed (#439). A reader holds a file for one read; this waits
# about a second in all, then raises what Windows said.
_WAITS = (0.01, 0.02, 0.04, 0.08, 0.15, 0.25, 0.45)


def _patiently(call: Callable[..., Any], *args: Any) -> Any:
    """`call(*args)`, retried over `_WAITS` on Windows while it raises PermissionError. Elsewhere
    a PermissionError is a real permission and is raised at once."""
    for wait in (*_WAITS, None):
        try:
            return call(*args)
        except PermissionError:
            if wait is None or not windows():
                raise
            time.sleep(wait)
    return None


def replace(src: str | os.PathLike, dst: str | os.PathLike) -> None:
    """`os.replace`: atomic on one filesystem, and on Windows waiting out a reader of either."""
    _patiently(os.replace, src, dst)


def unlink(path: str | os.PathLike) -> None:
    """Remove `path`, waiting out a reader on Windows. One already gone is not an error."""
    try:
        _patiently(os.unlink, path)
    except FileNotFoundError:
        return


# git writes each loose object read-only, and Windows refuses to delete a read-only file: the
# doctor's `shutil.rmtree(tmp, ignore_errors=True)` swallowed the refusal and every run there left
# its directory in %TEMP% (card 0113). POSIX refuses the same removal where the parent directory
# lacks write permission. `onerror` below 3.12, where `onexc` is not yet; 3.12 warns on `onerror`.
# `tests/test_the_doctor_leaves_windows_as_it_was.py` fails on a `shutil.rmtree` anywhere else.
def remove_tree(path: str | os.PathLike, ignore_errors: bool = True) -> None:
    """`shutil.rmtree(path)` with what it protects: an entry refused as it stands is given write
    permission (Windows: the read-only attribute cleared; POSIX: its directory made writable)
    and removed again. A path not there is no error. `ignore_errors=False` raises what still
    refuses; by default the rest of the tree goes and the refusal is dropped."""
    import shutil

    def again(func: Callable[..., Any], entry: str, exc: Any) -> None:
        error = exc[1] if isinstance(exc, tuple) else exc
        if func in (os.unlink, os.remove, os.rmdir) and not isinstance(error, FileNotFoundError):
            error = _removed_writable(func, entry)
        if error is not None and not ignore_errors and not isinstance(error, FileNotFoundError):
            raise error

    if not os.path.lexists(path):
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=again)
    else:
        shutil.rmtree(path, onerror=again)


def _removed_writable(func: Callable[..., Any], entry: str) -> OSError | None:
    """`func(entry)` again once `entry` and its directory may be written: what still refused."""
    for target, mode in ((entry, stat.S_IWRITE | stat.S_IREAD), (os.path.dirname(entry), stat.S_IRWXU)):
        with contextlib.suppress(OSError):
            os.chmod(target, os.stat(target).st_mode | mode)
    try:
        _patiently(func, entry)
    except FileNotFoundError:
        return None
    except OSError as refused:
        return refused
    return None


def exists_error(exc: OSError) -> bool:
    """Did an O_CREAT|O_EXCL open fail because the file is there? EEXIST everywhere, and on Windows
    EACCES too: a file being deleted keeps its name until its last handle closes, and creating it
    then is refused as access denied. A lock file is exactly such a file between two holders."""
    return exc.errno == errno.EEXIST or (windows() and exc.errno == errno.EACCES)


@contextlib.contextmanager
def command_lock(path: Path, *, wait: bool) -> Iterator[dict]:
    """Hold a command's lock and yield the arguments its subprocess needs to share it.

    Windows can kill just the wrapper. An exclusive open survives in the check through
    its inherited handle, whereas a byte-range lock dies with the process that took it.
    """
    if not windows():
        import fcntl

        with open(path, "a+b") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield {}
        return

    import subprocess
    import _winapi

    # OPEN_ALWAYS, with no sharing. Only ERROR_SHARING_VIOLATION means another holder.
    open_always = 4
    while True:
        try:
            lock = _winapi.CreateFile(str(path), _winapi.GENERIC_WRITE, 0, 0, open_always, 0, 0)
            break
        except OSError as exc:
            if exc.winerror != 32:
                raise
            if not wait:
                raise BlockingIOError(errno.EAGAIN, exc.strerror) from exc
            time.sleep(0.1)
    try:
        os.set_handle_inheritable(lock, True)
        yield {"startupinfo": subprocess.STARTUPINFO(lpAttributeList={"handle_list": [lock]})}
    finally:
        _winapi.CloseHandle(lock)


# --------------------------------------------------------------------------- paths

# A path built from a word of a shell line or from a tool's input may be no file's name at all:
# a component past the 255 bytes one may hold, a whole past PATH_MAX, a NUL byte. Before Python
# 3.14 `Path.is_file`, `is_dir`, `exists` and `is_symlink` raise OSError (ENAMETOOLONG) for
# such a name, and `Path.resolve` raises ValueError on a NUL everywhere (RuntimeError on a
# symlink loop before 3.13). A gate that raises fails closed: `grep -rn x <5,000 characters>`
# was refused as a crash and filed as a defect (#452). `os.path` answers False for every such
# name, on every version and on Windows. So every one of these questions is asked here, and
# `tests/test_hostos.py` fails on the `Path` method anywhere else under `plugin/`.


def is_file(path: str | os.PathLike) -> bool:
    """`Path.is_file()`, False for a name no file can have."""
    return os.path.isfile(path)


def is_dir(path: str | os.PathLike) -> bool:
    """`Path.is_dir()`, False for a name no directory can have."""
    return os.path.isdir(path)


def exists(path: str | os.PathLike) -> bool:
    """`Path.exists()`, False for a name nothing can have."""
    return os.path.exists(path)


def is_symlink(path: str | os.PathLike) -> bool:
    """`Path.is_symlink()`, False for a name no link can have."""
    return os.path.islink(path)


def resolve(path: str | os.PathLike) -> Path:
    """`Path.resolve()`; for a name that cannot be resolved, the absolute path as written, which
    names the same place to anything that compares it and no file to anything that opens it."""
    try:
        return Path(path).resolve()
    except (OSError, ValueError, RuntimeError):
        return Path(os.path.abspath(path))


def nameable(path: str | os.PathLike) -> bool:
    """Could a file have this name at all: no NUL, and the filesystem's encoding takes it (a lone
    surrogate such as U+D800 it does not). A word that fails this names no file, and handed to a
    process as an argument it raises (ValueError, UnicodeEncodeError) before the process starts."""
    try:
        return b"\0" not in os.fsencode(path)
    except (UnicodeEncodeError, TypeError):
        return False


def realpath(path: str | os.PathLike) -> str:
    """`os.path.realpath`, which raises ValueError on a NUL; the absolute path then, as `resolve`."""
    try:
        return os.path.realpath(path)
    except (OSError, ValueError):
        return os.path.abspath(path)


# --------------------------------------------------------------------------- processes

# What OpenProcess leaves in GetLastError for a pid no process holds, the exit code
# GetExitCodeProcess reports for one still running, and the one right a query needs.
ERROR_INVALID_PARAMETER = 87
STILL_ACTIVE = 259
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def pid_alive(pid: int) -> bool:
    """Is a process with this pid running? "Cannot tell" answers yes.

    That is the rule of every caller: a wrong "dead" reaps a working session's record or steals a
    live holder's lock, while a wrong "alive" waits out a backstop (the heartbeat ceiling, a lock's
    mtime). `PermissionError` from signal 0 means another user's process, which exists.

    NEVER `os.kill` on Windows. There signal 0 is CTRL_C_EVENT and every other signal goes through
    TerminateProcess, so the probe interrupts or kills the process it asks about: a sibling Claude
    Code session, on a founder's machine. Windows is asked through a handle that can only query.
    """
    if pid <= 0:
        return False
    if windows():
        return _windows_pid_alive(pid)
    if not _posix():
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _windows_pid_alive(pid: int) -> bool:
    """Windows' own answer: OpenProcess, then GetExitCodeProcess. Answered "alive" for every pid
    until 2.23.4, and a lock a killed hook left stood for the whole mtime backstop (#406, #407). A
    reused pid reads alive; anything Windows will not say reads alive too."""
    import ctypes

    kernel = kernel32()
    if kernel is None:
        return True
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
    kernel.GetExitCodeProcess.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, 0, pid)
    if not handle:
        return _last_error() != ERROR_INVALID_PARAMETER
    try:
        code = ctypes.c_uint32()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == STILL_ACTIVE
    finally:
        kernel.CloseHandle(handle)


def process_created(pid: int) -> str:
    """When Windows started the process holding `pid`: GetProcessTimes' creation FILETIME (100 ns
    since 1601-01-01 UTC) in decimal, which is how Claude Code writes `procStart` there (measured
    on 2.1.337, card 0225). "" where this is not Windows, there is no kernel32, or Windows will not
    say: no process holds the pid, or this user may not open it."""
    if not windows():
        return ""
    import ctypes

    kernel = kernel32()
    if kernel is None:
        return ""

    class FileTime(ctypes.Structure):
        _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]

    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
    kernel.GetProcessTimes.argtypes = (ctypes.c_void_p,) + (ctypes.POINTER(FileTime),) * 4
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, 0, pid)
    if not handle:
        return ""
    try:
        created, exited, in_kernel, in_user = (FileTime() for _ in range(4))
        if not kernel.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                      ctypes.byref(in_kernel), ctypes.byref(in_user)):
            return ""
        return str((created.dwHighDateTime << 32) | created.dwLowDateTime)
    finally:
        kernel.CloseHandle(handle)


_TH32CS_SNAPPROCESS = 0x2
_MAX_PATH = 260


def windows_processes() -> dict[int, tuple[int, str]]:
    """{pid: (parent pid, image)} for every process, from CreateToolhelp32Snapshot; {} where
    Windows will not say or this is not Windows."""
    if not windows():
        return {}
    import ctypes
    from ctypes import wintypes

    kernel = kernel32()
    if kernel is None:
        return {}

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * _MAX_PATH)]

    kernel.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel.Process32FirstW.argtypes = (ctypes.c_void_p, ctypes.POINTER(Entry))
    kernel.Process32NextW.argtypes = (ctypes.c_void_p, ctypes.POINTER(Entry))
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    snapshot = kernel.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return {}
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        found: dict[int, tuple[int, str]] = {}
        listed = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while listed:
            found[int(entry.th32ProcessID)] = (int(entry.th32ParentProcessID), entry.szExeFile)
            listed = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        return found
    finally:
        kernel.CloseHandle(snapshot)

_KERNEL32: list[Any] = []


def kernel32() -> Any | None:
    """Windows' kernel32, loaded once, keeping each call's last error; None where there is none."""
    if not _KERNEL32:
        try:
            import ctypes

            _KERNEL32.append(ctypes.WinDLL("kernel32", use_last_error=True))  # type: ignore[attr-defined]
        except (ImportError, OSError, AttributeError):
            _KERNEL32.append(None)
    return _KERNEL32[0]


def _last_error() -> int:
    import ctypes

    return ctypes.get_last_error()  # type: ignore[attr-defined]


def stop(pid: int, force: bool = False) -> None:
    """Ask a process to end (SIGTERM), or end it (`force`, SIGKILL); gone or not ours is no error.

    POSIX only. Windows has no SIGKILL (`signal.SIGKILL` is an AttributeError there) and nothing
    in this plugin finds a process to stop on it: what runs in a tree is read off `/proc`."""
    if not _posix():
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)


def kill_group(pid: int, force: bool = True) -> bool:
    """SIGKILL the process group `pid` leads, or ask it to end (SIGTERM) where not `force`, as a
    shell's `kill -TERM -<group>` does. False where there are no process groups (Windows), and
    the caller ends the process itself."""
    if not _posix():
        return False
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL if force else signal.SIGTERM)
    return True


# --------------------------------------------------------------------------- /proc

def children_cpu_seconds() -> float | None:
    """The CPU-seconds, user and system, of every child process this one has waited for, and of
    theirs it waited for in turn: before and after a suite's run, what the run spent. None on
    Windows, which has no `resource` (decision 0147)."""
    if windows():
        return None
    try:
        import resource
    except ImportError:
        return None
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return used.ru_utime + used.ru_stime


# Linux's view of its processes. Absent on macOS and Windows: every reader of a path under it
# handles OSError, and decision 0134 says what each caller does where it is absent.
PROC = Path("/proc")


def proc(*parts: object) -> Path:
    """A path under /proc: `proc(pid, "stat")`, `proc("self", "ns", "pid")`, `proc()` itself."""
    return PROC.joinpath(*(str(part) for part in parts))


def has_proc() -> bool:
    return PROC.is_dir()


def pid_namespace() -> str:
    """This process's pid namespace as the kernel names it (`pid:[4026531836]`); "" where none.

    Two containers on one host share a boot and a clock but not a pid namespace, so a pid is a
    number in one namespace only: `store.lock_identity` and `claude_process.pid_domain` both
    carry this beside a pid."""
    try:
        return os.readlink(proc("self", "ns", "pid"))
    except OSError:
        return ""


# --------------------------------------------------------------------------- sandbox

# Where git reads no config but each repository's own: a founder's global core.hooksPath or
# commit-msg hook reaching a throwaway repository is what the doctor's sandbox is for.
GIT_ISOLATED = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
# What a program needs from the environment to start, and all a sandbox carries of it (decision
# 0147 rejects inheriting the founder's variables). Windows: SYSTEMROOT (Python's own socket and
# random init fail without it), WINDIR, SYSTEMDRIVE, COMSPEC and PATHEXT (how `shutil.which` and
# cmd find gh.cmd and git.exe), TEMP and TMP. POSIX: TMPDIR, the locale. The interpreter: the
# switches that decide how it starts and decodes, never PYTHONPATH, which would put a founder's
# copy of this package ahead of the one under test. Matched in any case, as Windows names them.
_CARRIED = frozenset({"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP",
                      "TMP", "TMPDIR", "LANG", "LANGUAGE", "TZ", "PYTHONHOME", "PYTHONUTF8",
                      "PYTHONIOENCODING", "PYTHONDONTWRITEBYTECODE"})
_CARRIED_PREFIXES = ("LC_",)


def sandbox_env(home: str | os.PathLike, keep: tuple[str, ...] = (), git: bool = True,
                base: dict[str, str] | None = None) -> dict[str, str]:
    """The environment of a child that must touch nothing of the founder's: of this process's own
    (`base`), only `_CARRIED` and the names starting with a prefix in `keep`, and every home a
    program reads pointed at `home`.

    Built up, never filtered down: dropping names one by one let the founder's GIT_DIR,
    GIT_INDEX_FILE and GH_CONFIG_DIR reach every gate the doctor tests, and whatever they export
    next would follow. HOME and USERPROFILE are the home (`Path.home()` reads USERPROFILE on
    Windows, #443); APPDATA and LOCALAPPDATA are where Windows programs keep config and caches
    (gh's `%APPDATA%\\GitHub CLI`). `git` adds `GIT_ISOLATED`.
    """
    wanted = tuple(prefix.upper() for prefix in keep) + _CARRIED_PREFIXES
    env = {name: value for name, value in (os.environ if base is None else base).items()
           if name.upper() in _CARRIED or name.upper().startswith(wanted)}
    home = os.fspath(home)
    env.update({"HOME": home, "USERPROFILE": home,
                "APPDATA": os.path.join(home, "AppData", "Roaming"),
                "LOCALAPPDATA": os.path.join(home, "AppData", "Local")})
    if git:
        env.update(GIT_ISOLATED)
    return env


def enter_sandbox(home: str | os.PathLike, keep: tuple[str, ...] = (), git: bool = True) -> None:
    """`sandbox_env` made this process's own environment, for its own calls and every child."""
    env = sandbox_env(home, keep, git)
    for name in [name for name in os.environ if name not in env]:
        del os.environ[name]
    os.environ.update(env)
