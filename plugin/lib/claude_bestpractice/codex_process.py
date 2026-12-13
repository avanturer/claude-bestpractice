"""Which Codex process a hook or a CLI runs under, as the process table says it.

Codex names no process to its hooks: no `CLAUDE_PID`, no registry, no session on the environment
(measured on 0.177.4). What stands above a hook is the app's own binary: on Windows
`codex.exe` (the desktop app's, under WindowsApps) above `powershell.exe` and the `.cmd` shim, on
POSIX `codex` above `$SHELL -lc`. The first of them above this process is the owner, with its
start time, so a pid handed to another process later is not taken for it.

It proves the app runs, not the chat: one app-server serves many threads, and a thread closed
in a running app leaves its owner standing. `sessions` reads it beside `SessionEnd` and the
rollout's last write for that reason (card 0281).
"""

from __future__ import annotations

import os

from . import hostos
from .claude_process import parent_of, start_time

# The image Codex runs as; the npm launcher above it is `node`, and is passed over.
IMAGES = frozenset({"codex", "codex.exe"})

# How far up a walk goes: a chain longer than this is a loop of reused pids, not a process tree.
MAX_DEPTH = 64

_TH32CS_SNAPPROCESS = 0x2
_MAX_PATH = 260


def owner() -> tuple[int, str]:
    """(pid, start time) of the first Codex process above this one; (0, "") where none is, or
    where the process table cannot be read (macOS)."""
    chain = _windows_chain() if hostos.windows() else _posix_chain()
    for pid, image in chain:
        if image.lower() in IMAGES:
            started = start_time(pid)
            return (pid, started) if started else (0, "")
    return 0, ""


def runs(pid: int, started: str) -> bool:
    """Is `pid` still the process that started at `started`? False where either is unknown."""
    return pid > 0 and bool(started) and hostos.pid_alive(pid) and start_time(pid) == started


def _posix_chain() -> list[tuple[int, str]]:
    """(pid, image) of every process above this one, nearest first, as `/proc` names them."""
    if not hostos.has_proc():
        return []
    chain: list[tuple[int, str]] = []
    current = parent_of(os.getpid())
    while current > 1 and len(chain) < MAX_DEPTH and current not in {pid for pid, _ in chain}:
        chain.append((current, _image(current)))
        current = parent_of(current)
    return chain


def _image(pid: int) -> str:
    """The name the kernel gives the process's executable: `comm`, which an exec sets from the
    file it ran (15 bytes at most, which `codex` is well within)."""
    try:
        return hostos.proc(pid, "comm").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _windows_chain() -> list[tuple[int, str]]:
    """(pid, image) of every process above this one, nearest first, from one process snapshot.

    Windows keeps a parent's pid after the parent exits and hands the number out again, so a
    "parent" created after its child is a stranger holding a reused pid, and the walk stops there.
    """
    table = _windows_processes()
    chain: list[tuple[int, str]] = []
    child = os.getpid()
    born = hostos.process_created(child)
    while child in table and len(chain) < MAX_DEPTH:
        parent = table[child][0]
        if parent <= 0 or parent not in table or parent in {pid for pid, _ in chain}:
            break
        parent_born = hostos.process_created(parent)
        if born and parent_born and int(parent_born) > int(born):
            break
        chain.append((parent, table[parent][1]))
        child, born = parent, parent_born
    return chain


def _windows_processes() -> dict[int, tuple[int, str]]:
    """{pid: (parent pid, image)} for every process, from CreateToolhelp32Snapshot; {} where
    Windows will not say."""
    import ctypes
    from ctypes import wintypes

    kernel = hostos.kernel32()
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
