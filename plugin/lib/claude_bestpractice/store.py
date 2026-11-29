"""Storage substrate: two tiers, atomic writes, and locks that actually lock.

TIER A  <repo>/.claude/claude-bestpractice/   committed, one file per artifact, lifecycle in
                                     the directory name so a transition is `git mv`.
                                     Collision-free filenames mean N sessions produce
                                     N distinct adds and never a merge conflict.

TIER B  <git-common-dir>/claude-bestpractice/ ephemeral coordination. The only location that
                                     is shared by every worktree of one clone, is
                                     invisible to git, survives branch switches, and
                                     dies with the clone.

Tier B is entirely derivable from Tier A plus transcripts. `reindex` rebuilds it, and
that path is tested rather than assumed.
"""

from __future__ import annotations

import errno
import json
import os
import platform
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from .gitctx import GitContext

TIER_A_DIRNAME = ".claude/claude-bestpractice"
TIER_B_DIRNAME = "claude-bestpractice"

# The mtime backstop, for a holder whose liveness cannot be established: a lock from a
# different machine over a shared filesystem, or one whose payload never landed. Long
# enough that a slow but live holder is never robbed. A crashed holder on THIS machine
# does not wait for it — see `_lock_is_stale`.
LOCK_STALE_SECONDS = 120.0
LOCK_ACQUIRE_TIMEOUT = 10.0
LOCK_POLL_INTERVAL = 0.02


class LockTimeout(RuntimeError):
    """Raised when a lock could not be acquired within the timeout."""


# `str.isalnum()` is true for Cyrillic, so a Russian prompt produced a Cyrillic directory
# AND a Cyrillic branch. Git accepts both and then: the branch goes to the remote on the
# first push, `git worktree list` prints it octal-escaped (\320\277\320\276…), and macOS
# normalises the directory name differently from Linux, so the same repository on two
# machines disagrees about whether the tree exists. Reported from a real run.
#
# Transliterated rather than dropped, because the founder writes Russian. Dropped, a card's
# file name kept only its digits and Latin words: 39 of one board's 148 cards were named
# `0037-task.md` or `0092-20-5-95-42-9-588.md`.
TRANSLITERATION = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}


def ascii_words(text: str) -> list[str]:
    """The words of `text` a file or branch name can carry: ASCII, lower case, Cyrillic
    transliterated, everything else a separator."""
    out = []
    for char in text.lower():
        if char in TRANSLITERATION:
            out.append(TRANSLITERATION[char])
        elif char.isascii() and char.isalnum():
            out.append(char)
        else:
            out.append(" ")
    return "".join(out).split()


def tier_a(ctx: GitContext, *parts: str) -> Path:
    return ctx.worktree_root.joinpath(TIER_A_DIRNAME, *parts)


# A path that will never exist and can never be tracked. `git check-ignore` answers about a
# path whether or not it is on disk, but it reports NOTHING for a path already in the index,
# because a tracked file is not subject to exclude rules. Probing the directory itself, or
# any real task file, therefore answers "visible" the moment one file inside has been
# committed — a false all-clear in exactly the case that matters most, a repository that was
# healthy once and has been hidden since. Checked against git rather than reasoned about.
#
# At the ROOT of Tier A rather than inside the ledger. The ledger is deliberately kept out of
# git now — `worktree.hide` writes that rule itself, because every session writes cards into
# the one checkout they all share and tracking them refused the founder's `merge --ff-only`
# (#219) — so a probe inside it would report the plugin's own design as a fault, on every
# session start. What this asks is whether the COMMITTED half is reachable: the config the
# gates read, the stage ratchet, the attempts a later session must not blindly redo.
_VISIBILITY_PROBE = (".visibility-probe",)

# The ledger, which is expected to be invisible and is not a record anybody loses: the files
# stay in the main checkout and outlive every worktree. Excluded from the COUNT so the health
# line does not report the plugin's own rule as eleven records dying with the clone.
_LEDGER_PREFIX = "plan/"


def checkpoint_dir(ctx: GitContext) -> Path:
    """Where compaction checkpoints live: the MAIN checkout's Tier A, whichever tree writes.

    Written into the tree the session was standing in — and the hook's working directory
    follows the session into its worktree — each checkpoint was an untracked file there, so
    `git worktree remove` without `--force` refused that tree for good. The reaper could not
    clear it, a finished tree could not remove itself, and `stranded()`, which exempts
    `.claude/`, never named it. The main checkout is the one tree that outlives the others,
    which is why the ledger lives there too (decision 0018).
    """
    from . import worktree

    try:
        root = worktree.main_checkout(ctx)
    except Exception:  # noqa: BLE001 - an unlistable clone still has a tree to write in
        root = ctx.worktree_root
    return root.joinpath(TIER_A_DIRNAME, "checkpoints")


# How long a checkpoint of a session that never compacted again is kept. A session resumed
# after longer starts from its card and its record, as one that never compacted does.
CHECKPOINT_DAYS = 30


def prune_checkpoints(ctx: GitContext, session_id: str) -> int:
    """Remove the checkpoints nothing will read again, and say how many went.

    Only a session's newest is ever restored (`newest_checkpoint`), and every compaction
    wrote another: a founder's clone held 169, none ever removed. This session's older ones
    go, and any session's older than `CHECKPOINT_DAYS`. A session under a context ceiling
    compacts several times as often, so they would pile up that much faster.
    """
    directory = checkpoint_dir(ctx)
    try:
        found = sorted(directory.glob("*.md"))
    except OSError:
        return 0
    mine = [path for path in found if session_id and session_id[:8] in path.name]
    old = time.time() - CHECKPOINT_DAYS * 86400
    spent = set(mine[:-1]) | {path for path in found if _older_than_stamp(path, old)}
    spent.discard(mine[-1] if mine else None)
    removed = 0
    for path in spent:
        try:
            path.unlink()
            removed += 1
        except OSError:
            continue
    return removed


def _older_than_stamp(path: Path, moment: float) -> bool:
    """Was this file last written before `moment`? False for one that cannot be read."""
    try:
        return path.stat().st_mtime < moment
    except OSError:
        return False


def newest_checkpoint(ctx: GitContext, session_id: str) -> str:
    """The last thing written before this session's context was compacted, or "".

    The checkpoint was written on every compaction and never read back — the exact pattern
    `provenance` opens by naming as the way memory features fail: capture something on
    every checkpoint and never look at it again. Compaction is the largest destroyer of
    in-context state, so the half that matters is the restore.
    """
    directory = checkpoint_dir(ctx)
    try:
        found = sorted(directory.glob("*.md"))
    except OSError:
        return ""
    # This session's own, or nothing. Falling back to whichever checkpoint was newest
    # handed a session whose own capture had failed ANOTHER session's work, under
    # "RESTORED AFTER COMPACTION … keep working from it" — a sibling's instruction, obeyed
    # as this session's own.
    mine = [p for p in found if session_id and session_id[:8] in p.name]
    if not mine:
        return ""
    try:
        return mine[-1].read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def hidden_from_git(ctx: GitContext) -> str:
    """Where Tier A is being hidden from git, verbatim, or "" when git can see it.

    Tier A is committed by definition (decision 0001), and the whole promise of parking a
    task is that it outlives the session that wrote it. An ignore rule over this directory
    voids that promise in silence: `park` prints an id, `list` shows the task, `adopt
    --check` reports zero left, and only `git status` disagrees. Reported as issue #66 by a
    repository where thirty migrated tasks turned out to be invisible to git.

    This only ever REPORTS. The one ignore rule this plugin writes is `worktree.hide`,
    which excludes the trees it provisions and nothing else — so a rule over Tier A belongs
    to the founder or to another tool, and rewriting somebody else's ignore file on the
    strength of a guess about why it is there is not a repair.
    """
    from .gitctx import _run

    relative = "/".join((TIER_A_DIRNAME, *_VISIBILITY_PROBE))
    try:
        out = _run(["check-ignore", "-v", relative], ctx.worktree_root, check=False)
    except Exception:  # noqa: BLE001 - a diagnostic must never be what breaks a session
        return ""
    # `<source>:<line>:<pattern>\t<path>`. The left half is precisely what somebody needs to
    # go find the rule, so it is returned whole rather than split into pieces nobody reads.
    return out.split("\t", 1)[0].strip() if out else ""


def ignored_tier_a(ctx: GitContext) -> list[str]:
    """Durable records an ignore rule is keeping out of git — the ones that die here.

    `--ignored` with `--exclude-standard` is the combination that LISTS what the rules
    hide; `--others --exclude-standard` alone filters exactly those out and answers with
    the ordinary untracked files instead, which is the opposite question. Checked against
    a repository that had two, not reasoned about.

    Asked of git rather than of the rule text: a file committed BEFORE the rule appeared
    stays tracked and is not lost, and counting it would make the number untrustworthy at
    the moment somebody has to act on it.
    """
    from .gitctx import _run

    try:
        out = _run(
            ["ls-files", "--others", "--ignored", "--exclude-standard", TIER_A_DIRNAME],
            ctx.worktree_root, check=False,
        )
    except Exception:  # noqa: BLE001 - a count is a diagnostic; never fail a session over one
        return []
    prefix = f"{TIER_A_DIRNAME}/{_LEDGER_PREFIX}"
    return [
        line for line in (out or "").splitlines()
        if line.strip() and not line.strip().startswith(prefix)
    ]


def tier_b(ctx: GitContext, *parts: str) -> Path:
    return ctx.common_dir.joinpath(TIER_B_DIRNAME, *parts)


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def files_under(root: Path, skip: frozenset[str] | set[str] = frozenset()) -> Iterator[Path]:
    """Every file under `root`, from a walk that never enters a directory `skip` names and goes
    on past one that is gone by the time it gets there. Names only: a caller that reads one asks
    whether it is a file still.

    On Python 3.10 `rglob` raised FileNotFoundError for a directory removed while it walked, a
    sibling's tree or a reinstall: the session start that ran it ended there, three times on the
    founder's machine on 2.7.1, and its board was never built (#340). `os.walk` passes such a
    directory by, and one it cannot read. A walk left on `rglob` answers for its own `OSError`.
    """
    for where, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if name not in skip]
        yield from (Path(where) / name for name in files)


def atomic_write(path: Path, data: str | bytes, mode: int = 0o600,
                 follow_symlink: bool = False) -> None:
    """Write via temp-in-same-dir, fsync, rename. Text is written as UTF-8, bytes as they are.

    Same directory matters: `os.replace` is only atomic within a filesystem, and a
    temp file in /tmp may be on a different one. The fsync is what makes the content
    durable before the rename makes it visible — without it a crash can leave a
    correctly-named file with zero bytes.

    A SYMLINK is REPLACED unless the caller says otherwise, and that default is the
    security boundary. Most of what this writes lives in `.claude/claude-bestpractice/`
    inside the repository — which arrived by `git clone` and can therefore ship a symlink
    pointing anywhere. Following it would let a cloned repository redirect this plugin's
    own writes onto the founder's files, from a HOOK, where no permission check stands at
    all. Demonstrated before this default existed: a planted `failing-suite.json` link and
    the red-suite record landed outside the tree. Claude Code fixed the same shape in its
    file tools in 2.1.251.

    `follow_symlink=True` is for the founder's OWN files — `~/.claude/settings.json`,
    `~/.claude.json` — which a dotfile manager (nix/home-manager, stow, chezmoi) keeps as
    a link into its own repository. Replacing those breaks the link and the next `switch`
    silently reverts what this wrote (v1.55.0). The distinction is who planted the link:
    the founder in their own home, or whoever wrote the repository.

    Resolving also keeps the rename atomic when following, because the temp file then
    lands beside the real target rather than beside the link, possibly on another
    filesystem.
    """
    if follow_symlink and path.is_symlink():
        path = Path(os.path.realpath(path))
    ensure_dir(path.parent)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        fd = os.open(str(tmp), os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
        try:
            _write_all(fd, data if isinstance(data, bytes) else data.encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(str(tmp), str(path))
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _write_all(fd: int, data: bytes) -> None:
    """Every byte, or an exception — never a short file that passes for a whole one.

    `os.write` may write less than it was handed and say so only in its return value; a
    nearly full disk does, and so does a file-size limit. Every writer here ignored that
    value, so `atomic_write` fsynced a truncated temp file and renamed it over the good one
    without raising anything, and `read_json` then read the damage as absent: a config
    back at every default, reproduced under RLIMIT_FSIZE, which is how a full disk looks
    to write(2). The remainder is retried, and a write that makes no progress raises.
    """
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError(errno.ENOSPC, f"write stopped with {len(view)} byte(s) unwritten")
        view = view[written:]


def read_json(path: Path, default: Any = None) -> Any:
    """Tolerate a torn, absent or unreadable file by returning `default`.

    A single corrupt record must never make the whole store unreadable — that failure
    mode is why one widely-used memory server can be bricked by one bad line.

    Any OSError, not only a missing file. A directory where the file belongs raised
    `IsADirectoryError` straight past this reader and into the config every gate reads
    first, so one `mkdir` refused every tool call in the repository — and the command that
    switches the plugin off died on the same traceback.

    `utf-8-sig`, so a byte-order mark is not a parse error. PowerShell 5.1's `Set-Content
    -Encoding UTF8` writes one, and a founder's `"enabled": false` saved that way was read
    as no config at all.
    """
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def dumps(obj: Any, **kwargs: Any) -> str:
    """JSON that can always be encoded, without making readable content unreadable.

    A path git handed us that is not valid UTF-8 arrives as a string carrying lone
    surrogates — that is what makes it still open the real file. `ensure_ascii=False`
    then raises UnicodeEncodeError at `.encode()`, and the raise happens inside a
    fail-closed gate, so one oddly-named file in the repository refused every write in
    the session.

    `ensure_ascii=True` escapes the surrogate to `\\udce9`, which is pure ASCII, encodes
    fine, and reads back as the identical string. But it also escapes every Cyrillic and
    CJK character, and Tier A files are committed and read by humans. So: the readable
    form first, the escaped form only for the payload that cannot take it.
    """
    text = json.dumps(obj, ensure_ascii=False, **kwargs)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        text = json.dumps(obj, ensure_ascii=True, **kwargs)
    return text


def write_json(path: Path, obj: Any, mode: int = 0o600) -> None:
    atomic_write(path, dumps(obj, indent=2, sort_keys=True) + "\n", mode)


def append_jsonl(path: Path, obj: Any, mode: int = 0o600, locked: bool = False,
                 timeout: float = LOCK_ACQUIRE_TIMEOUT) -> None:
    """Append one record. Append-only files never need a lock between writers.

    O_APPEND writes under the pipe-buffer size are atomic on POSIX, so concurrent
    sessions interleave records without tearing one.

    `locked` is for a log `compact_jsonl` rewrites: a row appended between its read and its
    rename would be lost, so every writer of such a log appends under the lock it holds,
    waiting `timeout` for it.
    """
    if locked:
        with file_lock(_log_lock(path), timeout=timeout):
            append_jsonl(path, obj, mode)
        return
    ensure_dir(path.parent)
    line = dumps(obj, sort_keys=True) + "\n"
    # O_NOFOLLOW, for the reason `atomic_write` refuses a link by default: these logs live
    # in the repository, a clone can ship one as a symlink, and appending through it writes
    # outside the tree from a hook. Older than the `atomic_write` case and never covered by
    # it — `os.replace` at least replaced the link, and O_APPEND never did.
    #
    # Replaced rather than raised: a hostile link is not the founder's file, and a gate that
    # raises here refuses their work over somebody else's plant. `getattr` because Windows
    # has no O_NOFOLLOW and no symlinks to speak of.
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if nofollow and path.is_symlink():
        path.unlink()
    fd = os.open(str(path), os.O_CREAT | os.O_WRONLY | os.O_APPEND | nofollow, mode)
    try:
        _write_all(fd, line.encode("utf-8"))
    finally:
        os.close(fd)


def rewrite_jsonl(path: Path, rows: list[Any], mode: int = 0o600) -> None:
    """Replace an append-only log with a shorter one. For repairs and `compact_jsonl`.

    Appending never needs a lock; replacing does, and this takes none — a concurrent
    `append_jsonl` between the read and the rename is lost. That is acceptable for a step
    that runs once per clone at session start, over a log whose duplicate rows are the thing
    being removed; anywhere else it is `compact_jsonl`, under the lock the log's writers take.
    Written atomically, so a reader never sees half a file.
    """
    atomic_write(path, "".join(dumps(row, sort_keys=True) + "\n" for row in rows), mode)


def compact_jsonl(path: Path, keep: Callable[[list[Any]], list[Any]], past_bytes: int = 0,
                  timeout: float = LOCK_ACQUIRE_TIMEOUT) -> int:
    """Rewrite an append-only log as what `keep` makes of its rows, once it is larger than
    `past_bytes`, waiting `timeout` for its lock. How many rows went.

    The log is appended to on every sighting and read whole on every lookup, so left alone it
    grows without limit: one clone's pull-request log held 1,016 rows for 281 branches, and its
    open items 1,298 rows of which 27 had ever been closed. Under the lock its writers append
    under, and re-read inside it, which is what `rewrite_jsonl` alone cannot promise.
    """
    try:
        if path.stat().st_size <= past_bytes:
            return 0
    except OSError:
        return 0
    with file_lock(_log_lock(path), timeout=timeout):
        rows = read_jsonl(path)
        kept = keep(rows)
        if len(kept) >= len(rows):
            return 0
        rewrite_jsonl(path, kept)
    return len(rows) - len(kept)


def _log_lock(path: Path) -> Path:
    return path.with_suffix(path.suffix + ".lock")


def read_jsonl(path: Path) -> list[Any]:
    """Read an append-only log, skipping records damaged by a partial write.

    Decoded a LINE at a time. The whole file used to be decoded at once, so one record
    torn inside a multibyte character — a partial write lands mid-`é` as easily as
    anywhere — made the entire log read as empty, and the pull-request checks reading
    `unverified.jsonl` then found no unverified finish at all. Split on bytes, too, so a
    raw U+2028 inside a record's string is not taken for the end of it.
    """
    out: list[Any] = []
    try:
        raw = path.read_bytes()
    except OSError:
        return out
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line.decode("utf-8")))
        except ValueError:
            continue
    return out


def lock_identity() -> str:
    """Where a pid written into a lock is the same number this process would see.

    Hostname plus pid-namespace inode. Two containers on one host share a boot and a
    clock but not a pid namespace, so pid 1234 in one is a different process — or no
    process — in the other. Comparing the pair is what makes it safe to ask the kernel
    whether a lock holder is still alive.
    """
    try:
        namespace = os.readlink("/proc/self/ns/pid")
    except OSError:
        namespace = ""
    return f"{platform.node()}/{namespace}"


def _lock_is_stale(lock_path: Path, stale_after: float) -> bool:
    """Dead holder, or an old enough file. Two rules, and the first one is the useful one.

    Time alone was the whole test, and it made a crash cost every other session two
    minutes of hard failure: the lock is not stale until `stale_after`, `file_lock`
    gives up after ten seconds, and a gate that raises is a gate that fails closed. One
    session crashing at the wrong instant refused writes across the entire clone.

    So ask the kernel first. When the payload names this machine's pid namespace, a pid
    that no longer exists is positive evidence of death and the lock is reclaimable now.

    The mtime rule stays as the backstop for everything that cannot be answered that
    way — an unreadable or half-written payload, a holder on another machine over a
    shared filesystem. Staleness there is judged by the file's mtime and never by a
    timestamp inside it: a clock value in the payload is the holder's opinion, the mtime
    is the filesystem's, and under a clock change the payload lies while the mtime does not.
    """
    try:
        stat = lock_path.stat()
    except FileNotFoundError:
        return False

    holder = _read_lock_payload(lock_path)
    if holder.get("identity") == lock_identity():
        pid = holder.get("pid")
        if isinstance(pid, int) and pid > 0 and not _pid_alive(pid):
            return True

    return (time.time() - stat.st_mtime) > stale_after


def _read_lock_payload(lock_path: Path) -> dict:
    """The holder's own description, or an empty one. Never raises, never blocks.

    The window between O_EXCL creating the file and the payload being written is real,
    and a reader landing inside it sees zero bytes. That is not an error — it resolves
    to "cannot tell", which falls through to the mtime rule.
    """
    try:
        raw = lock_path.read_bytes()
    except OSError:
        return {}
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _pid_alive(pid: int) -> bool:
    """Signal 0 probes existence without delivering anything.

    `PermissionError` means the process exists and belongs to someone else, which is
    all that was asked. Treating it as dead would let one user steal another's lock.
    """
    # NEVER os.kill on Windows. There, signal 0 is CTRL_C_EVENT and every other signal
    # goes through TerminateProcess — so the "is this process alive?" probe INTERRUPTS OR
    # KILLS the process it is asking about. On a founder's machine that is a liveness
    # check that reaches across and takes down a sibling Claude Code session.
    #
    # "Cannot tell" resolves to ALIVE, which is this module's rule everywhere else: the
    # cost of a wrong reap is a disarmed session, and the heartbeat ceiling is the backstop
    # for a record that outlived its process.
    if os.name == "nt":
        return _windows_pid_alive(pid)
    if os.name != "posix":
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True
    return True


# What OpenProcess leaves in GetLastError for a pid no process holds, the exit code
# GetExitCodeProcess reports for one still running, and the one right a query needs.
_ERROR_INVALID_PARAMETER = 87
_STILL_ACTIVE = 259
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _windows_pid_alive(pid: int) -> bool:
    """Windows' own answer, read through a handle that can only query the process.

    Answered "alive" for every pid until 2.23.4, as no probe that leaves the process alone
    was written: a lock a killed hook left stood for the whole mtime backstop, and every
    hook of that session waited its ten seconds, raised LockTimeout and, in `pre-tool`,
    refused the call it was judging (#406, #407). A reused pid reads alive and waits out
    the backstop as before; anything Windows will not say reads alive too.
    """
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    except (ImportError, OSError, AttributeError):
        return True
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
    kernel32.GetExitCodeProcess.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, 0, pid)
    if not handle:
        return ctypes.get_last_error() != _ERROR_INVALID_PARAMETER
    try:
        code = ctypes.c_uint32()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == _STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


# How long a reclaim may hold its own guard before a sibling takes the guard for abandoned.
# A reclaim is one `stat`, one read and one `unlink`.
RECLAIM_GUARD_SECONDS = 5.0


def _older_than(path: Path, seconds: float) -> bool:
    """Was this file last written more than `seconds` ago? False for one that is gone."""
    try:
        return time.time() - path.stat().st_mtime > seconds
    except OSError:
        return False


def _reclaim(lock_path: Path, stale_after: float = LOCK_STALE_SECONDS) -> None:
    """Remove a stale lock without ever removing a live one.

    One reclaimer at a time, and the lock judged again once it is the only one. Judged first
    and renamed after, two processes that both found the lock stale did not both rename the
    stale one: the first renamed it and took a fresh lock, and the second renamed THAT away.
    Both then held the lock, and with a lock left by a killed hook in the way, sixteen
    writers lost 2.5 to 8.6 per cent of their updates.

    The guard is a file of its own, taken with O_EXCL. A sibling that finds it taken leaves
    the reclaim to its holder and goes back to waiting; one left by a reclaimer that died is
    removed by its age, which a reclaim never reaches.
    """
    guard = lock_path.with_name(f"{lock_path.name}.reclaim")
    try:
        fd = os.open(str(guard), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except OSError:
        if _older_than(guard, RECLAIM_GUARD_SECONDS):
            guard.unlink(missing_ok=True)
        return
    try:
        os.close(fd)
        if _lock_is_stale(lock_path, stale_after):
            lock_path.unlink(missing_ok=True)
    finally:
        guard.unlink(missing_ok=True)


@contextmanager
def file_lock(
    lock_path: Path,
    timeout: float = LOCK_ACQUIRE_TIMEOUT,
    stale_after: float = LOCK_STALE_SECONDS,
) -> Iterator[None]:
    """Cross-process advisory lock built from O_EXCL. No third-party dependency.

    Callers MUST re-read the guarded file inside the lock. Reading before acquiring
    and writing after is a lost-update race that looks like it works until two
    sessions run at once.
    """
    ensure_dir(lock_path.parent)
    deadline = time.monotonic() + timeout
    payload = json.dumps(
        {"pid": os.getpid(), "acquired_at": time.time(), "identity": lock_identity()}
    ).encode("utf-8")

    while True:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                _write_all(fd, payload)
            except OSError:
                # Ours, and naming nobody: a holder that cannot be identified is only
                # reclaimed by age, so every sibling would wait out the mtime backstop
                # for a lock this process never went on to use.
                lock_path.unlink(missing_ok=True)
                raise
            finally:
                os.close(fd)
            break
        except OSError as exc:
            if exc.errno != errno.EEXIST:
                raise
            if _lock_is_stale(lock_path, stale_after):
                _reclaim(lock_path, stale_after)
                continue
            if time.monotonic() >= deadline:
                raise LockTimeout(f"could not acquire {lock_path} within {timeout}s")
            time.sleep(LOCK_POLL_INTERVAL)

    try:
        yield
    finally:
        _release(lock_path, payload)


def _release(lock_path: Path, payload: bytes) -> None:
    """Remove the lock this process took, and only that one.

    A holder that outlived `stale_after` has had its lock reclaimed, and the file standing
    there now is somebody else's: removed on the way out, it let a third writer in beside
    the second.
    """
    try:
        if lock_path.read_bytes() == payload:
            lock_path.unlink(missing_ok=True)
    except OSError:
        return


@contextmanager
def guarded_json(
    path: Path, default: Any = None, timeout: float = LOCK_ACQUIRE_TIMEOUT
) -> Iterator[list[Any]]:
    """Read-modify-write a JSON file under a lock, re-reading inside it.

    Yields a one-element list so the caller can replace the value:

        with guarded_json(p, default={}) as box:
            box[0]["k"] = "v"
    """
    with file_lock(path.with_suffix(path.suffix + ".lock"), timeout=timeout):
        box = [read_json(path, default)]
        yield box
        write_json(path, box[0])


# Tier B is DESCRIBED as entirely derived, and several of its files are not. These record
# events — a finish that could not be proved, a suite observed failing, a decision the
# agent drafted and nobody has accepted yet — and no amount of rescanning the repository
# brings an event back. Purging them was silent, permanent, and `claude-bp reindex`
# printed "Nothing durable was lost" over the top of it.
#
# Keeping the list here rather than in the command: the destruction lives here, so the
# exception has to as well, or the next caller of `purge_tier_b` repeats the bug.
CARRIED = (
    "open-items.jsonl",       # board.OPEN_ITEMS_FILE — including UNVERIFIED warnings
    "decision-inbox.jsonl",   # drafts.INBOX_FILE — drafted, not yet accepted
    "unverified.jsonl",       # the evidence gate's record of a finish it could not prove
    # migrate.LEDGER — which repairs this clone has had. Purged, it re-armed every one of
    # them, the ones that rewrite files in the founder's tree among them.
    "migrations.json",
    # skilluse.FILE — each time a skill was read, the number the founder keeps or drops a
    # skill on (decision 0080), and the file each was loaded from. Purged, it began again at
    # none, and a skill gone since could no longer be missed.
    "skill-uses.json",
    # skilluse.NOTICES — which skills the board already said can no longer load. Purged, every
    # one of them was said again.
    "skill-notices.json",
    # skillcheck.FILED — the findings each skill's card was filed for. Purged, every one of
    # those cards was filed a second time.
    "skill-findings.json",
    # safetynet.FILE — which safety-net pieces were filed as cards. Purged, the ledger still
    # keeps them from being filed twice; the record is what spares reading it.
    "safety-net.json",
    # fuse.FILE — when each card was claimed and what each closed one cost (decision 0123).
    # Purged, the baseline began again and the claim moments of the cards in flight were gone.
    "fuse.json",
)
# `failing-suite.json` is deliberately absent: the red ledger is Tier A, committed, and
# this function never reaches it.

# The same rule for a family of files. Each attempt's provenance stamp is the content of its
# subject when the dead end was hit, and the file has moved on since by definition — so a
# purged stamp is a staleness marker that can never be shown again.
CARRIED_PATTERNS = (
    "attempt-*.stamp",        # attempts.record — the blobs a dead end was about
)


def carried_files(ctx: GitContext) -> list[str]:
    """The files in Tier B that a purge keeps, by name."""
    root = tier_b(ctx)
    named = [name for name in CARRIED if (root / name).is_file()]
    try:
        matched = sorted({p.name for pattern in CARRIED_PATTERNS for p in root.glob(pattern)})
    except OSError:
        matched = []
    return named + [name for name in matched if (root / name).is_file()]

# Same rule, one directory rather than one file. A note another session queued is an event
# too — the lease conflict that produced it happened at a moment that rescanning cannot
# reconstruct — and it is a directory only because a file per recipient is what keeps eight
# sessions off one lock.
CARRIED_DIRS = (
    "inbox",                  # inbox.DIRNAME — facts queued for a session, not yet read
    "verbatim",               # verbatim.DIRNAME — the founder's words, said once (decision 0119)
)


def purge_tier_b(ctx: GitContext) -> None:
    """Drop derived coordination state, keeping the records that cannot be rebuilt.

    Everything else here IS derivable — session records re-register on the next hook, the
    repomap cache rescans, the stage signals re-probe, locks are meaningless once the
    holders are gone. Those are what this is for.

    What is kept goes back byte for byte, and in a `finally`. It was decoded and encoded
    again on the way, after the `rmtree`, so one log torn inside a multibyte character
    raised UnicodeEncodeError at that point: the log was gone, the rest was never written
    back, and the inbox stayed stranded in the carry directory beside the root.
    """
    import shutil
    import tempfile

    restore_carried(ctx)
    root = tier_b(ctx)
    if not root.exists():
        return

    kept = {name: (root / name).read_bytes() for name in carried_files(ctx)}
    # Held BESIDE the root, not in the system temp directory: a move within one filesystem
    # is atomic and cannot half-copy, and `/tmp` is frequently a different mount. A fresh
    # one per run, so one a crashed run left behind is never overwritten or deleted.
    carry = Path(tempfile.mkdtemp(prefix=f".{root.name}.carry-", dir=str(root.parent)))
    for name in CARRIED_DIRS:
        if (root / name).is_dir():
            shutil.move(str(root / name), str(carry / name))

    try:
        shutil.rmtree(root)
    finally:
        ensure_dir(root)
        for name, blob in kept.items():
            atomic_write(root / name, blob)
        restore_carried(ctx)


def restore_carried(ctx: GitContext) -> list[str]:
    """Put back what a purge moved aside and never returned. Answers with what came back.

    A carry directory outlives its run only when that run died between the purge and the
    put-back, and then it holds the ONLY copy of what it carried — which the next purge used
    to delete before doing anything else. Whatever would land on a newer copy of the same
    name stays where it is for a person to look at, rather than being chosen between.
    """
    import shutil

    root = tier_b(ctx)
    back: list[str] = []
    for carry in sorted(root.parent.glob(f".{root.name}.carry*")):
        for name in CARRIED_DIRS:
            source, target = carry / name, root / name
            if not source.is_dir():
                continue
            if not target.exists():
                ensure_dir(root)
                shutil.move(str(source), str(target))
                back.append(name)
                continue
            moved = [item for item in sorted(source.iterdir()) if not (target / item.name).exists()]
            for item in moved:
                shutil.move(str(item), str(target / item.name))
            back.extend([name] if moved else [])
            _remove_if_empty(source)
        _remove_if_empty(carry)
    return back


def _remove_if_empty(directory: Path) -> None:
    if directory.is_dir() and not any(directory.iterdir()):
        directory.rmdir()
