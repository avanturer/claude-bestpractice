"""Session registry and file leases — the cross-session visibility nobody ships.

One file per session, never a shared mutable index. That is the whole concurrency
story: N sessions produce N distinct writes and never contend. The only shared
mutable structure is the lease table, and it is guarded.

Liveness needs POSITIVE evidence of death, never mere silence. An earlier version
declared a session dead once its heartbeat went quiet for fifteen minutes, and that
was the single worst defect this plugin has had: a founder who thinks for a quarter of
an hour comes back to a session whose record a sibling has deleted, after which every
gate takes the missing-record branch and enforces nothing for the rest of its life.
Secrets written, untested work accepted, and no signal anywhere. Silence is what a
working session looks like while a human reads.

So death is: the process is gone, or the pid was recycled by a different process, or
the worktree is no longer registered with git. A quiet heartbeat is grounds for death
only past a ceiling far longer than any think, and only as a backstop against records
that outlived a reboot — never over a pid that still proves the session is running.

The second worst defect was the mirror of the first, and it hid behind a green suite for
five releases: the pid being watched was the wrong process. Claude Code runs hooks
through a shell that exits with them, so "the process is gone" was true of every session
the instant it registered, and every session read every other as dead. Under test the
hook's parent is the test runner, which stays alive for the assertion — so the rule and
its proof disagreed only in the environment that ships. A pid is now recorded with how
it was obtained, and one that was never resolved to the CLI is not evidence of anything.
"""

from __future__ import annotations

import contextlib
import glob
import json
import os
import platform
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, asdict, field, replace
from pathlib import Path
from typing import Any

from . import claude_process, hookio, hostos, store
from .claude_process import start_time as pid_fingerprint
# The one probe (`hostos.pid_alive`), by the name this module's callers and tests know it.
from .hostos import pid_alive  # noqa: F401
from .gitctx import GitContext, GitError, worktree_paths

# Older than this and the board stops calling the session active. It is a DISPLAY
# threshold: a quiet session is still enforcing, and reaping on it is what broke the
# gates. Death is decided by the process, not by the clock.
HEARTBEAT_STALE_SECONDS = 900.0

# The backstop for a record that outlived the process it describes — a hard reboot
# reuses pids from 1 and can hand a stale record a live, unrelated pid. Long enough
# that no amount of thinking, lunch, or an overnight pause reaches it. A weekend does,
# which is why it only decides where the pid cannot: see `_pid_proves_life`.
HEARTBEAT_DEAD_SECONDS = 36 * 3600.0

# Where a boot names itself, on Linux. Elsewhere there is no fingerprint either, and the
# ceiling decides exactly as it always did.
BOOT_ID = hostos.proc("sys", "kernel", "random", "boot_id")

SESSIONS_DIR = "sessions"

# What `prompt-capture` puts after a task statement it cut, and what repairs read back.
TRUNCATED = " […truncated; this is not the whole instruction]"

# How the recorded pid was arrived at, and therefore how much it is worth as evidence.
# OWNER: the CLI process itself, as Claude Code named it to the hook — its death is the
# session's death. PARENT: no CLI was named and the hook's immediate parent was recorded
# instead, which under Claude Code is a shell that exits with the hook, so its death
# means nothing at all. Empty: written before this field existed; see `_pid_says_dead`.
PID_TRUST_OWNER = "owner"
PID_TRUST_PARENT = "parent"

LEASES_FILE = "leases.json"
REAPED_LOG = "reaped.jsonl"

# Set to anything, and `running` asks Claude Code nothing: the sessions read as unnamed, as
# they did before names were read at all. It can only take an answer away, so a session that
# set it would gain nothing; the suite sets it, because a real `claude` on the machine
# running it would otherwise answer about that machine's sessions on every session start.
NO_AGENTS_ENV = "CLAUDE_BESTPRACTICE_NO_AGENTS"

# What `claude agents --json` is given to answer: about a third of a second measured, and a
# sixth of the 30 seconds the session start has in all. Past this it goes on without names
# rather than spend the board on them.
AGENTS_TIMEOUT_SECONDS = 5.0

# The reap log is the only append-only structure in Tier B. Bounded so a repository
# worked for a year does not carry a megabyte of dead sessions that `reaped_memory`
# scans on every resume.
REAPED_LOG_MAX = 500


@dataclass
class SessionRecord:
    session_id: str
    pid: int
    worktree: str
    branch: str
    baseline_commit: str
    started_at: float
    heartbeat_at: float
    pid_fingerprint: str = ""
    pid_trust: str = ""
    # Where the pid means what it says. A pid is a number in ONE pid namespace of ONE boot:
    # read from a container sharing the checkout, pid 2 was the host's `kthreadd`, so its
    # start time "mismatched" and a running session was reaped with its tree. Empty in a
    # record written before these existed, which reads as it always did.
    pid_identity: str = ""
    boot_id: str = ""
    # The `CLAUDE_CONFIG_DIR` the hook that stamped the pid ran with: the registry that CLI is
    # listed in (card 0050). Empty in a record written before 2.29.5, read against the reading
    # hook's own, as it always was.
    config_dir: str = ""
    task_statement: str = ""
    task_paths: list[str] = field(default_factory=list)
    model: str = ""
    effort: str = ""
    last_touched: list[str] = field(default_factory=list)
    tool_calls: int = 0
    tool_signatures: dict[str, int] = field(default_factory=dict)
    # The last thing a gate here refused, and whether it is the session's to resolve.
    # Written by `pre-tool` as it denies, read by the Stop gate, cleared the moment it
    # is raised: a turn that ends on a block nobody acted on is a turn that handed the
    # founder a question about this plugin instead of doing the work.
    refusal: dict[str, Any] = field(default_factory=dict)
    # The first lines of its last few refusals, newest last, for the defect report to choose
    # the one it is about from (`defects.refusal_meant`).
    refusals: list[str] = field(default_factory=list)
    # The name Claude Code gives this session, which `SendMessage` takes as its address —
    # `fuddy-8b`, where everything here said `80672d34` and the only way to tell which chat
    # to write to was reading `~/.claude/sessions/` by hand (#253). As `running` last
    # reported it; empty until it has.
    name: str = ""
    # When this chat resumed in the process this record names, from a SessionStart that said
    # `resume`. A record of the chat's that another process wrote before then is its past
    # (`_resumed_past`), however alive that process still is.
    resumed_at: float = 0.0
    # Whether `baseline_commit` is a snapshot of the tree as the session found it
    # (`gitctx.stash_baseline`): set by session-start and `adopt`. A record without it, one a
    # version before 2.29.7 adopted with a bare commit, read every file the tree held as the
    # session's, and is re-adopted once by `own_record` (card 0135).
    snapshot: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SessionRecord":
        known = {f: raw.get(f) for f in cls.__dataclass_fields__ if f in raw}
        known.setdefault("session_id", raw.get("session_id", "unknown"))
        return cls(**{k: v for k, v in known.items() if v is not None})


def _sessions_dir(ctx: GitContext) -> Path:
    return store.ensure_dir(store.tier_b(ctx, SESSIONS_DIR))


def safe_id(session_id: str) -> str:
    """A session id reduced to something that can be a filename and stay one."""
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in session_id)[:120]


def _record_path(ctx: GitContext, session_id: str) -> Path:
    return _sessions_dir(ctx) / f"{safe_id(session_id)}.json"


def current_boot() -> str:
    """This boot's own id, or "" where the kernel does not expose one.

    What tells a record that outlived a reboot from one that did not. A start-time
    fingerprint is boot-relative, so across a reboot it can match a stranger by chance —
    which is exactly the case the heartbeat ceiling was kept for.
    """
    try:
        return BOOT_ID.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def resolve_owner() -> tuple[int, str]:
    """The process whose death ends this session, and how sure we are that it is.

    Claude Code spawns a hook through an intermediate shell, so `os.getppid()` is a
    `/bin/bash -c …` wrapper that exits with the hook itself. Recording it marked every
    session dead milliseconds after it registered — measured on a repository with three
    active chats, the board read "OTHER LIVE SESSIONS: none", `reaped.jsonl` held 122
    entries for 3 real sessions, and a file lease was released as soon as it was taken.

    So the CLI is the one Claude Code names to the hook (`claude_process.cli_of_this_process`),
    never one found by its name: that took a wrapper started as `exec -a claude` for the CLI,
    and passed over a CLI started by its real path for the next `claude` above it — for a
    `claude -p` a chat ran, the chat (card 0046). Where none is named — anywhere without
    `/proc`, macOS included, or a Claude Code that names none — the parent is returned with
    PARENT trust, and the caller must then not treat its death as evidence of anything.
    """
    cli = claude_process.cli_of_this_process()
    return (cli, PID_TRUST_OWNER) if cli else (os.getppid(), PID_TRUST_PARENT)


def _pid_says_dead(rec: SessionRecord) -> bool:
    """Positive evidence that the process behind this record is gone.

    Only a POSITIVE mismatch kills. Both fingerprints empty means we cannot tell, and
    "cannot tell" must resolve to live, because the cost of a wrong reap is a disarmed
    session.

    What the pid is worth depends on what it points at. An OWNER pid is the CLI, so its
    death is the session's death and decides immediately. A PARENT pid is the hook's
    shell wrapper, which is *supposed* to be gone — it proves nothing, and the heartbeat
    ceiling is the only backstop left. A record with no trust field at all was written
    before the walk existed, so its pid is a wrapper that the old code was reading as
    death on every pass; it decides only once the record has also fallen silent, which
    retires the corpses that bug left behind without touching a session still working.

    A pid read in another pid namespace proves nothing either way: the same number here is
    a different process, or none. That is "cannot tell", and cannot tell is live.

    Unless the record is from an earlier boot of this machine (`_from_an_earlier_boot`):
    then no process it could name exists, whatever the namespace says.
    """
    if _from_an_earlier_boot(rec):
        return True
    if rec.pid_identity and rec.pid_identity != store.lock_identity():
        return False
    gone = not pid_alive(rec.pid)
    if not gone:
        current = pid_fingerprint(rec.pid)
        gone = bool(rec.pid_fingerprint and current and current != rec.pid_fingerprint)
    if not gone or rec.pid_trust == PID_TRUST_PARENT:
        return False
    if rec.pid_trust == PID_TRUST_OWNER:
        return True
    return (time.time() - rec.heartbeat_at) > HEARTBEAT_STALE_SECONDS


def _from_an_earlier_boot(rec: SessionRecord) -> bool:
    """Was this record stamped on this machine, on a boot that has ended?

    A reboot ends every process, so such a record's session is gone, and it is the one
    death a pid cannot report: WSL gives each start of its machine a new pid namespace, so
    every record from before a restart read as "another namespace, cannot tell", and stood
    live for the 36 hours of the ceiling. A founder's chat resumed after a WSL restart found
    its own card, claimed in another tree, held by that record, and its own trees another
    session's (recorded under 2.12.0, three times).

    The same host name and another boot id. A record from another host, or with no boot on
    it, is as undecided as before.
    """
    here = current_boot()
    if not (rec.boot_id and here) or rec.boot_id == here:
        return False
    return bool(rec.pid_identity) and rec.pid_identity.split("/", 1)[0] == platform.node()


def _pid_proves_life(rec: SessionRecord) -> bool:
    """Is the pid, beyond doubt, still the CLI that registered this record?

    The CLI itself, read in this pid namespace, on this boot, with the start time it had
    then. Every one of those is required, because each is a way for a live pid to be a
    stranger — and where all of them hold, silence is a founder away for the weekend. The
    ceiling overrode exactly that: a session idle for 63 hours, its CLI still running, was
    reaped by the next sibling to start, and its tree — `.env`, build output and all — was
    deleted with the CLI still standing in it.
    """
    return (
        rec.pid_trust == PID_TRUST_OWNER
        and bool(rec.pid_fingerprint and rec.boot_id)
        and rec.boot_id == current_boot()
        and rec.pid_identity == store.lock_identity()
        and pid_fingerprint(rec.pid) == rec.pid_fingerprint
    )


def is_live(ctx: GitContext, rec: SessionRecord, known_worktrees: set[str] | None = None,
            records: list[SessionRecord] | None = None) -> bool:
    """Is this record's session running? `records`, every record as the caller read them,
    spares a caller that asks of each of them a second reading for `_resumed_past`."""
    if _pid_says_dead(rec) or superseded(rec):
        return False
    # The ceiling is the backstop for a pid that cannot speak for itself — one resolved
    # to a wrapper, one with no fingerprint, one from before a reboot or from another pid
    # namespace. Over a pid that can, it was overruling the evidence it exists to back up.
    if (time.time() - rec.heartbeat_at) > HEARTBEAT_DEAD_SECONDS and not _pid_proves_life(rec):
        return False
    if known_worktrees is None:
        known_worktrees = _registered(ctx)
    # An empty set means `git worktree list` failed; do not reap on a failed probe.
    if known_worktrees and rec.worktree not in known_worktrees:
        return False
    if _resumed_past(rec, load_all(ctx) if records is None else records):
        return False
    return not _gone_elsewhere(rec, known_worktrees)


def _gone_elsewhere(rec: SessionRecord, trees: set[str]) -> bool:
    """Do Claude Code's own records say `rec`'s chat works outside this clone (`trees`) now?

    A chat of one repository that ran commands with its shell in another was registered there,
    and its live CLI kept that record live: fuddy's merge of #1364 told a claude-bestpractice
    chat its baseline was behind (07.12, card 0231). Out only on a positive word, all three:
    its project (`_project`) is in none of `trees`; the newest line of its transcript that is its
    own act in a repository (a tool call, placed by what it touches, or a prompt:
    `hookio._act_place`) was written after the record and is outside them; no agent of it Claude
    Code has not marked finished has its shell in them.
    Where the records say nothing (no harness id, no transcript, no such line, git listing no
    trees), the chat is judged as before. No timeout: the records decide (decision 0199).
    """
    harness = hookio.harness_of(rec.session_id, rec.worktree)
    if not trees or not harness:
        return False
    roots = [Path(tree) for tree in trees]
    if _project(rec, harness, roots):
        return False
    projects = (_config_dir(rec) or claude_process.config_dir()) / "projects"
    place, at = _newest_line(projects, harness)
    if not place or at <= rec.heartbeat_at or _inside(place, roots):
        return False
    return not _an_agent_runs(projects, harness, roots)


def _inside(place: str, roots: list[Path]) -> bool:
    """Is `place` within one of `roots` (`hostos.within`, as this system compares paths)?"""
    return bool(place) and any(hostos.within(hostos.resolve(place), root) for root in roots)


def _newest_line(projects: Path, harness: str) -> tuple[str, float]:
    """`hookio.last_place` of the chat's main transcript, the newest of the copies Claude Code
    links into each project folder the chat was in; ("", 0.0) where there is none."""
    if "/" in harness or "\\" in harness:
        return "", 0.0
    copies = [path for path in projects.glob(f"*/{glob.escape(harness)}.jsonl")
              if hostos.is_file(path)]
    return _last_place(max(copies, key=_mtime), acts=True) if copies else ("", 0.0)


def _project(rec: SessionRecord, harness: str, roots: list[Path]) -> bool:
    """Does the registry entry that speaks for this chat (`_entry_of`) name a project in `roots`?"""
    entry = _entry_of(rec, harness)
    return entry is not None and isinstance(entry.get("cwd"), str) and _inside(entry["cwd"], roots)


def _entry_of(rec: SessionRecord, harness: str) -> dict | None:
    """The registry entry of a running CLI holding the chat, else of those holding it the newest
    by `updatedAt`; None where none holds it. `rec`'s pid is read first, one file where it is
    the CLI; else the chat is found by its id, for a pid never confirmed as the CLI (no /proc on
    macOS, an unconfirmed one on Windows, decision 0192). Claude Code leaves the entry of a CLI
    that died (61 entries, 2 alive on 07.12; one chat listed in two projects), and taken as the
    chat's word, a dead entry in X kept a chat that works in Y live in X."""
    config = _config_dir(rec)
    entry = claude_process.registered(rec.pid, config)
    if entry and entry.get("sessionId") == harness:
        return entry
    held = _holding(harness, config)
    for path, entry in held:
        if path.stem.isdigit() and claude_process.registered(int(path.stem), config):
            return entry
    return max((entry for _path, entry in held), key=_updated, default=None)


def _holding(harness: str, config: Path | None) -> list[tuple[Path, dict]]:
    """Every registry entry, live or left behind, that holds the chat `harness`."""
    try:
        paths = list(claude_process.registry_dir(config).glob("*.json"))
    except OSError:
        return []
    return [(path, entry) for path, entry in ((path, store.read_json(path)) for path in paths)
            if isinstance(entry, dict) and entry.get("sessionId") == harness]


def _updated(entry: dict) -> float:
    stamp = entry.get("updatedAt")
    return float(stamp) if isinstance(stamp, (int, float)) and not isinstance(stamp, bool) else 0.0


def _an_agent_runs(projects: Path, harness: str, roots: list[Path]) -> bool:
    """Has an agent of the chat that Claude Code has not marked finished its shell in `roots`?"""
    for meta in projects.glob(f"*/{glob.escape(harness)}/subagents/agent-*.meta.json"):
        if _finished(meta):
            continue
        place, _ = _last_place(meta.with_name(meta.name[:-len(".meta.json")] + ".jsonl"))
        if _inside(place, roots):
            return True
    return False


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _finished(meta: Path) -> bool:
    """Has Claude Code marked this agent finished? An unreadable meta has not."""
    raw = store.read_json(meta)
    return isinstance(raw, dict) and raw.get("finished") is True


# One read of a transcript's end per pass: a chat has a record in each tree it touched.
_PLACES: dict[tuple[str, int, int, bool], tuple[str, float]] = {}


def _last_place(transcript: Path, acts: bool = False) -> tuple[str, float]:
    try:
        stat = transcript.stat()
    except OSError:
        return "", 0.0
    key = (str(transcript), stat.st_size, stat.st_mtime_ns, acts)
    if key not in _PLACES:
        if len(_PLACES) > 64:
            _PLACES.clear()
        _PLACES[key] = hookio.last_place(str(transcript), acts)
    return _PLACES[key]


def _registered(ctx: GitContext) -> set[str]:
    """The trees git lists for this clone, or none where it cannot list them, which `is_live`
    reads as a probe that failed: a sibling's add caught halfway kills no session's record."""
    try:
        return {p.as_posix() for p in worktree_paths(ctx)}
    except GitError:
        return set()


def _resumed_past(rec: SessionRecord, records: list[SessionRecord]) -> bool:
    """Has this record's chat resumed in another process since the record last wrote?

    A chat's CLI can outlive the window that drove it: the WSL connection dropped, VS Code
    came back, the founder resumed the chat in a new process, and the old one went on running
    with nobody in it, its records live by every test here. Its own tree was then refused to
    the chat as "another process of this chat", and removing it went through only from inside
    (#310). A `claude -p` the chat starts shares its harness id too, but it starts, never
    resumes, and it is the chat's own descendant; a process that writes again after the resume
    is not the chat's past either. Where ancestry cannot be read, nothing is anybody's past.
    """
    harness = hookio.harness_of(rec.session_id, rec.worktree)
    if not harness:
        return False
    return any(_resumed_since(rec, other, harness) and not _related(rec.pid, other.pid)
               for other in records)


def _resumed_since(rec: SessionRecord, other: SessionRecord, harness: str) -> bool:
    """Is `other` the chat of `rec`, resumed in another live process after `rec` last wrote?"""
    if other.session_id == rec.session_id or float(other.resumed_at or 0) <= rec.heartbeat_at:
        return False
    theirs = _process_of(other)
    return (hookio.harness_of(other.session_id, other.worktree) == harness
            and theirs is not None and theirs != _process_of(rec) and not _pid_says_dead(other))


def _related(one: int, other: int) -> bool:
    """Is either process the other's ancestor? True where `/proc` cannot say, which keeps two
    records of one chat apart as they always were."""
    chains = [claude_process.ancestors(one), claude_process.ancestors(other)]
    if any(chain is None for chain in chains):
        return True
    return one in chains[1] or other in chains[0]


def running() -> dict[str, dict]:
    """The sessions Claude Code says are live on this machine, by session id. {} when it
    cannot say.

    `claude agents --json` is the interface the harness supports for reading session state
    from outside it, and it carries the one thing no hook payload does: the name a session
    answers to. Asked at a session start and by `claude-bp status`, never on a tool call.
    """
    if os.environ.get(NO_AGENTS_ENV):
        return {}
    # The binary running this session, for a hook whose PATH has no `claude` on it. Not a
    # documented variable, so only ever the second answer, and gone it is no answer at all.
    cli = shutil.which("claude") or os.environ.get("CLAUDE_CODE_EXECPATH", "")
    if not cli:
        return {}
    try:
        proc = subprocess.run(
            [cli, "agents", "--json"], capture_output=True, stdin=subprocess.DEVNULL,
            encoding="utf-8", errors="replace", timeout=AGENTS_TIMEOUT_SECONDS,
        )
        listed = json.loads(proc.stdout) if proc.returncode == 0 else []
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    return {str(entry["sessionId"]): entry for entry in listed if isinstance(entry, dict)
            and isinstance(entry.get("sessionId"), str)} if isinstance(listed, list) else {}


def learn_names(ctx: GitContext, live: dict[str, dict]) -> None:
    """Write onto every record the name its session answers to now. A session renamed with
    `/rename` or by accepting a plan is renamed here the next time anyone asks."""
    for rec in load_all(ctx):
        name = str(live.get(hookio.harness_of(rec.session_id, rec.worktree), {}).get("name") or "")
        if name and name != rec.name:
            _name(ctx, rec.session_id, name)


def _name(ctx: GitContext, session_id: str, name: str) -> None:
    """Set one record's name under its lock. Not through `touch`: that stamps the heartbeat,
    and a sibling naming a session must not make it look more alive than it is."""
    path = _record_path(ctx, session_id)
    with store.file_lock(path.with_name(path.name + ".lock")):
        rec = get(ctx, session_id)
        if rec is not None:
            rec.name = name
            store.write_json(path, rec.to_dict())


def superseded(rec: SessionRecord) -> bool:
    """Is this record's process now running ANOTHER conversation?

    `/clear` and `/resume` move a running CLI to a new session id. The record left under the
    old one names a process that is alive, with the start time it registered with, so every
    liveness test here proves it alive for as long as the CLI runs: two sessions on one board
    that nobody was in (#253). Claude Code's registry lists that very process, with that start
    time, under the conversation it holds now (`claude_process.registered`), and another one
    there is the positive evidence the reaper accepts — only for a pid that is the CLI itself,
    read in this pid namespace. It was asked of `claude agents --json` at a session start,
    which reads the same registry, and every other gate in between counted the record live.

    Claude Code rewrites the file without waiting: a SessionStart after `/clear` can register
    the new conversation's record while the file still names the one left. A file not written
    since the record last was (`updatedAt`, where it has one) is behind it, and says nothing.
    """
    harness = hookio.harness_of(rec.session_id, rec.worktree)
    if not harness or rec.pid_trust != PID_TRUST_OWNER:
        return False
    if rec.pid_identity and rec.pid_identity != store.lock_identity():
        return False
    entry = claude_process.registered(rec.pid, _config_dir(rec))
    if entry is None or str(entry.get("procStart")) != rec.pid_fingerprint:
        return False
    written = entry.get("updatedAt")
    if isinstance(written, (int, float)) and written / 1000 < rec.heartbeat_at:
        return False
    holds = entry.get("sessionId")
    return isinstance(holds, str) and holds != harness


def label(rec: SessionRecord) -> str:
    """How a session is named wherever this plugin names one: its name, then the id prefix
    the rest of the board uses, or the prefix alone until a name is known."""
    short = rec.session_id[:8]
    return f"{rec.name} ({short})" if rec.name else short


def called(ctx: GitContext, session_id: str) -> str:
    """`label` for a session known only by id — a card's owner, a pull request's opener."""
    rec = get(ctx, session_id) if session_id else None
    return label(rec) if rec is not None else session_id[:8]


def who_works_in(ctx: GitContext, tree: Path, me: SessionRecord | None = None) -> str:
    """`label` of each live session working in `tree`, or "" where none is known to. For the
    refusal that sends a session out of another's tree, which named the tree and not who to
    ask about it (#253).

    One that is `me`'s own chat says so. Its name and id are the reader's own, and named bare
    they told fuddy-71 that fuddy-71 worked there, as if it were somebody else (#263).
    """
    where = hostos.resolve(tree)
    return ", ".join(as_seen_by(me, rec) for rec in one_per_session(live_sessions(ctx))
                     if hostos.resolve(Path(rec.worktree)) == where)


def as_seen_by(me: SessionRecord | None, rec: SessionRecord) -> str:
    """`label`, marked with what `rec` is to `me` where the two are one chat."""
    if me is None or not same_chat(me, rec):
        return label(rec)
    if of_this_chat(me, rec):
        return f"{label(rec)} [this chat]"
    return f"{label(rec)} [another process of this chat, such as a `claude -p` it started]"


def one_per_session(records: list[SessionRecord]) -> list[SessionRecord]:
    """Each running session once, at the tree it is working in.

    Identity is (harness id, tree), so a session that so much as `cd`s into another tree to
    read is registered there too, and was listed in that tree as if working in it (#253).
    Records of one process are one session (`_process_of`). The one shown is the latest to
    have written something, or, where none has, the one it started in.
    """
    chosen: dict[object, SessionRecord] = {}
    for rec in records:
        key = _process_of(rec) or rec.session_id
        if key not in chosen or _where_it_works(rec) > _where_it_works(chosen[key]):
            chosen[key] = rec
    return list(chosen.values())


def _where_it_works(rec: SessionRecord) -> tuple[bool, float]:
    """Ranks one session's records: having written beats not, then the latest write, or the
    earliest start among records that never wrote."""
    return (True, rec.heartbeat_at) if rec.last_touched else (False, -rec.started_at)


def is_idle(rec: SessionRecord) -> bool:
    """Quiet for a while. Cosmetic — the board dims it; nothing is enforced differently."""
    return (time.time() - rec.heartbeat_at) > HEARTBEAT_STALE_SECONDS


def load_all(ctx: GitContext) -> list[SessionRecord]:
    out: list[SessionRecord] = []
    for path in sorted(_sessions_dir(ctx).glob("*.json")):
        raw = store.read_json(path)
        if isinstance(raw, dict) and raw.get("session_id"):
            try:
                out.append(SessionRecord.from_dict(raw))
            except TypeError:
                continue
    return out


def register(ctx: GitContext, rec: SessionRecord) -> None:
    """Write a session's record whole: the record of a session that has none.

    Under the lock every other writer of the file takes, so it never lands between another
    hook's read and its write. A session that has a record is restarted (`restarted`), never
    registered over: this writes what the caller holds, and what a hook counted since the
    caller read it would go.
    """
    rec.heartbeat_at = time.time()
    _stamp(rec)
    path = _record_path(ctx, rec.session_id)
    with store.file_lock(path.with_name(path.name + ".lock")):
        store.write_json(path, rec.to_dict())


def _stamp(rec: SessionRecord) -> None:
    """Write down which process `rec.pid` is, as read now: its start time, where, which boot."""
    # Always re-stamp: a resume rewrites `pid` to the new CLI process, and keeping the
    # previous process's start time made is_live read its own record as a recycled pid —
    # positive evidence of death for a session that had just started.
    rec.pid_fingerprint = pid_fingerprint(rec.pid) or rec.pid_fingerprint
    # Where that pid was read, for the same reason: it is this process that resolved it.
    rec.pid_identity = store.lock_identity()
    rec.boot_id = current_boot()
    # And the registry it is listed in: a sibling started under another config dir is not in
    # this one's, and read against it, its tree was nobody's while it ran.
    rec.config_dir = str(claude_process.config_dir())


def _config_dir(rec: SessionRecord) -> Path | None:
    """The config dir whose registry lists `rec`'s CLI; None for the reading hook's own."""
    return Path(rec.config_dir) if rec.config_dir else None


def restamped(ctx: GitContext, rec: SessionRecord) -> SessionRecord:
    """`rec`, stamped with the CLI this hook runs under where its own stamp names no CLI that
    still holds this conversation (`_its_cli_holds_it`).

    `register` re-stamps at session start, and not every session start is heard here. One
    that ran with its working directory outside this clone — a session resumed in the home
    directory that then `cd`-ed into the repository — left the record carrying the previous
    boot's pid and start time. Every sibling read that as proof of death: the live chat's
    card was shown to them as reclaimable, and its record and leases were theirs to reap at
    their next start. A hook running for this session id, under a CLI it resolves, is the
    proof that it lives.

    Only a stale stamp is replaced: one left where no CLI was named, one naming a process that is
    not a CLI Claude Code lists, or one it lists in another conversation now — a wrapper that
    called itself `claude`, the chat above a `claude -p` started by its real path, a CLI that
    `/clear`-ed (card 0046). A record whose own CLI still runs this conversation is that CLI's,
    and taking it over would hand the record back and forth on every call.

    Unless that process is the chat's past (`_resumed_past`), judged as the record stood
    before this call wrote to it: the chat has resumed in another process since, so the
    hook running for this id is not the old CLI's. Left with the old pid, this call's own
    write made the record "written after the resume", live again: a chat that resumed in
    the main checkout and went back into its tree with `EnterWorktree` was refused the
    removal of that tree, the merge in it and its own card, all as "another process of this
    chat" (#312, #319), and its agent's write in the agent's tree under the card it was
    handed (#320, #321). Stamped with the CLI that is writing, the record is the chat's
    again wherever this process acts. The old CLI writing for itself still finds its own pid
    here and changes nothing: that is the process writing again, and live again (decision
    0091).
    """
    pid, trust = resolve_owner()
    same_boot = rec.boot_id == current_boot()
    if trust != PID_TRUST_OWNER or (pid == rec.pid and rec.pid_trust == trust and same_boot):
        return rec
    if same_boot and _its_cli_holds_it(rec) and not _resumed_past(rec, load_all(ctx)):
        return rec

    def stamp(record: SessionRecord) -> None:
        record.pid, record.pid_trust = pid, trust
        _stamp(record)

    return _rewrite(ctx, rec.session_id, stamp) or rec


def _its_cli_holds_it(rec: SessionRecord) -> bool:
    """Is `rec`'s pid a CLI still running `rec`'s conversation? Named as the CLI, not dead, and,
    where Claude Code lists its CLIs, listed under this conversation. Where it lists none, being
    alive is all a pid can say, as it was before the registry was read."""
    if rec.pid_trust != PID_TRUST_OWNER or _pid_says_dead(rec) or superseded(rec):
        return False
    return claude_process.registered(rec.pid, _config_dir(rec)) is not None or \
        not claude_process.keeps_a_registry(_config_dir(rec))


def works_now(rec: SessionRecord) -> bool:
    """Is a CLI still running `rec`'s conversation? Where its pid was never resolved to a CLI,
    nothing here can say otherwise, and `is_live` stands as the answer."""
    return rec.pid_trust != PID_TRUST_OWNER or _its_cli_holds_it(rec)


def taken_back_from_the_past(ctx: GitContext) -> int:
    """Stamp a chat's resumed CLI onto each record an older version left naming the CLI before
    the resume, though the resumed chat wrote it since. Returns how many.

    Until `restamped` took a record of the chat's past over, the resumed chat's calls in a tree
    it went back into wrote the old CLI's record as that CLI's, and it stood live, another
    process of the chat, for as long as the old CLI ran (#312). Such a record predates the
    resume and was written after it, by a process this version cannot name: the resumed chat,
    by every account of the case, since a CLI left with nobody in it writes nothing.
    """
    records = load_all(ctx)
    moved = 0
    for rec in records:
        harness = hookio.harness_of(rec.session_id, rec.worktree)
        before = replace(rec, heartbeat_at=rec.started_at)
        now = [other for other in records if harness and other.resumed_at <= rec.heartbeat_at
               and _resumed_since(before, other, harness) and not _related(rec.pid, other.pid)]
        if not now:
            continue
        chat = max(now, key=lambda other: other.resumed_at)

        def stamp(record: SessionRecord, chat: SessionRecord = chat) -> None:
            record.pid, record.pid_trust, record.pid_fingerprint = chat.pid, chat.pid_trust, \
                chat.pid_fingerprint
            record.pid_identity, record.boot_id = chat.pid_identity, chat.boot_id
            record.config_dir = chat.config_dir

        moved += _rewrite(ctx, rec.session_id, stamp) is not None
    return moved


def own_record(ctx: GitContext, session_id: str, transcript: str = "") -> SessionRecord:
    """The record of the session whose hook is running, as that hook is about to write it:
    registered where it has none (`adopt`), stamped with this CLI where its stamp is stale or
    the chat's past (`restamped`).

    One door for every hook that writes the session's own record. Only `pre-tool` stamped, so
    the founder's next message, heard in a tree the resumed chat had gone back into, wrote
    the old CLI's record as if that CLI had written again, and the tree was another process's
    from then on (#312).
    """
    rec = get(ctx, session_id)
    if rec is None:
        return adopt(ctx, session_id, transcript)
    if not rec.snapshot:
        rec = _snapshot_taken(ctx, rec, transcript)
    return restamped(ctx, rec)


def _snapshot_taken(ctx: GitContext, rec: SessionRecord, transcript: str) -> SessionRecord:
    """`rec` with the baseline `adopt` takes, of the tree as it is now. For a record an older
    version wrote, once: what the session wrote here before this is not verified that once."""
    baseline = _snapshot(ctx, transcript)

    def change(current: SessionRecord) -> None:
        if not current.snapshot:
            current.baseline_commit, current.snapshot = baseline, True

    return _rewrite(ctx, rec.session_id, change, beat=False) or rec


def _snapshot(ctx: GitContext, transcript: str) -> str:
    """What the tree holds now, set on the newest commit made before the chat began
    (`began_on`), or on the branch point where no transcript says when."""
    from .gitctx import stash_baseline

    return stash_baseline(ctx, began_on(ctx, transcript) or branch_point(ctx))


def branch_point(ctx: GitContext) -> str:
    """Where this branch diverged from the trunk (`gitctx.fork_point`), or HEAD when git names
    no trunk.

    Used only when the real baseline is unrecoverable. Everything since the branch point
    is treated as this session's work, which is deliberately too much: an over-wide diff
    asks for evidence that was already earned, while a too-narrow one lets unverified
    work through silently.
    """
    from .gitctx import fork_point

    return fork_point(ctx) or ctx.head


def in_this_tree(ctx: GitContext, baseline: str) -> str:
    """`baseline`, or the commit this linked tree was made at (`made_at`) where the tree was made
    after it on HEAD's line: what the tree started from is its base code, not its work.

    A subagent's calls arrive under its chat's harness id, and the record they leave in the
    agent's tree takes its baseline where the chat began (`began_on`, from the chat's transcript).
    A planner agent's `claude-bp freeze --refactor` in a tree cut 159 commits later was refused
    over product files the chat had changed before cutting it, none of them the agent's (card
    0184). A tree made before `baseline` keeps it: what the chat did there is its own."""
    from .gitctx import is_ancestor, start_of

    made = made_at(ctx)
    if not made or not baseline:
        return baseline
    start = start_of(ctx, baseline)
    raised = made != start and is_ancestor(ctx, start, made) and is_ancestor(ctx, made)
    return made if raised else baseline


def made_at(ctx: GitContext) -> str:
    """The commit this linked tree was made at: the oldest entry of its own HEAD's reflog, which
    `git worktree add` starts. "" for the main checkout, whose reflog starts at the clone, and
    where git keeps no reflog for the tree."""
    from .gitctx import _run

    if not ctx.is_worktree:
        return ""
    kept = _run(["reflog", "show", "--format=%H", "HEAD", "--"], ctx.worktree_root,
                check=False).split()
    return kept[-1] if kept else ""


def began_on(ctx: GitContext, transcript: str) -> str:
    """The newest commit on HEAD's first-parent chain committed before the chat's first
    transcript entry; "" when the transcript says no time or no commit is that old."""
    from .gitctx import _run

    began = _began(transcript)
    if not began or not ctx.head:
        return ""
    return _run(["rev-list", "--first-parent", "-n", "1", f"--before=@{int(began)}", "HEAD"],
                ctx.worktree_root, check=False).strip()


def _began(transcript: str) -> float:
    """When the chat began: the first timestamp its transcript holds, in its first lines; 0.0
    when none can be read."""
    from datetime import datetime

    try:
        with open(transcript, encoding="utf-8", errors="replace") as handle:
            for _, line in zip(range(50), handle):
                try:
                    stamp = json.loads(line).get("timestamp")
                    return datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
                except (ValueError, AttributeError, TypeError):
                    continue
    except OSError:
        return 0.0
    return 0.0


def adopt(ctx: GitContext, session_id: str, transcript: str = "") -> SessionRecord:
    """Re-register a session whose record is missing, and keep enforcing.

    A gate that finds no record has two options and only one of them is defensible.
    Allowing means a deleted file silently switches off the secret scan, the leases and
    the evidence gate — enforcement you can remove with `rm`.

    The baseline is where this gets subtle. Anchoring at HEAD looks natural and is
    exactly wrong: every commit the session already made then falls outside the diff, the
    evidence gate is handed an empty change list, and it allows the turn over a red
    suite. So the fallback is the branch point, which over-reports rather than
    under-reports — and for a fail-closed gate, demanding evidence for slightly too much
    is the survivable direction.

    And what the tree held when the hook first saw the chat in it is not the chat's: a chat
    started outside a repository that only read in it had every untracked and edited file
    there filed on a card in its name, and every commit of the branch (card 0135). So the
    baseline is the snapshot session-start takes (`gitctx.stash_baseline`), set on the newest
    commit made before the chat began (`began_on`, its `transcript`), and on the branch
    point where no transcript says when: the chat's own commits stay its work.

    A chat reaped here while it worked elsewhere (`_gone_elsewhere`) and acting here again gets
    back what the reap took, as session-start gives a resumed one: the baseline and the
    instruction from the reap log, its cards through `plan.reclaim` (card 0231).
    """
    from . import plan

    pid, trust = resolve_owner()
    remembered = reaped_memory(ctx, session_id) if session_id else {}
    kept = str(remembered.get("baseline_commit") or "")
    rec = SessionRecord(
        session_id=session_id or f"anon-{pid}",
        pid=pid,
        pid_trust=trust,
        worktree=ctx.worktree_root.as_posix(),
        branch=ctx.branch,
        baseline_commit=kept or _snapshot(ctx, transcript),
        task_statement=str(remembered.get("task_statement") or ""),
        task_paths=list(remembered.get("task_paths") or []),
        started_at=time.time(),
        heartbeat_at=time.time(),
        snapshot=bool(remembered.get("snapshot")) if kept else True,
    )
    register(ctx, rec)
    if remembered:
        with contextlib.suppress(OSError):  # a card left in `next` costs one claim by hand
            plan.reclaim(ctx, rec.session_id)
    return _with_its_instruction(ctx, rec)


def _with_its_instruction(ctx: GitContext, rec: SessionRecord) -> SessionRecord:
    """The founder's instruction, carried to a new id of the session that was given it.

    It is recorded under the id the session had when the founder spoke, the main checkout's
    in the ordinary flow. A session that entered its tree straight after was a new record
    there with no statement, and the rule that asks for a card at the first write reads the
    statement: it never fired in the tree, where the work happens, and the card was asked
    for only at Stop, after three files. The freshest statement among its other ids, with
    the paths it named; nothing from a sibling, which `identities` never includes.
    """
    given = [other for other in (get(ctx, sid) for sid in identities(ctx, rec.session_id))
             if other is not None and other.session_id != rec.session_id and other.task_statement]
    if not given:
        return rec
    source = max(given, key=lambda other: other.heartbeat_at)
    return touch(ctx, rec.session_id, task_statement=source.task_statement,
                 task_paths=list(source.task_paths)) or rec


def instruct(ctx: GitContext, session_id: str, paths: list[str], statement: str = "",
             limit: int = 64) -> None:
    """Record what the founder said under every id this one session has, not the one it spoke to.

    `_with_its_instruction` hands a new id the instruction ONCE, when the id is made. Every
    later message was recorded under whichever id the hook happened to run as, and that
    moves: a compaction puts the shell back in the main checkout, so the next message lands
    there, and the session `cd`s into its tree again and ends its turn as the tree's id.
    The Stop gate read the tree's record, which still held what was said when the tree was
    entered — "в другом чате делали редизайн…", the session's first message, quoted as the
    task over a request three compactions later (#236).

    Paths accumulate across all of them, because they are one session's; the statement,
    when one is given, replaces on all of them.
    """
    mine = [rec for rec in (get(ctx, sid) for sid in identities(ctx, session_id))
            if rec is not None]
    known = {path for rec in mine for path in rec.task_paths} | set(paths)
    updates: dict[str, Any] = {"task_paths": sorted(known)[:limit]}
    if statement:
        updates["task_statement"] = statement
    for rec in mine:
        touch(ctx, rec.session_id, **updates)


# Claude Code's `/goal` reaches `UserPromptSubmit` exactly as typed, the command included —
# measured on 2.1.282. Its words for taking a goal down are the harness's own, from its
# documentation of the command.
GOAL_COMMAND = re.compile(r"/goal(?:\s+|$)")
GOAL_CLEARED = frozenset({"clear", "stop", "off", "reset", "none", "cancel"})


def without_the_goal_command(text: str) -> str:
    """What a founder's message instructs, with Claude Code's `/goal` taken off the front.

    `/goal <condition>` instructs the condition: the harness starts the goal's first turn
    with it as the directive, and holds it from then on where no hook sees it. The command
    is not part of the instruction, and recorded as typed it was the task — "/goal довести
    v4 до готовности…" on the board, on the card and in every refusal quoting it. `/goal`
    alone asks for the status and `/goal clear` takes the goal down; neither says what to
    do, so both come back empty. Anything else comes back as it came.
    """
    stripped = text.strip()
    command = GOAL_COMMAND.match(stripped)
    if command is None:
        return text
    condition = stripped[command.end():].strip()
    return "" if condition.lower() in GOAL_CLEARED else condition


def as_read(ctx: GitContext, session_id: str) -> SessionRecord:
    """The session's record as the disk has it, or an unsaved blank one: what a gate under lite
    reads, writing nothing (decision 0197). The start and the founder's messages keep it."""
    return get(ctx, session_id) or SessionRecord(
        session_id=session_id, pid=0, worktree=str(ctx.worktree_root), branch=ctx.branch,
        baseline_commit="", started_at=0.0, heartbeat_at=0.0)


def get(ctx: GitContext, session_id: str) -> SessionRecord | None:
    raw = store.read_json(_record_path(ctx, session_id))
    if not isinstance(raw, dict) or not raw.get("session_id"):
        return None
    try:
        return SessionRecord.from_dict(raw)
    except TypeError:
        return None


def _rewrite(ctx: GitContext, session_id: str, change,
             beat: bool = True) -> SessionRecord | None:
    """Read this session's record, apply `change`, stamp the heartbeat, write it back.

    Under the record's own lock, re-read inside it. Each session owns its file, and that
    was taken to mean one writer — but parallel tool calls and every subagent of a session
    run their hooks at the same instant against the same record, since a subagent's calls
    arrive under its parent's session id. Each wrote back the record it had read, and the
    others' updates vanished: eight parallel Bash calls moved `tool_calls` by two.
    """
    path = _record_path(ctx, session_id)
    with store.file_lock(path.with_name(path.name + ".lock")):
        rec = get(ctx, session_id)
        if rec is None:
            return None
        change(rec)
        if beat:
            rec.heartbeat_at = time.time()
        store.write_json(path, rec.to_dict())
    return rec


def restarted(ctx: GitContext, session_id: str, pid: int, pid_trust: str,
              branch: str, resumed: bool = False) -> SessionRecord | None:
    """This session's record as a resume or a compaction leaves it, or None where it has none.

    The same record, naming the process it runs under now and the branch it stands on. Changed
    under the record's lock and read again inside it: a session start after a compaction runs
    beside the tool calls of the session's agents, which count in this file, and the start
    wrote back the record it had read before its git calls, taking their counts with it.
    `resumed` stamps the moment the chat came back in this process (`resumed_at`).
    """
    def change(rec: SessionRecord) -> None:
        rec.pid, rec.pid_trust, rec.branch = pid, pid_trust, branch
        if resumed:
            rec.resumed_at = time.time()
        _stamp(rec)

    return _rewrite(ctx, session_id, change)


def follow_the_branch(ctx: GitContext, rec: SessionRecord) -> SessionRecord:
    """`rec` on the branch its tree has out now, its baseline taken again where that branch left
    the remote trunk (`rebased_for`). `rec` itself where the branch has not changed.

    The record kept the branch and baseline the session started on. One that merged its pull
    request and went on with `git switch -c feat/next origin/main` measured feat/next from a
    commit the trunk no longer carried, and every file in the tree was its work.
    """
    if ctx.branch in ("", "HEAD") or rec.branch == ctx.branch:
        return rec
    then = rec.baseline_commit
    now = rebased_for(ctx, then)

    def change(current: SessionRecord) -> None:
        if current.branch != ctx.branch and current.baseline_commit == then:
            current.branch, current.baseline_commit = ctx.branch, now

    return _rewrite(ctx, rec.session_id, change, beat=False) or rec


def rebased_for(ctx: GitContext, baseline: str) -> str:
    """The baseline of a session whose tree is on a branch other than the one it was taken on:
    where HEAD left the remote trunk, when `baseline` stands behind that point or is no ancestor
    of HEAD at all; `baseline` otherwise, and where no remote trunk answers.

    Only forward over what the remote trunk already holds, which is landed work and nobody's
    turn: a branch cut from the session's own commits keeps them, and a local trunk is never
    asked, since a session that committed to it would lose its commits from its diff.
    """
    from .gitctx import _run, is_ancestor, start_of, trunk

    remote = trunk(ctx).remote
    fork = _run(["merge-base", "HEAD", remote], ctx.worktree_root, check=False).strip() \
        if remote and ctx.head else ""
    start = start_of(ctx, baseline) if baseline else ""
    if not fork or fork == start:
        return baseline
    if not start or is_ancestor(ctx, start, fork) or not is_ancestor(ctx, start, "HEAD"):
        return fork
    return baseline


def _assign(rec: SessionRecord, updates: dict[str, Any]) -> None:
    for key, value in updates.items():
        if hasattr(rec, key):
            setattr(rec, key, value)


def touch(ctx: GitContext, session_id: str, **updates: Any) -> SessionRecord | None:
    """Refresh the heartbeat and apply field updates, without losing a concurrent hook's."""
    return _rewrite(ctx, session_id, lambda rec: _assign(rec, updates))


def amend(ctx: GitContext, session_id: str, **updates: Any) -> SessionRecord | None:
    """Apply field updates to a record and leave its heartbeat where it was, for a repair.

    `touch` is the session saying it is alive. A repair run from another session's start
    is not: on Windows, where no pid can be probed, the heartbeat alone tells an ended
    session from a live one, and a touched record read live again for 36 hours.
    """
    return _rewrite(ctx, session_id, lambda rec: _assign(rec, updates), beat=False)


def count(ctx: GitContext, session_id: str, counter: str, ceiling: int = 0,
          **updates: Any) -> int:
    """Add one to a counter on this session's record, and return what it held before.

    Read and added in one step under the lock, because a value read when the hook started
    is stale by the time it is written: parallel calls each wrote the count they read plus
    one, and every one but the last was lost.

    With a `ceiling`, a counter already at it is left where it is: a call refused for it
    is not work the session did. `updates` land in the same write. 0 for no record.
    """
    before: list[int] = []

    def add_one(rec: SessionRecord) -> None:
        before.append(int(getattr(rec, counter) or 0))
        if ceiling <= 0 or before[0] < ceiling:
            setattr(rec, counter, before[0] + 1)
        _assign(rec, updates)

    _rewrite(ctx, session_id, add_one)
    return before[0] if before else 0


# When the Stop gate last let a turn of this session end with none of its agents at work, in
# `tool_signatures`: every agent the chat had sent off before then had reported back.
SETTLED_AT = "_settled_at"


def settled_at(ctx: GitContext, session_id: str) -> float:
    """`SETTLED_AT` for this chat, under any id it has had; 0.0 where no turn of it has."""
    latest = 0.0
    for identity in identities(ctx, session_id):
        rec = get(ctx, identity)
        value = rec.tool_signatures.get(SETTLED_AT) if rec is not None else None
        if isinstance(value, (int, float)):
            latest = max(latest, float(value))
    return latest


def settled_since(ctx: GitContext, rec: SessionRecord) -> bool:
    """Has a turn of `rec`'s chat ended with none of its agents at work since `rec` last wrote?

    The record an agent's tool calls leave in its tree names the chat's CLI and reads live for
    as long as that CLI runs. A settle after its last write says the agent reported back; the
    chat's own Stop in that tree writes the record after settling, so never reads as one (card
    0179).
    """
    return settled_at(ctx, rec.session_id) > float(rec.heartbeat_at or 0)


def unregister(ctx: GitContext, session_id: str) -> None:
    hostos.unlink(_record_path(ctx, session_id))
    release_all(ctx, session_id)


def reap(ctx: GitContext, exclude: str | None = None) -> list[SessionRecord]:
    """Remove dead sessions and release their leases. Returns what was reaped.

    Without this, every tool in the surveyed field leaves a crashed session marked
    in-progress forever, and its file leases poison those paths permanently. A record whose
    CLI has moved to another conversation is dead too (`superseded`).
    """
    known = _registered(ctx)
    dead: list[SessionRecord] = []
    records = load_all(ctx)
    for rec in records:
        # The session firing SessionStart right now is alive by definition, and
        # reaping it here destroyed its baseline: the rebuild found no record and
        # re-derived from HEAD, so every commit already made fell outside the diff
        # and the Stop gate saw nothing to verify. An ordinary resume disarmed it.
        if rec.session_id == exclude:
            continue
        if not is_live(ctx, rec, known, records):
            dead.append(rec)
            # The baseline goes into the reap log, not just the record. A crashed
            # session is reaped by a sibling, and when the founder resumes it the rebuild
            # finds no record and re-anchors at HEAD — so every commit made before the
            # crash falls outside the diff and the Stop gate has nothing to verify.
            # Reaping the process must not amnesty the work it already did.
            #
            # Logged BEFORE the record goes, never after: a resume landing between the
            # two found neither the record nor the log entry and started from HEAD — the
            # amnesty above, reopened for as long as the unlink took.
            store.append_jsonl(
                store.tier_b(ctx, REAPED_LOG),
                {
                    "session_id": rec.session_id,
                    "pid": rec.pid,
                    "reaped_at": time.time(),
                    "baseline_commit": rec.baseline_commit,
                    "snapshot": rec.snapshot,
                    "task_statement": rec.task_statement,
                    "task_paths": rec.task_paths,
                },
            )
            hostos.unlink(_record_path(ctx, rec.session_id))
    if dead:
        _trim_reaped_log(ctx)
        _release_many(ctx, {r.session_id for r in dead})
        # Claims on the work ledger are released too. Without this a crashed session
        # leaves its task marked in-flight forever, which is the state every surveyed
        # tool leaves behind and the reason their boards stop being believed.
        from . import plan

        for record in dead:
            try:
                plan.release(ctx, record.session_id)
            except OSError:
                continue
    return dead


def _trim_reaped_log(ctx: GitContext) -> None:
    """Keep the reap log bounded. It was the one structure here that only ever grew.

    Measured over 400 sessions in one repository: every other file is rewritten or
    deleted, and this one is append-only at roughly 200 bytes a session, so it reaches
    megabytes over a year and `reaped_memory` scans all of it on every resume that finds
    no record. The cap is generous on purpose — its whole job is to let a session crashed
    a moment ago recover its baseline, and a session reaped a thousand reaps ago is not
    coming back.
    """
    path = store.tier_b(ctx, REAPED_LOG)
    entries = store.read_jsonl(path)
    if len(entries) <= REAPED_LOG_MAX:
        return
    store.atomic_write(
        path, "".join(store.dumps(e) + "\n" for e in entries[-REAPED_LOG_MAX:]), mode=0o600
    )


def reaped_memory(ctx: GitContext, session_id: str) -> dict:
    """What a reaped session knew, so resuming it does not start from a clean slate."""
    latest: dict = {}
    for entry in store.read_jsonl(store.tier_b(ctx, REAPED_LOG)):
        if isinstance(entry, dict) and entry.get("session_id") == session_id:
            latest = entry
    return latest


def live_sessions(ctx: GitContext, exclude: str | None = None) -> list[SessionRecord]:
    known = _registered(ctx)
    records = load_all(ctx)
    return [r for r in records if r.session_id != exclude and is_live(ctx, r, known, records)]


def _process_of(record: SessionRecord) -> tuple[str, int, str] | None:
    """(harness id, CLI pid, its start time): what makes two records one running session.

    None where any half is unknown — an id that was not composed here, an anonymous one, or
    a pid never resolved to the CLI itself (`_cli_of`).
    """
    harness = hookio.harness_of(record.session_id, record.worktree)
    cli = _cli_of(record)
    return (harness, *cli) if harness and cli else None


def _cli_of(record: SessionRecord) -> tuple[int, str] | None:
    """(CLI pid, its start time): the running CLI a record names, whichever conversation it
    was written for. None where the pid was never resolved to the CLI itself: an unresolved
    pid is some ancestor that real siblings genuinely share, and taking it for this session
    would hide the sibling this registry exists to surface.
    """
    if record.pid_trust != PID_TRUST_OWNER or record.pid <= 0:
        return None
    return record.pid, record.pid_fingerprint


def identities(ctx: GitContext, session_id: str, proven: bool = False,
               its_past: bool = False) -> set[str]:
    """Every id this ONE session is registered under: its own, and the ones it left behind.

    The one answer to "is that record, that card, that lease, that tree this session's?"
    Its readers answered it three ways — the tree gate by the pid alone, the staging gate and
    the ledger by the chat and the process, the stamp by liveness — and a chat that resumed,
    or cleared, was refused its own tree, its card and its own files, each as another
    process's (#312, #361).

    Identity is (harness id, worktree), and Claude Code reports the tree as a hook's working
    directory from the first call after `cd` or `EnterWorktree` into it (measured on
    2.1.280 and 2.1.281). So a session that files and claims its card in the main checkout
    and then enters the tree this plugin made for it is a second identity from its first
    call there, while the record it left behind stays live — it names the same process.
    Every rule asking "is that card, that lease, that record mine?" then answered no about
    the session doing the asking: its own card was a stranger's, `claim` refused it as held
    by a live session that was itself, and `git add -A` in its own tree was refused over
    its own paths.

    United on BOTH halves, never on one. `claude -p` children inherit one harness id and are
    separate processes — the reason the tree is in the identity at all — so the process has
    to match too, start time included, or a recycled pid would be taken for this session.
    Subagents share both halves: they are this session's own hands, and count as it.

    `its_past` adds what this CLI left under another conversation id. `/clear` or `/resume`
    inside one CLI moves it to a new id, and the record the conversation before left in a tree
    names this very process (`superseded`): never a sibling, so nothing it named or holds is
    in the way of what this session does there. `git add -A` was refused over the files it had
    named, while the gate asking whose tree it was read the pid alone (#361). Its cards are
    not this conversation's: decision 0028 hands them back to the board.

    Where the process cannot be named — every pid on a machine with no /proc, macOS and
    Windows among them — the tree registry answers instead (`_through_a_tree`), and it
    never overrules two pids that were both resolved. It answers for what the session holds,
    never for whose tree it is: `proven` leaves it out, for the gate that lets a write, a
    reset or a forced removal into a tree on the answer (decision 0032).
    """
    me = get(ctx, session_id) if session_id else None
    if me is None:
        return {session_id} if session_id else set()
    records = load_all(ctx)
    harness = hookio.harness_of(me.session_id, me.worktree)
    linked = _through_a_tree(ctx, me, harness, records) if harness and not proven else set()
    process = _process_of(me)
    left = _cli_of(me) if its_past else None
    return {session_id} | {
        record.session_id for record in records
        if _one_session(process, _process_of(record), record.session_id in linked)
        or (left is not None and _cli_of(record) == left)
    }


def _one_session(process: tuple | None, other: tuple | None, linked: bool) -> bool:
    """Are two records of one harness id the same session, as far as the evidence goes?

    Two resolved pids decide, both ways: one process is one session wherever it stands,
    and two processes are two sessions however their trees were made. Only where either
    pid is unresolved does the tree registry get the say.
    """
    if process is not None and other is not None:
        return process == other
    return linked


def same_chat(me: SessionRecord, record: SessionRecord) -> bool:
    """Do two records carry one harness id: one chat, in whichever process (decision 0023)?"""
    harness = hookio.harness_of(me.session_id, me.worktree)
    return bool(harness) and hookio.harness_of(record.session_id, record.worktree) == harness


def of_this_chat(me: SessionRecord, record: SessionRecord) -> bool:
    """Is `record` this session, as far as anything this machine holds can tell?

    `identities` asks the process, because a `claude -p` shares its parent's harness id, and
    the tree registry where no pid was resolved. A tree made by hand is in no registry, so on
    a machine with no /proc the record a session left in its earlier tree was a stranger's:
    the session was refused the removal of its own finished tree, as another session's
    (#263). Here the harness id decides wherever the pids cannot. That is the most this
    machine can say, and it cannot tell such a record from a `claude -p` this chat started,
    so what it lets through is only an act that loses no uncommitted work.
    """
    return _one_session(_process_of(me), _process_of(record), same_chat(me, record))


def _through_a_tree(ctx: GitContext, me: SessionRecord, harness: str,
                    records: list[SessionRecord]) -> set[str]:
    """Ids of this harness standing where its tree came from, or in the tree made for it.

    The pid is the proof `identities` prefers, and it exists only where /proc does: every
    other pid is the hook's own shell, so nothing was ever united and every consequence of
    the split stood — the card lost in the tree, `claim` refused as a sibling's, the
    database gate refusing the session over itself. The registry of trees this plugin made
    is the other account of who is who: a tree made for harness id H and the main checkout
    it was made from hold one session between them, and so do two such trees, each of them
    that session's with the checkout. Tied to the checkout alone, an agent's tree and the
    tree its parent entered were two sessions to each other and one to the main checkout:
    the card the agent claimed in its tree did not cover its parent's write in the parent's
    tree, and `claim` refused it as a live session's, which was the chat (#315).
    """
    from . import worktree

    trees = worktree.made_for(ctx, harness)
    if not trees:
        return set()
    main = hostos.resolve(ctx.common_dir.parent)
    here = hostos.resolve(Path(me.worktree))
    places = trees | {main} if here == main or here in trees else set()
    return {
        record.session_id for record in records
        if hostos.resolve(Path(record.worktree)) in places
        and hookio.harness_of(record.session_id, record.worktree) == harness
    }


# --------------------------------------------------------------------------- leases


def _leases_path(ctx: GitContext) -> Path:
    return store.tier_b(ctx, LEASES_FILE)


# A lease is a claim on a FILE, and two worktrees hold two files. The key carries the
# tree as well as the path because the refusal's own reasoning — "whoever writes second
# wins silently" — is true only of two sessions in ONE tree, which is the arrangement
# `require_worktree` exists to forbid. Across trees the second writer produces a merge,
# and git resolves merges; refusing there was a second mechanism guarding a risk the
# first one had already removed (#163).
KEY_SEPARATOR = "\x00"


def lease_key(ctx: GitContext, relpath: str) -> str:
    return f"{ctx.worktree_root}{KEY_SEPARATOR}{relpath}"


def split_lease_key(key: str) -> tuple[str, str]:
    """(the tree that holds it, the path). ("", key) for a key written before v1.47.0."""
    tree, separator, relpath = key.partition(KEY_SEPARATOR)
    return (tree, relpath) if separator else ("", key)


def _lease_table(box_value: object) -> dict[str, dict]:
    """The lease table with every unusable row dropped, never a crash.

    The outer `isinstance(..., dict)` check guarded the table and not its rows, so one
    corrupt value — a truncated write, a hand-edit, a `>` into the file — made every
    `holder.get(...)` raise AttributeError inside the pre-write gate. That gate is
    fail-closed, so a single malformed byte in an ephemeral cache file would have
    refused every write in every session on the clone until someone found the file.

    A row that cannot be read is treated as no row: the path is simply unclaimed, and
    the next acquire overwrites it. Losing one lease is recoverable. Losing the ability
    to write is not.
    """
    if not isinstance(box_value, dict):
        return {}
    return {
        path: holder
        for path, holder in box_value.items()
        # A row written before the key carried a tree says "somebody, somewhere, holds
        # this filename", which is not a question this code can answer any more. They
        # expire inside the TTL regardless, so they are dropped rather than migrated.
        if isinstance(path, str) and isinstance(holder, dict) and KEY_SEPARATOR in path
    }


def _holder_is_standing(ctx: GitContext, holder: dict) -> bool | None:
    """Is the session named on this lease still one of the live ones? None if unrecorded.

    `is_live` is the single rule for that question — pid, heartbeat, and a worktree git
    still knows about — and the lease table was its one reader that never asked. `reap`
    does ask, and releases the leases of every session that fails it, but reap runs at
    SessionStart and entering a worktree fires no SessionStart. Identity is (harness id,
    worktree), so one chat moving to a fresh tree becomes a new session with no lifecycle
    event in between: nothing reaps the record it left behind, and the leases it took in
    a tree that `git worktree remove` has since deleted go on standing for the rest of the
    TTL — against the one chat that provably cannot be editing them, since the tree those
    files lived in is gone (#100).

    None, not False, when no record exists. A lease with no session behind it is reap's to
    clear, and reading a missing record as permission would hand the path over during the
    window where a live session's record has been deleted and not yet re-adopted. The pid
    and the TTL stay the answer there.
    """
    record = get(ctx, str(holder.get("session_id") or ""))
    return None if record is None else is_live(ctx, record)


def _holder_stands(ctx: GitContext, holder: dict, now: float) -> bool:
    """Does another session's claim on this path still hold?

    The TTL is the load-bearing half. The pid is only a way to hand a path back early
    when its holder crashed — and only when that pid is the CLI's, because a lease
    stamped with the hook's shell wrapper reads as dead the instant it is written. That
    is how the contended-file refusal came to be unfireable between two real chats while
    the doctor check for it passed: the check holds the lease inside one live process,
    where the wrapper happens to still be alive.

    The registry outranks both when it has an answer: it is the same evidence plus the
    worktree, and a pid says nothing about a session whose tree was removed under it.
    """
    if holder.get("expires_at", 0) <= now:
        return False
    recorded = _holder_is_standing(ctx, holder)
    if recorded is not None:
        return recorded
    if holder.get("pid_trust") != PID_TRUST_OWNER:
        return True
    return pid_alive(int(holder.get("pid", -1)))


def acquire_lease(ctx: GitContext, session_id: str, relpath: str, ttl: float = 1800.0,
                  agent_id: str = "") -> str | None:
    """Claim exclusive intent to edit a path.

    Returns None on success, or the owning session id on refusal. Re-acquiring your
    own lease is idempotent, and a lease whose owner is dead or whose TTL expired is
    taken over rather than respected. `agent_id` is the hook's name for the agent making the
    claim, "" for a chat's own call: `elsewhere_on` tells two agents of one chat apart by it.
    """
    now = time.time()
    pid, trust = resolve_owner()
    key = lease_key(ctx, relpath)
    with store.guarded_json(_leases_path(ctx), default={}) as box:
        table = _lease_table(box[0])
        holder = table.get(key)
        if (holder and holder.get("session_id") != session_id
                and _holder_stands(ctx, holder, now)):
            return str(holder.get("session_id"))
        table[key] = {
            "session_id": session_id,
            "pid": pid,
            "pid_trust": trust,
            "acquired_at": now,
            "expires_at": now + ttl,
            "agent_id": agent_id,
        }
        box[0] = table
    return None


def release_all(ctx: GitContext, session_id: str) -> int:
    return _release_many(ctx, {session_id})


def _release_many(ctx: GitContext, session_ids: set[str]) -> int:
    removed = 0
    with store.guarded_json(_leases_path(ctx), default={}) as box:
        table = _lease_table(box[0])
        for path in [p for p, h in table.items() if h.get("session_id") in session_ids]:
            table.pop(path, None)
            removed += 1
        box[0] = table
    return removed


def leases_held_by(ctx: GitContext, session_id: str, tree: Path | None = None) -> list[str]:
    """The paths this session holds — in `tree` alone when one is named, since a lease is a
    claim on a file in ONE tree and the same name in another tree is another file (#163)."""
    table = _lease_table(store.read_json(_leases_path(ctx), default={}))
    held = [split_lease_key(k) for k, h in table.items() if h.get("session_id") == session_id]
    return sorted(path for where, path in held if tree is None or where == str(tree))


def elsewhere_on(ctx: GitContext, relpath: str, session_id: str,
                 agent_id: str = "") -> list[str]:
    """Live sessions in OTHER trees that have claimed this same path.

    Not a refusal and never one: they are editing a different file with the same name, on
    a different branch, and what comes of that is a merge. It is worth knowing before the
    merge rather than after it, which is a fact, and facts travel by the inbox (#163).

    Never a chat and its own hand: an agent it sent off with `isolation: "worktree"` edits in
    its own tree under the chat's harness id, and each file it shared with the chat woke the
    chat with a notice about itself, a dozen in ten minutes from nine agents (#386). The chat
    merges what its agents bring back; a `claude -p` it started is passed over the same way.
    Nor two agents of one chat: each runs inside the chat's CLI, so a note queued for one is
    drained into the chat's own socket, and the chat that sent both was told about itself,
    dozens of times a day (decision 0129). Two `claude -p` it started are CLIs of their own,
    each with its own socket: they still hear of each other.
    `agent_id` is the hook's for the call asking, as `acquire_lease` takes it.
    """
    table = _lease_table(store.read_json(_leases_path(ctx), default={}))
    now = time.time()
    mine = str(ctx.worktree_root)
    harness = hookio.harness_of(session_id, mine)
    asking: dict[str, Any] | None = None
    out = []
    for key, holder in table.items():
        tree, path = split_lease_key(key)
        if path != relpath or tree == mine:
            continue
        held_by = str(holder.get("session_id"))
        if held_by == session_id or not _holder_stands(ctx, holder, now):
            continue
        if harness and hookio.composed_from(held_by, harness):
            if asking is None:
                pid, trust = resolve_owner()
                asking = {"pid": pid, "pid_trust": trust, "agent_id": agent_id}
            if _a_chat_and_its_own(asking, holder):
                continue
        out.append(held_by)
    return sorted(set(out))


def _a_chat_and_its_own(one: dict[str, Any], other: dict[str, Any]) -> bool:
    """Of two claims under one harness id, is one the chat's and the other its own hand's, an
    agent's or a `claude -p`'s, or are both the chat's or its agents'? False for two siblings.

    The CLI process decides, as the claims recorded it: an agent runs inside its chat's, so one
    process is the chat, its agents, or two of them, all of whose notes reach the one chat
    (decision 0129); a `claude -p` is a CLI of its own under the chat's, so one process above
    the other is the chat and its `claude -p`, two side by side are siblings, and an agent
    beside a `claude -p` is too. Where either pid is not a CLI's, nothing tells
    them apart, and they are a chat and its own, as #386 asked.
    """
    agents = [str(claim.get("agent_id") or "") for claim in (one, other)]
    pids = [int(claim.get("pid") or 0) if claim.get("pid_trust") == PID_TRUST_OWNER else 0
            for claim in (one, other)]
    if min(pids) <= 0 or pids[0] == pids[1]:
        return True
    return not any(agents) and _related(*pids)
