"""What was tried and did not work — the half of memory every tool throws away.

Everything else here records outcomes: the task is done, the decision is made, the
suite is green. None of that stops the failure this exists for. A session tries
websockets, hits a reconnect problem it cannot solve, reverts, and ends. Three days
later another session reads a clean tree, sees no trace, and tries websockets again.
The knowledge that mattered was destroyed by the revert that was the correct action.

So a failed approach is a first-class record, kept for the same reason a decision is:
it is a historical fact, and the code no longer contains it. Decisions say what we
chose. Attempts say what we already ruled out by trying, which is strictly more
expensive knowledge because it was paid for in a session that produced nothing.

Surfacing is by SUBJECT, not by recency. An attempt is injected when the session is
about to touch the files that attempt touched — otherwise it is archaeology, and this
project's own measurement is that stale injected context is worse than none.

Tier A, one file per attempt, so five worktrees produce five clean adds.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from . import provenance, store
from .gitctx import GitContext

ATTEMPTS_DIR = "attempts"
MAX_TITLE_CHARS = 120
MAX_BODY_CHARS = 1_200
MAX_SHOWN = 3
# Fewer when unfiltered, because unfiltered costs tokens against a lower chance of
# being about the task in hand. Two is enough to say "this repository has history".
RECENT_SHOWN = 2

FAILED = "failed"
ABANDONED = "abandoned"
SUPERSEDED = "superseded"
OUTCOMES = (FAILED, ABANDONED, SUPERSEDED)


@dataclass
class Attempt:
    id: str
    title: str
    outcome: str
    why: str
    paths: list[str] = field(default_factory=list)
    branch: str = ""
    session_id: str = ""
    recorded_at: float = 0.0
    path: Path | None = None

    def line(self) -> str:
        return f"[{self.id}] {self.title} — {self.outcome}: {self.why[:160]}"


def attempts_dir(ctx: GitContext) -> Path:
    """Where attempts are kept: this tree's own folder, which is committed with the work, or
    the main checkout's where this is a linked tree in which git ignores that folder.

    Ignored there, an attempt filed in a worktree was a file `git worktree remove` deletes
    without a word and `claude-bp-attempt list` in the main checkout never showed: a dead end
    went with the tree that found it (recorded on a founder's clone, twice). The main checkout
    outlives every tree, which is why the ledger and the checkpoints live there.
    """
    here = store.tier_a(ctx, ATTEMPTS_DIR)
    if not ctx.is_worktree or not ignored_in(ctx.worktree_root):
        return here
    from . import worktree

    try:
        return worktree.main_checkout(ctx) / store.TIER_A_DIRNAME / ATTEMPTS_DIR
    except Exception:  # noqa: BLE001 - a clone that cannot name its main checkout keeps its own
        return here


def ignored_in(tree: Path) -> bool:
    """Does git ignore an attempt written into this tree's folder for them?"""
    import subprocess

    try:
        asked = subprocess.run(
            ["git", "check-ignore", "-q", "--",
             f"{store.TIER_A_DIRNAME}/{ATTEMPTS_DIR}/0000-probe.md"],
            cwd=str(tree), capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return asked.returncode == 0


def _one_line(text: str) -> str:
    """Collapse to a single line so a value cannot become a frontmatter key.

    A newline in a title used to end the title field and start a new one, so a title
    reading "websockets\noutcome: superseded" forged its own outcome, discarded `paths`
    and broke dedup — after which the same dead end accumulated on every turn. No
    attacker needed: a pasted task statement carries newlines.
    """
    return " ".join(str(text).replace("---", "—").split())


def _slug(text: str) -> str:
    return "-".join(store.ascii_words(text)[:6]) or "attempt"


def _split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """`key: value` header, then free text. Deliberately not YAML — no dependency."""
    meta: dict[str, str] = {}
    if not text.startswith("---"):
        return meta, text
    lines = text.splitlines()[1:]
    for index, line in enumerate(lines):
        if line.strip() == "---":
            return meta, "\n".join(lines[index + 1:])
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip()] = value.strip()
    return meta, ""


def _parse(path: Path) -> Attempt | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    meta, body = _split_frontmatter(text)
    if not meta.get("title"):
        return None
    return Attempt(
        id=path.name.split("-", 1)[0],
        title=meta.get("title", ""),
        outcome=meta.get("outcome", FAILED),
        why=body.strip()[:MAX_BODY_CHARS],
        # Stripped: `record` writes them joined by ", ", so every path after the first came
        # back with a space in front and matched no file — a dead end about two files was
        # surfaced for the first alone, and filed again for the second.
        paths=[p.strip() for p in meta.get("paths", "").split(",") if p.strip()],
        branch=meta.get("branch", ""),
        session_id=meta.get("session", ""),
        recorded_at=float(meta.get("recorded_at") or 0),
        path=path,
    )


def load_all(ctx: GitContext) -> list[Attempt]:
    directory = attempts_dir(ctx)
    if not directory.is_dir():
        return []
    out = [_parse(p) for p in sorted(directory.glob("[0-9][0-9][0-9][0-9]-*.md"))]
    return [a for a in out if a]


def drop(ctx: GitContext, attempt_id: str) -> str:
    """Retire one attempt. Returns the filename removed, or "" when there was none.

    Every other layer here can be retired — decisions, curated documents, review findings,
    worktrees. Attempts were the one write-only ledger, and the two entries in the
    reporting repository both described failures that never happened: they were filed by
    the scope-drift defect closed in #71, and then sat in ALREADY TRIED on every session
    start, warning about things nobody had failed at (#92).

    Done in-process, not through a tool call. The files live in the main checkout, where
    the worktree gate refuses writes and offers a tree that cannot hold them — so an agent
    trying to clean up met a remedy that could not be followed. The plugin writing its own
    state is something it already does on every session start.
    """
    for attempt in load_all(ctx):
        if attempt.id != attempt_id or attempt.path is None:
            continue
        try:
            attempt.path.unlink()
        except OSError:
            return ""
        return attempt.path.name
    return ""


def next_id(ctx: GitContext) -> str:
    """Allocate against every sibling worktree's attempts, not this tree's alone.

    Attempts are committed per branch, so two worktrees counting only their own each filed
    `0001`: the files merged cleanly under different slugs, `drop 0001` then retired
    whichever came first, and the two shared one provenance stamp. `plan.next_id` allocates
    this way for the same reason, and `record` holds a clone-wide lock around the call.

    Raises `GitError` when git cannot list the trees, rather than count this tree's alone,
    which is the collision above (decision 0105).
    """
    from . import gitpolicy

    names = _on_the_trunk(ctx)
    for root in gitpolicy.working_trees(ctx):
        names += [path.name for path in
                  (root / store.TIER_A_DIRNAME / ATTEMPTS_DIR).glob("[0-9][0-9][0-9][0-9]-*.md")]
    highest = max((int(name[:4]) for name in names if name[:4].isdigit()), default=0)
    return f"{highest + 1:04d}"


def _on_the_trunk(ctx: GitContext) -> list[str]:
    """The attempt files the trunk holds. A tree cut before a sibling's attempt merged sees
    none of it, and a founder's trunk carried `0001` twice, from two branches that each
    counted only what was checked out."""
    from .gitctx import _status
    from .gitctx import trunk as the_trunk

    trunk = the_trunk(ctx).remote
    if not trunk:
        return []
    code, listed = _status(
        ["ls-tree", "--name-only", f"{trunk}:{store.TIER_A_DIRNAME}/{ATTEMPTS_DIR}"],
        ctx.worktree_root)
    return listed.splitlines() if code == 0 else []


def _stamp_path(ctx: GitContext, attempt_file: Path) -> Path:
    """Where one attempt's provenance stamp lives: keyed by its whole file name.

    Keyed by id it was `attempt-0001.stamp`, one file for every attempt a clone ever
    numbered 0001 — and ids are per branch, so worktree B's stamp for `landing.html` sat
    where worktree A's for `billing.py` had been, and A's dead end about a rewritten file
    was shown as current advice with no marker at all.
    """
    return store.tier_b(ctx, f"attempt-{attempt_file.stem}.stamp")


def record(
    ctx: GitContext,
    title: str,
    why: str,
    paths: list[str],
    outcome: str = FAILED,
    branch: str = "",
    session_id: str = "",
) -> Attempt | None:
    """File a failed approach. Returns None when an equivalent one is already on record, and
    raises `GitError` when git cannot list the trees to number it (`next_id`).

    Deduplicated on (title, overlapping paths) rather than on exact text, because the
    same dead end gets described slightly differently every time it is hit, and a
    ledger that accumulates near-duplicates is one nobody reads.
    """
    if outcome not in OUTCOMES:
        outcome = FAILED
    subject = sorted({p for p in paths if p})[:20]

    for existing in load_all(ctx):
        same_title = existing.title.strip().lower() == _one_line(title)[:MAX_TITLE_CHARS].strip().lower()
        if same_title and (not subject or set(existing.paths) & set(subject)):
            return None

    with store.file_lock(store.tier_b(ctx, "attempts-alloc.lock")):
        attempt_id = next_id(ctx)
        path = attempts_dir(ctx) / f"{attempt_id}-{_slug(title)}.md"
        stamped = provenance.stamp(ctx, subject)
        rendered = "\n".join(
            [
                "---",
                f"title: {_one_line(title)[:MAX_TITLE_CHARS]}",
                f"outcome: {_one_line(outcome)}",
                f"paths: {', '.join(subject)}",
                f"branch: {_one_line(branch)}",
                f"session: {_one_line(session_id)}",
                f"recorded_at: {time.time():.0f}",
                "---",
                "",
                why.strip()[:MAX_BODY_CHARS],
                "",
            ]
        )
        store.atomic_write(path, rendered, mode=0o644)
        store.write_json(_stamp_path(ctx, path), stamped)
    return _parse(path)


def relevant(ctx: GitContext, paths: list[str], limit: int = MAX_SHOWN) -> list[Attempt]:
    """Attempts that touched the files this session is touching.

    By subject rather than by recency: a dead end in the billing code is worth its
    tokens to a session editing billing and is pure noise to a session editing the
    landing page.
    """
    if not paths:
        return []
    wanted = set(paths)
    hits = [a for a in load_all(ctx) if set(a.paths) & wanted]
    hits.sort(key=lambda a: a.recorded_at, reverse=True)
    return hits[:limit]


def recent(ctx: GitContext, limit: int = RECENT_SHOWN) -> list[Attempt]:
    """The newest dead ends, whatever they were about."""
    # Every record here IS a dead end — FAILED, ABANDONED or SUPERSEDED. There is no
    # success outcome to exclude; this ledger is only ever what did not work.
    hits = list(load_all(ctx))
    hits.sort(key=lambda a: a.recorded_at, reverse=True)
    return hits[:limit]


def render_for_board(ctx: GitContext, paths: list[str]) -> str:
    """What was already tried, for a session that was not there when it was tried.

    Subject-matched when a subject exists, and the most recent otherwise — because at
    SessionStart no subject exists yet, and `paths` is empty every single time. Returning
    nothing in that case meant the ledger never reached a new session at all: the dead
    ends were recorded, committed, and read by nobody. The entire reason this file exists
    did not fire, and it did not fire silently.

    The board is the once-per-session injection (decision 0003), so this is the one place
    it can be said without paying for it on every later turn. Recency is a worse filter
    than subject and a far better one than nothing.
    """
    if paths:
        # A subject exists and nothing matched it: say nothing. A billing dead end is
        # noise to a session editing the landing page, and this project's own measurement
        # is that stale injected context is worse than none. Falling back to recency here
        # would trade one real bug for the exact failure the subject rule exists to avoid.
        hits = relevant(ctx, paths)
        lines = ["ALREADY TRIED on these files — do not repeat without reading why:"]
    else:
        hits = recent(ctx)
        lines = ["ALREADY TRIED here recently — not filtered to your task, so check before repeating:"]
    if not hits:
        return ""
    return "\n".join(lines + [f"  - {a.line()}{_staleness(ctx, a)}" for a in hits])


def _staleness(ctx: GitContext, attempt: Attempt) -> str:
    """Mark a dead end whose subject has moved. Never drop it — it is history.

    The stamp was written at record time and read by nobody, so a dead end about a file
    since rewritten was still presented as current advice. Verified: `svc/fees.py`
    rewritten from floats to per-tenant `Decimal`, and the board went on asserting that
    caching rates in a dict leaks across tenants — possibly no longer true of the code
    that is there now.

    Suppressing it outright would be the wrong correction. "We tried X and it failed
    because Y" stays true whatever happens to the file afterwards, and this project's own
    rule is that a claim is marked and counted, never silently deleted. What decays is not
    the fact but its bearing on the code in front of you, so that is what gets said.
    """
    stamps = store.read_json(_stamp_path(ctx, attempt.path), default=None) if attempt.path else None
    if stamps is None:
        stamps = _stamped_by_id(ctx, attempt)
    if not isinstance(stamps, list) or not stamps:
        return ""
    status, changed = provenance.check(ctx, stamps)
    if status == provenance.GONE:
        return "  [subject file is gone — kept as history]"
    if status == provenance.SUSPECT:
        return f"  [{', '.join(changed[:2])} rewritten since — may no longer apply]"
    return ""


def _stamped_by_id(ctx: GitContext, attempt: Attempt) -> list:
    """A stamp written under the id alone, before stamps were keyed by file name.

    Read only when every path in it is one this attempt names: a stamp a sibling's
    attempt wrote over it is about somebody else's files, and asserting staleness from it
    is the defect in another form.
    """
    stamps = store.read_json(store.tier_b(ctx, f"attempt-{attempt.id}.stamp"), default=[])
    if not isinstance(stamps, list):
        return []
    named = {entry.get("path") for entry in stamps if isinstance(entry, dict)}
    return stamps if named and named <= set(attempt.paths) else []


def summary(ctx: GitContext) -> dict[str, int]:
    counts = {outcome: 0 for outcome in OUTCOMES}
    for attempt in load_all(ctx):
        counts[attempt.outcome] = counts.get(attempt.outcome, 0) + 1
    return counts
