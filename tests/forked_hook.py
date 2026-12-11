"""Run a gate of `plugin/bin` the way the harness does, without paying for a fresh interpreter.

Most of the suite's time went to starting the plugin's own hooks (card 0160): 1,491 session
starts, 2,390 pre-tool calls and 518 Stops in one run, each a new Python that imported the whole
library before it read its event, about three quarters of every call's CPU. Here the test's own
process forks: the child takes the event on its stdin, the cwd and environment it is given, and
runs the script as `__main__` with the library imported afresh (from `sys.modules` left by the
parent, with every module of the plugin dropped first, so no cache and no mock of the test's
reaches it), then exits with the script's status. What a gate sees of its process is what a
spawned one sees: its own pid, the test process as its parent, the descriptors 0, 1 and 2 as
pipes and nothing else open, so session identity by process (decisions 0046, 0192), locks by pid
and exit codes read the same.

What a fork cannot give is a new interpreter's start: `-X` flags, `PYTHON*` and locale
variables read before any code runs. A call whose environment changes one of those is spawned, as
is every call where there is no fork (Windows) and every call under `CLAUDE_BP_TEST_SPAWN_HOOKS=1`,
which runs the whole suite the old way to compare. A test about the process itself spawns by
asking for it (`spawn=True`, `RepoCase.hooks_spawned`).
"""

from __future__ import annotations

import builtins
import contextlib
import gc
import io
import json
import os
import selectors
import subprocess
import sys
import threading
import time
import traceback
import types
import warnings
from pathlib import Path

SPAWN_ENV = "CLAUDE_BP_TEST_SPAWN_HOOKS"
# Read by an interpreter as it starts, before any code of the gate runs: a fork inherits the
# parent's reading of them, so a call that changes one is spawned.
_STARTUP_PREFIXES = ("PYTHON", "LC_", "LANG")
_LIBRARY = "claude_bestpractice"
# A fresh interpreter's warning filters (no -W, no PYTHONWARNINGS): the test runner's own, which
# unittest sets to "default", would print to the gate's stderr what a spawned gate never prints.
_FRESH_FILTERS = (
    ("default", DeprecationWarning, "__main__"),
    ("ignore", DeprecationWarning, None),
    ("ignore", PendingDeprecationWarning, None),
    ("ignore", ImportWarning, None),
    ("ignore", ResourceWarning, None),
)
_COMPILED: dict[str, tuple[float, types.CodeType]] = {}


def can_fork() -> bool:
    return hasattr(os, "fork") and sys.platform != "win32" and os.environ.get(SPAWN_ENV) != "1"


def _startup_changed(env: dict | None) -> bool:
    if env is None:
        return False
    keys = {k for k in (*env, *os.environ) if k.startswith(_STARTUP_PREFIXES)}
    return any(env.get(k) != os.environ.get(k) for k in keys)


def run_gate(script: Path, event_text: str, cwd, env: dict | None = None, timeout: float = 180,
             spawn: bool = False) -> subprocess.CompletedProcess:
    """`subprocess.run([python, script], input=event_text, capture_output=True, text=True,
    cwd=cwd, env=env, timeout=timeout)`, forked where nothing about the call needs a new process."""
    argv = [sys.executable, str(script)]
    if spawn or not can_fork() or _startup_changed(env):
        return subprocess.run(argv, input=event_text, capture_output=True, text=True,
                              cwd=str(cwd), timeout=timeout, env=env)
    code = _compiled(Path(script))
    data = event_text.encode("utf-8")
    in_r, in_w = os.pipe()
    out_r, out_w = os.pipe()
    err_r, err_w = os.pipe()
    with warnings.catch_warnings():
        # A pytest-xdist worker has execnet's thread beside this one. The child touches nothing
        # of it: it reads no lock that thread could hold but the import lock and the allocator's,
        # which CPython and libc re-make in a forked child.
        warnings.filterwarnings("ignore", "This process .* is multi-threaded", DeprecationWarning)
        pid = os.fork()
    if pid == 0:  # pragma: no cover - the child ends in os._exit
        _child(code, Path(script), str(cwd), env, (in_r, out_w, err_w))
    for fd in (in_r, out_w, err_w):
        os.close(fd)
    try:
        out, err = _communicate(pid, in_w, out_r, err_r, data, timeout, argv)
    finally:
        for fd in (in_w, out_r, err_r):
            with contextlib.suppress(OSError):  # stdin is already closed once it was all sent
                os.close(fd)
    _, status = os.waitpid(pid, 0)
    return subprocess.CompletedProcess(argv, os.waitstatus_to_exitcode(status),
                                       _text(out), _text(err))


def _compiled(script: Path) -> types.CodeType:
    key = str(script)
    stamp = script.stat().st_mtime
    held = _COMPILED.get(key)
    if held is None or held[0] != stamp:
        held = (stamp, compile(script.read_bytes(), key, "exec", dont_inherit=True))
        _COMPILED[key] = held
    return held[1]


def _text(raw: bytes) -> str:
    """Decoded as `text=True` decodes: the locale's encoding, universal newlines."""
    return io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8").read()


def _communicate(pid: int, in_w: int, out_r: int, err_r: int, data: bytes, timeout: float,
                 argv: list) -> tuple[bytes, bytes]:
    """Feed stdin and read both outputs to their end, as `Popen.communicate` does: a
    descendant still holding a pipe is waited for, and a gate past `timeout` is killed."""
    deadline = time.monotonic() + timeout
    chunks = {out_r: [], err_r: []}
    sel = selectors.DefaultSelector()
    os.set_blocking(in_w, False)
    if data:
        sel.register(in_w, selectors.EVENT_WRITE)
    else:
        os.close(in_w)
    sel.register(out_r, selectors.EVENT_READ)
    sel.register(err_r, selectors.EVENT_READ)
    sent = 0
    while sel.get_map():
        left = deadline - time.monotonic()
        if left <= 0:
            os.kill(pid, 9)
            os.waitpid(pid, 0)
            raise subprocess.TimeoutExpired(argv, timeout, b"".join(chunks[out_r]),
                                            b"".join(chunks[err_r]))
        for key, _ in sel.select(left):
            fd = key.fd
            if fd == in_w:
                try:
                    sent += os.write(fd, data[sent:sent + 65536])
                except BrokenPipeError:
                    sent = len(data)
                if sent >= len(data):
                    sel.unregister(fd)
                    os.close(fd)
                continue
            piece = os.read(fd, 65536)
            if piece:
                chunks[fd].append(piece)
            else:
                sel.unregister(fd)
    sel.close()
    return b"".join(chunks[out_r]), b"".join(chunks[err_r])


def _child(code: types.CodeType, script: Path, cwd: str, env: dict | None, fds) -> None:  # pragma: no cover
    """The gate's process, from the fork to its exit: never returns."""
    status = 1
    try:
        _become_the_gate(script, cwd, env, fds)
        status = _run(code, script)
    finally:
        os._exit(status)


def _become_the_gate(script: Path, cwd: str, env: dict | None, fds) -> None:  # pragma: no cover
    """What a new interpreter running `script` would have: its stdio on the pipes and nothing
    else open, its cwd and environment, a library not yet imported, fresh warning filters."""
    in_r, out_w, err_w = fds
    os.dup2(in_r, 0)
    os.dup2(out_w, 1)
    os.dup2(err_w, 2)
    # Nothing of the test process stays open, as `close_fds` leaves a spawned gate; and nothing
    # of it is collected here, where a stale file object could close a descriptor the gate opened.
    for fd in _open_fds():
        if fd > 2:
            with contextlib.suppress(OSError):
                os.close(fd)
    gc.freeze()
    os.chdir(cwd)
    if env is not None:
        os.environ.clear()
        os.environ.update(env)
    for name in [n for n in sys.modules if n == _LIBRARY or n.startswith(_LIBRARY + ".")]:
        del sys.modules[name]
    warnings.resetwarnings()
    for action, category, module in reversed(_FRESH_FILTERS):
        warnings.filterwarnings(action, category=category, module=module or "")
    sys.stdin = sys.__stdin__ = io.TextIOWrapper(io.open(0, "rb", closefd=False), encoding="utf-8")
    sys.stdout = sys.__stdout__ = io.TextIOWrapper(io.open(1, "wb", closefd=False), encoding="utf-8")
    sys.stderr = sys.__stderr__ = io.TextIOWrapper(io.open(2, "wb", closefd=False), encoding="utf-8",
                                                   errors="backslashreplace", line_buffering=True)
    sys.argv = [str(script)]
    sys.path.insert(0, str(script.parent))


def _run(code: types.CodeType, script: Path) -> int:  # pragma: no cover
    """Run `code` as `__main__` and end as an interpreter ends: its status, its threads
    waited for, its output flushed."""
    main = types.ModuleType("__main__")
    main.__dict__.update({"__file__": str(script), "__builtins__": builtins,
                          "__cached__": None, "__loader__": None, "__spec__": None})
    sys.modules["__main__"] = main
    try:
        exec(code, main.__dict__)
        status = 0
    except SystemExit as stop:
        status = _exit_status(stop.code)
    except BaseException:  # noqa: BLE001 - what an interpreter does with an uncaught one
        traceback.print_exc()
        status = 1
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and not thread.daemon:
            thread.join()
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except OSError:
        status = 120  # what CPython exits with when its output cannot be flushed
    return status


def _exit_status(code) -> int:
    if code is None:
        return 0
    if isinstance(code, int):
        return code & 0xFF
    print(code, file=sys.stderr)
    return 1


def _open_fds() -> list[int]:
    """This process's open descriptors, read off the system's list of them: `os.closerange` up
    to the limit (a million here) took 0.22 CPU-s a call, more than the import it spares."""
    for listing in ("/proc/self/fd", "/dev/fd"):
        with contextlib.suppress(OSError):
            return [int(name) for name in os.listdir(listing) if name.isdigit()]
    return list(range(3, 4096))
