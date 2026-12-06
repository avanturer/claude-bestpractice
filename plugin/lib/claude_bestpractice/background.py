"""Finished background sessions of this repository, handed to `claude rm` (card 0217, #532).

Claude Code keeps each background session in `<config dir>/jobs/<id>/state.json` and lists it in
`claude agents` and the VS Code Sessions pane until somebody runs `claude rm <id>`. fuddy, 06.12:
nine there, six done and two never sent a prompt, each removed by hand. `claude rm` is Claude
Code's own command for it: it keeps what is unsafe to take (unpushed work in the session's tree, a
session still attached) and keeps the conversation for `claude --resume`, so this module decides
only which sessions to ask about, as decision 0019 decides only which trees to ask git about.

Read from the state files alone, never from `claude agents --json`: that is a CLI start at every
session start, and it calls a session that never got a prompt "failed", which a real failure is
too. Nothing under the jobs folder is written or deleted here. Besides them, only whether a
transcript of a never-prompted one's session is under `<config dir>/projects/`: a stat, never
opened, and only for a job already past the grace period (card 0224).
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import claude_process, hostos, rulescope, sessions, store, worktree
from .gitctx import GitContext, resolve

# How long a finished session stays listed: the founder may still be reading its result, and a
# session made a minute ago may be about to get its first prompt.
GRACE_SECONDS = 2 * 3600.0
# How long a start leaves a session it asked about alone. A refusal over unpushed work lasts, one
# over an attached session clears within hours, and each ask is a CLI start (~150 MB, a second).
COOLDOWN_SECONDS = 6 * 3600.0
RM_TIMEOUT_SECONDS = 60
# At most one `claude rm` on the machine at a time, whichever repository asks and whether a start's
# run or `claude-bp sweep` does (review of 2.31.0): each is a CLI start (~150 MB), and every
# repository's sessions are in the one jobs folder. A lock beside the machine's heavy-run lock
# (`ci.heavy_lock`), held around each `claude rm`; one waits this long for the one before it.
RM_LOCK = "claude-rm.lock"
RM_LOCK_WAIT_SECONDS = RM_TIMEOUT_SECONDS + 15.0
# Tier B: {id: when a start last handed it to `claude rm`}.
ASKED = "background-removals.json"
JOB_KIND = "bg"


def _jobs() -> Path:
    return claude_process.config_dir() / "jobs"


def _stamp(value: object) -> float | None:
    """Epoch seconds of an ISO 8601 moment as Claude Code writes one ("...Z"); None for anything
    else. Python 3.10 reads no trailing Z, so it is spelled as an offset first."""
    if not isinstance(value, str) or not value:
        return None
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment.timestamp() if moment.tzinfo is not None else None


def _busy(state: dict) -> bool:
    """A task of its own running, a prompt queued or a monitor on: any count above zero."""
    flight = state.get("inFlight")
    if not isinstance(flight, dict):
        return False
    return any(isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0
               for n in flight.values())


def _no_turn_in_state(state: dict) -> bool:
    """Working, and its state shows no turn: nothing ended, no output, no tokens spent, no
    transcript read. By structure, not by the words `needs` shows (card 0224)."""
    return (state.get("state") == "working" and state.get("firstTerminalAt") is None
            and state.get("output") is None and not state.get("tokens")
            and not state.get("linkScanPath") and not state.get("linkScanOffset"))


def _no_transcript(state: dict) -> bool:
    """No conversation of its session under `<config dir>/projects/`: Claude Code keeps one for
    every session that got a prompt. A job naming no session or folder is not taken."""
    session, cwd = state.get("sessionId"), state.get("cwd")
    if not isinstance(session, str) or not isinstance(cwd, str) or not cwd \
            or not rulescope.SESSION_ID.fullmatch(session):
        return False
    return rulescope.kept_transcript(Path(cwd), session) is None


def _over(state: dict, now: float) -> bool:
    """A background session, done or never sent a prompt, idle for longer than the grace period.
    Not `failed`: a real failure is the founder's to read."""
    if state.get("template", JOB_KIND) != JOB_KIND or _busy(state):
        return False
    done = state.get("state") == "done"
    if not done and not _no_turn_in_state(state):
        return False
    since = _stamp(state["updatedAt"] if "updatedAt" in state else state.get("createdAt"))
    if since is None or since > now or now - since <= GRACE_SECONDS:
        return False
    return done or _no_transcript(state)


def _candidates(now: float) -> list[tuple[str, dict]]:
    """(id, state) of every job past the grace period, whichever repository it ran in."""
    try:
        entries = list(os.scandir(_jobs()))
    except OSError:
        return []
    found = []
    for entry in entries:
        try:
            if not hostos.is_dir(entry.path):
                continue
        except OSError:
            continue
        state = store.read_json(Path(entry.path) / "state.json", default=None)
        if isinstance(state, dict) and _over(state, now) \
                and isinstance(state.get("cwd"), str) and state["cwd"]:
            found.append((entry.name, state))
    return found


def _parts(path: str) -> tuple[str, ...]:
    return Path(os.path.normcase(hostos.realpath(path))).parts


def _within(path: tuple[str, ...], roots: list[tuple[str, ...]]) -> bool:
    """Is `path` one of `roots` or below one, component by component: never `fuddy-landing`
    for `fuddy`, which a string prefix would take."""
    return any(path[:len(root)] == root for root in roots if root)


def _of_this_repository(ctx: GitContext, found: list[tuple[str, dict]]) -> list[tuple[str, dict]]:
    """The jobs whose folder is in this repository: the main checkout, a tree git lists, or below.
    git is asked once, and only for a job outside the main checkout."""
    roots = [_parts(str(worktree.main_checkout(ctx)))]
    mine, rest = [], []
    for job, state in found:
        (mine if _within(_parts(state["cwd"]), roots) else rest).append((job, state))
    if rest:
        trees = [_parts(str(path)) for path, _branch, _state in worktree._trees_as_git_lists_them(ctx)]
        mine += [(job, state) for job, state in rest if _within(_parts(state["cwd"]), trees)]
    return mine


def _finished_jobs(ctx: GitContext, now: float | None = None) -> list[tuple[str, dict]]:
    try:
        return _of_this_repository(ctx, _candidates(time.time() if now is None else now))
    except Exception:  # noqa: BLE001 - a start must never fail for this
        return []


def finished(ctx: GitContext, now: float | None = None) -> list[str]:
    """The ids of this repository's background sessions `claude rm` may take now, in no order.
    Reads `<config dir>/jobs/*/state.json` and nothing else under it; ignores the cooldown."""
    return [job for job, _state in _finished_jobs(ctx, now)]


def _claude() -> str:
    """The CLI, found as `sessions.running` finds it; "" under the suite's guard."""
    if os.environ.get(sessions.NO_AGENTS_ENV):
        return ""
    return shutil.which("claude") or os.environ.get("CLAUDE_CODE_EXECPATH", "")


def remove(cli: str, job: str) -> tuple[bool, str]:
    """One plain `claude rm <id>`: (removed, what claude said). Never a forcing flag."""
    try:
        proc = subprocess.run([cli, "rm", job], stdin=subprocess.DEVNULL, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=RM_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return False, f"claude rm did not answer in {RM_TIMEOUT_SECONDS} s"
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    return proc.returncode == 0, f"{proc.stdout or ''}\n{proc.stderr or ''}".strip()


def _rm_lock() -> Path:
    from . import ci

    return ci.heavy_lock().with_name(RM_LOCK)


def remove_alone(cli: str, job: str) -> tuple[bool, str] | None:
    """`remove` once no other `claude rm` on this machine runs; None when the one before it held
    the machine's lock past `RM_LOCK_WAIT_SECONDS`, or there is no lock to be had."""
    try:
        with store.file_lock(_rm_lock(), timeout=RM_LOCK_WAIT_SECONDS):
            return remove(cli, job)
    except (store.LockTimeout, OSError):
        return None


def remove_each(jobs: list[str], root: str = "") -> None:
    """What the start's detached process runs: one `claude rm` after another, never two at once on
    the machine. Where the lock cannot be had, this one and the rest are given back to the next
    start of the repository at `root`, their cooldown unspent."""
    cli = _claude()
    for at, job in enumerate(jobs if cli else []):
        if remove_alone(cli, job) is None:
            if root:
                with contextlib.suppress(Exception):
                    _ask_again(resolve(root), jobs[at:])
            return


def _ask_again(ctx: GitContext, jobs: list[str]) -> None:
    """Forget that a start asked about `jobs`, under the record's lock: the next start asks."""
    path = store.tier_b(ctx, ASKED)
    with store.file_lock(path.with_suffix(".lock")):
        asked = store.read_json(path, default={})
        if isinstance(asked, dict):
            store.write_json(path, {job: at for job, at in asked.items() if job not in jobs})


# What `hand_off` runs, handed this library's own directory so it imports this copy of the plugin,
# and the repository it asks for, to give back what it could not ask.
_REMOVE = ("import sys; sys.path.insert(0, sys.argv[1]); "
           "from claude_bestpractice import background; background.remove_each(sys.argv[3:], sys.argv[2])")


def _not_asked_lately(ctx: GitContext, jobs: list[str]) -> list[str]:
    """The jobs no start asked about within the cooldown, written down as asked now under the
    record's lock: two starts at once hand a session off once. Older entries are dropped."""
    now = time.time()
    path = store.tier_b(ctx, ASKED)
    store.ensure_dir(path.parent)
    with store.file_lock(path.with_suffix(".lock")):
        asked = store.read_json(path, default={})
        asked = {job: at for job, at in (asked.items() if isinstance(asked, dict) else ())
                 if isinstance(at, (int, float)) and 0 <= now - at < COOLDOWN_SECONDS}
        due = [job for job in jobs if job not in asked]
        if due:
            store.write_json(path, {**asked, **{job: now for job in due}})
    return due


def hand_off(ctx: GitContext) -> None:
    """At a session start: hand the finished sessions not asked about within the cooldown to one
    process nobody waits on. Says nothing; the start's context carries none of it."""
    jobs = finished(ctx)
    due = _not_asked_lately(ctx, jobs) if jobs and _claude() else []
    if not due:
        return
    library = Path(__file__).resolve().parent.parent
    # Not the hook's stdout: a child holding Claude Code's pipe keeps the start waiting for it.
    flags = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
             | getattr(subprocess, "DETACHED_PROCESS", 0)) if hostos.windows() else 0
    try:
        subprocess.Popen([sys.executable, "-c", _REMOVE, str(library), str(ctx.worktree_root), *due],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True, creationflags=flags)
    except (OSError, ValueError):
        return


def sweep_lines(ctx: GitContext) -> list[str]:
    """`claude-bp sweep`: ask about every finished session now, whenever a start last asked, and
    say per session what went and what Claude Code kept, in its words."""
    jobs = _finished_jobs(ctx)
    if not jobs:
        return []
    cli = _claude()
    if not cli:
        return [f"left {len(jobs)} finished background session(s) in the list: no `claude` on "
                "PATH to run `claude rm` with"]
    lines = []
    for job, state in jobs:
        named = f"{job} ({state['name']})" if isinstance(state.get("name"), str) and state["name"] \
            else job
        went, said = remove_alone(cli, job) or (False, (
            f"another `claude rm` on this machine held it past {int(RM_LOCK_WAIT_SECONDS)} s; "
            "`claude-bp sweep` asks again"))
        why = " ".join(said.split()) or "claude rm refused"
        lines.append(f"removed the background session {named}" if went
                     else f"kept the background session {named}: {why}")
    return lines
