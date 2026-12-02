"""Which Claude Code CLI a process runs under, and what that CLI holds, as Claude Code says it.

Nothing here reads a process's name. A name is what a process calls itself: a wrapper started
as `exec -a claude` was taken for the CLI and trusted as the session's owner, while a CLI
started by its real path (`~/.local/share/claude/versions/2.1.332`) was passed over and the walk
went on to the next `claude` above it, which for a `claude -p` a chat ran is the chat (card
0046). Claude Code states both answers itself:

- `CLAUDE_PID`, which it puts on the environment of every hook, tool command, status line and
  plugin process it starts: its own pid, the one its `pkill` guard calls "the Claude CLI
  process". Measured on 2.1.332, every hook of a chat carries it. Everything below inherits it,
  so it names this process's CLI only while that CLI is still an ancestor of this process.
- Its session registry, `<config dir>/sessions/<pid>.json`, one file per running CLI, removed as
  it exits: `sessionId`, the conversation the CLI holds now, rewritten by `/clear` and
  `/resume`; `procStart`, its start time as `/proc/<pid>/stat` field 22 gives it; `pidDomain`,
  the machine and the pid namespace its pid is a number in. A file whose `procStart` is not
  the start time of the process holding that pid now was left by one that is gone.

Where neither speaks (no `/proc` on macOS or Windows, a Claude Code that sets no `CLAUDE_PID`
or keeps no registry) nothing is named, and the callers do as they do on a machine with no
`/proc` (decision 0134).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from . import hostos

PID_ENV = "CLAUDE_PID"
REGISTRY = "sessions"
MACHINE_ID = Path("/etc/machine-id")


def config_dir() -> Path:
    """Claude Code's own directory: `CLAUDE_CONFIG_DIR` where that is set, else `~/.claude`."""
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def registry_dir(under: Path | None = None) -> Path:
    """Where Claude Code keeps one file per running CLI: under the config dir `under`, which a
    CLI started with another `CLAUDE_CONFIG_DIR` lists itself in, else under this process's."""
    return (under or config_dir()) / REGISTRY


def _stat_fields(pid: int) -> list[bytes]:
    """`/proc/<pid>/stat` after the command name, which can itself hold ')'; empty where unread."""
    try:
        with open(hostos.proc(pid, "stat"), "rb") as handle:
            return handle.read().rsplit(b")", 1)[1].split()
    except (OSError, IndexError):
        return []


def start_time(pid: int) -> str:
    """The process's start in clock ticks since boot (field 22), as Claude Code writes
    `procStart`; "" where the kernel does not say. No two processes of one boot share a pid
    and a start time."""
    fields = _stat_fields(pid)
    try:
        return fields[19].decode("ascii")
    except (IndexError, UnicodeDecodeError):
        return ""


def parent_of(pid: int) -> int:
    """The parent's pid, 0 where it cannot be read."""
    fields = _stat_fields(pid)
    try:
        return int(fields[1])
    except (IndexError, ValueError):
        return 0


def ancestors(pid: int) -> set[int] | None:
    """Every process above `pid`; None where `pid`'s own entry cannot be read, and the chain
    as far as it could be read where one above it cannot."""
    if not _stat_fields(pid):
        return None
    seen: set[int] = set()
    current = parent_of(pid)
    while current > 1 and current not in seen:
        seen.add(current)
        current = parent_of(current)
    return seen


def pid_domain() -> str:
    """This process's machine and pid namespace, written as Claude Code writes `pidDomain` on
    Linux: `linux:<machine id>:<the /proc/self/ns/pid link>`."""
    try:
        machine = MACHINE_ID.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        machine = ""
    return f"linux:{machine}:{hostos.pid_namespace()}"


def registered(pid: int, under: Path | None = None) -> dict[str, Any] | None:
    """Claude Code's registry entry for the CLI running as `pid`, in the registry of the config
    dir `under` (this process's where None), or None: no entry, one that cannot be read, one
    left by a process that no longer holds the pid (its `procStart` is another start time), or
    one whose pid is a number in another pid namespace."""
    if pid <= 0:
        return None
    try:
        entry = json.loads((registry_dir(under) / f"{pid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(entry, dict):
        return None
    started = start_time(pid)
    if not started or str(entry.get("procStart") or "") != started:
        return None
    domain = entry.get("pidDomain")
    if isinstance(domain, str) and domain != pid_domain():
        return None
    return entry


def keeps_a_registry(under: Path | None = None) -> bool:
    """Does the Claude Code of this machine list its CLIs (under the config dir `under`, this
    process's where None)? An older one, or a config directory it never ran in, has no
    registry, and then no pid's absence from it says anything."""
    return hostos.is_dir(registry_dir(under))


def cli_of_this_process() -> int:
    """The pid of the Claude Code CLI this process runs under, as that CLI said it in
    `CLAUDE_PID`; 0 where none did, or where the one named is no longer above this process
    (a daemon a session started, reparented once it left)."""
    try:
        named = int(os.environ.get(PID_ENV, "") or 0)
    except ValueError:
        return 0
    above = ancestors(os.getpid()) if named > 1 else None
    return named if above and named in above else 0
