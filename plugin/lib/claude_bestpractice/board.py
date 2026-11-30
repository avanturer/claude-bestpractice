"""The session board — what the other sessions are doing, in ~800 tokens.

This is the one view no surveyed tool produces. The closest thing in the field
instructs the agent to run `git status` on a file and read someone else's committed
markdown; the only tool that built a presence protocol never reads its own heartbeat,
so dead agents are reported alive forever.

Selection rules, each one a correction of an observed failure:

* Scoped to THIS repository and branch. A well-known plugin keys memory per worktree
  path, so siblings are mutually invisible while unrelated projects share one store.
* Open items are age-gated. Injecting the previous session's "next steps" with no age
  check means session B is handed session A's plan verbatim, whether it is twenty
  minutes or eight months old.
* Hard character cap with the health footer written LAST and never truncated. A board
  that silently shrinks looks identical to a board with nothing to report.
"""

from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path
from typing import Any

from . import provenance, rulescope, sessions, store
from .gitctx import GitContext, known_branches
from .sessions import SessionRecord

# What a session start may put in front of the model, all of it: the board below and the lines
# `session-start` adds after it, in bytes, at the rate `rulescope.BYTES_PER_TOKEN` measured on
# mixed Russian and English (1,000 tokens). Injected once per session and after every compaction.
# The board alone had a character cap, and characters read Cyrillic as half its bytes, while the
# lines added after it had none: 8.2 KB, about 2,300 tokens, on the founder's product repository
# (#393). Decision 0115.
SESSION_START_BYTES = 3_550
# The board's own share, the rest going to `session-start`'s lines.
BOARD_BYTES = 2_600
# Kept free for the line that says what was left off, and where it is.
LEFT_OFF_LINE = 220
# The least the board is given when `session-start`'s own lines leave less: its alerts and its
# sessions block are what it is for.
BOARD_FLOOR = 1_200
NOTICES_FILE = "board-notices.json"

# An open item older than this is not context, it is archaeology.
OPEN_ITEM_MAX_AGE_SECONDS = 14 * 24 * 3600

OPEN_ITEMS_FILE = "open-items.jsonl"
MAX_OPEN_ITEMS = 5
# Past this size the log is rewritten as the items the board can still show. One clone's held
# 1,298 rows for 848 items, 27 of them ever closed and 773 about branches that were gone.
COMPACT_BYTES = 256 * 1024


def _age(seconds: float) -> str:
    if seconds < 90:
        return f"{int(seconds)}s ago"
    if seconds < 5400:
        return f"{int(seconds // 60)}m ago"
    if seconds < 172800:
        return f"{int(seconds // 3600)}h ago"
    return f"{int(seconds // 86400)}d ago"


def open_items(
    ctx: GitContext, branch: str | None = None, with_provenance: bool = True,
    limit: int | None = MAX_OPEN_ITEMS,
) -> list[dict[str, Any]]:
    """Recent, un-closed, age-gated items for this branch, tagged with provenance.

    Append-only log: a later record with the same id supersedes an earlier one, and a
    record marked closed removes it. Nothing is edited in place; past a size the log is
    rewritten as what it can still show, under the lock its writers append under.

    `limit` is how many the board shows, newest first; None is every one of them, for a
    caller that has to close items rather than show them.

    Age gating matters more than it looks. A widely-used memory plugin re-injects the
    previous session's "next steps" with no age check at all, so a session is handed a
    plan that may be eight months old — and under parallel sessions, handed another
    session's plan entirely.
    """
    now = time.time()
    # Asked of every branch only. A branch named is the caller's own, and is there.
    present = None if branch else known_branches(ctx)
    out = []
    for rec in _latest_by_id(ctx).values():
        if branch and rec.get("branch") and rec["branch"] != branch:
            continue
        if _showable(rec, now, present):
            out.append(rec)

    out.sort(key=_last_seen, reverse=True)
    if limit is not None:
        out = out[:limit]
    return provenance.annotate(ctx, out) if with_provenance else out


def _latest_by_id(ctx: GitContext) -> dict[str, dict[str, Any]]:
    return _latest(store.read_jsonl(store.tier_b(ctx, OPEN_ITEMS_FILE)))


def _latest(rows: list[Any]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for rec in rows:
        if isinstance(rec, dict) and rec.get("id"):
            latest[str(rec["id"])] = rec
    return latest


def _showable(rec: dict[str, Any], now: float, present: set[str] | None) -> bool:
    """Open, seen within `OPEN_ITEM_MAX_AGE_SECONDS`, and about a branch the clone still has.

    A finding about a branch that is gone was merged or abandoned with it. Shown, three in four
    of one clone's items were about such branches, and they took the board's five places from
    the ones about work in flight. `present` None is git not saying, which hides nothing.
    """
    if rec.get("closed") or now - _last_seen(rec) > OPEN_ITEM_MAX_AGE_SECONDS:
        return False
    return present is None or not rec.get("branch") or rec["branch"] in present


def compact_items(ctx: GitContext, past_bytes: int = 0) -> int:
    """Rewrite the log as the items it can still show, once it is larger than `past_bytes`.
    How many rows went."""
    def still_showable(rows: list[Any]) -> list[Any]:
        now, present = time.time(), known_branches(ctx)
        return [rec for rec in _latest(rows).values() if _showable(rec, now, present)]

    return store.compact_jsonl(store.tier_b(ctx, OPEN_ITEMS_FILE), still_showable, past_bytes)


def _append(ctx: GitContext, record: dict[str, Any]) -> None:
    store.append_jsonl(store.tier_b(ctx, OPEN_ITEMS_FILE), record, locked=True)
    compact_items(ctx, COMPACT_BYTES)


def _last_seen(rec: dict[str, Any]) -> float:
    """When this item was last asserted, not when it was first written.

    Age-gating on first sight retired a finding that is still being re-derived from the
    code every time it is reviewed, which is the opposite of what the gate is for.
    """
    return float(rec.get("last_seen_at") or rec.get("created_at") or 0)


def add_open_item(
    ctx: GitContext,
    item_id: str,
    text: str,
    branch: str,
    session_id: str,
    subject_paths: list[str] | None = None,
) -> None:
    """Record an item, stamped with the content hashes of what it describes.

    The stamp is what lets a later session tell a still-true item from one whose
    subject has been rewritten underneath it.

    Re-sighting an item that is already open counts it rather than filing it again. The
    caller's `item_id` carries a timestamp, so identical findings could never collide by
    construction: measured on a live repository, `open-items.jsonl` held 70 entries and 4
    distinct texts, one review finding stored 34 times. That is not untidiness — the
    board asserts each copy separately, each has to be retired separately when its
    subject moves, and the four rows that said something new were unfindable among the
    repeats.
    """
    now = time.time()
    paths = list(subject_paths or [])
    key = item_key(text, branch, paths)
    prior = _open_with_key(ctx, key)
    record = {
        "id": prior["id"] if prior else item_id,
        "key": key,
        "text": text[:280],
        "branch": branch,
        "session_id": session_id,
        "created_at": float(prior["created_at"]) if prior else now,
        "last_seen_at": now,
        "seen": int(prior.get("seen", 1)) + 1 if prior else 1,
        "closed": False,
        # Re-stamped on every sighting, not carried over. The claim was just re-derived
        # from what the files hold now, so pinning it to the content it was first seen
        # against would suppress a finding that is currently, demonstrably true.
        "subject_paths": provenance.stamp(ctx, paths),
    }
    _append(ctx, record)


def item_key(text: str, branch: str, paths: list[str]) -> str:
    """What makes two sightings the same item: the claim, where, and about what."""
    payload = "\x00".join([" ".join(text.split())[:280].lower(), branch, *sorted(paths)])
    return hashlib.sha256(payload.encode("utf-8", "replace")).hexdigest()[:16]


def _open_with_key(ctx: GitContext, key: str) -> dict[str, Any] | None:
    for rec in _latest_by_id(ctx).values():
        if rec.get("key") == key and not rec.get("closed") and rec.get("created_at"):
            return rec
    return None


def close_open_item(ctx: GitContext, item_id: str) -> None:
    _append(ctx, {"id": item_id, "closed": True, "created_at": time.time()})


def red_suite_line(ctx: GitContext) -> str:
    """A failing suite, carried into every session until it is green.

    Placed above everything else deliberately. A block only lasts the turn it fires in;
    this is the part that means a broken test is never quietly left behind.
    """
    from . import evidence

    line = evidence.red_line(ctx)
    return f"\n{line}\n" if line else ""


def health_line(ctx: GitContext, live_count: int, reaped: int) -> str:
    """Counts, sizes, provenance and the resolved repo key.

    Not one surveyed tool prints this, which is why a dead memory system looks exactly
    like a quiet one. It costs a single line, and it is the difference between "there
    is nothing to report" and "this stopped working three days ago".
    """
    root = store.tier_b(ctx)
    try:
        size = sum(f.stat().st_size for f in root.rglob("*") if f.is_file())
    except OSError:
        size = 0
    items = open_items(ctx)
    counts = provenance.summarize(items)
    stale = counts.get(provenance.SUSPECT, 0) + counts.get(provenance.GONE, 0)
    stale_note = f", {stale} stale (suppressed)" if stale else ""
    return (
        f"health: {live_count} live session(s), {reaped} reaped, "
        f"{counts.get(provenance.FRESH, 0)} open item(s){stale_note}, "
        f"state {size / 1024:.0f}KB at {root}"
    )


def _sessions_block(ctx: GitContext, others: list[SessionRecord], leases: dict,
                    now: float) -> list[str]:
    """Who else is live, what they hold, and what they are doing — each by the name
    `SendMessage` takes, so writing to the one that holds a file needs nothing else (#253)."""
    if not others:
        return ["OTHER LIVE SESSIONS: none. This session is alone on the repository."]

    # Facts, never an order: the block is fenced as data, and Claude Code's hooks reference warns
    # that injected text framed as a command trips the model's prompt-injection defences.
    # A lease holds in its own tree (`sessions.lease_key`, #163): the same file written in
    # another tree is a merge to come. "Refused to every other session" was believed, and
    # two trees' pull requests on one file were each taken as safe to merge.
    out = [f"OTHER LIVE SESSIONS ({len(others)}) — a file one holds is refused to a session in "
           "the same tree; written in another tree, it is a merge to come. SendMessage reaches "
           "each by the name its row starts with:"]
    for rec in sorted(others, key=lambda r: r.heartbeat_at, reverse=True):
        out.append(
            f"  - {sessions.label(rec)} on {rec.branch} "
            f"[{Path(rec.worktree).name}] active {_age(now - rec.heartbeat_at)}"
        )
        out.append(f"      touched: {', '.join(rec.last_touched[:3]) or 'nothing yet'}")
        held = leases.get(rec.session_id, [])
        if held:
            out.append(f"      holds: {', '.join(held[:5])}")
        task = doing(ctx, rec)
        if task:
            out.append(f"      task: {task[:120]}")
    return out


def roster(ctx: GitContext, harness_id: str) -> str:
    """What each other live session on this repository is doing, each by the name `SendMessage`
    takes. "" when no other is live.

    For the moment a session lists the agents it can message (decision 0050). The board names
    them once, at the session's start, so a session started later was a name with no work
    against it, and a session with something to say sent it to every agent it could list.
    Asked fresh here, names included, and only then: `claude agents --json` takes a third of a
    second, which a listing can afford and a tool call cannot (decision 0028).
    """
    from . import hookio, plan

    running = sessions.running()
    sessions.learn_names(ctx, running)
    others = [rec for rec in sessions.one_per_session(sessions.live_sessions(ctx, live=running))
              if not harness_id or hookio.harness_of(rec.session_id, rec.worktree) != harness_id]
    if not others:
        return ""
    cards = plan.load_all(ctx, plan.DOING)
    rows = [f"  - {rec.name or rec.session_id[:8]}: {doing(ctx, rec, cards)[:100] or 'no card yet'} "
            f"(branch {rec.branch}, tree {Path(rec.worktree).name})"
            for rec in sorted(others, key=lambda r: r.heartbeat_at, reverse=True)]
    return (f"What each session on {ctx.worktree_root.name} is doing, from claude-bestpractice's "
            "board. Send to the one whose work it is, by the name its row starts with:\n"
            + "\n".join(rows))


# How much of the board the founder's glance holds: the rows a pane shows, and the numbers a
# status line names before it says how many more there are.
GLANCE_SESSIONS = 12
GLANCE_PULL_REQUESTS = 6
GLANCE_NUMBERS = 3


def glance(ctx: GitContext, harness_id: str) -> dict[str, Any]:
    """What the founder sees beside the chat: `line`, one status line, and `rows`, a pane's.

    Drawn by the hooks module and never put in front of the model, so it costs no tokens, and it
    is read by the one person who decides what every session does next: who else is working on
    what, which pull requests wait for their word, whether the suite is red (decision 0076).
    Live by pid, as the reaper reads them, never by `claude agents --json`, which this would ask
    every minute of every session.
    """
    from . import evidence, hookio, plan, pullrequest

    others = [rec for rec in sessions.one_per_session(sessions.live_sessions(ctx))
              if not harness_id or hookio.harness_of(rec.session_id, rec.worktree) != harness_id]
    others.sort(key=lambda rec: rec.heartbeat_at, reverse=True)
    waiting = [row for row in pullrequest.outstanding(ctx) if not row.get("draft")]
    stands, red = evidence.red_glance(ctx)
    cards = plan.load_all(ctx, plan.DOING) if others else []
    return {"line": _glance_line(len(others), waiting, stands),
            "rows": _glance_rows(ctx, others, waiting, red, cards)}


def _glance_line(others: int, waiting: list[dict[str, Any]], red: bool) -> str:
    """The status line: the other sessions, the pull requests waiting on the founder, a red suite."""
    ready = [row for row in waiting if not row.get("blockers")]
    said = [f"{others} other session(s)" if others else "no other session"]
    if ready:
        named = ", ".join(_numbered(row) for row in ready[:GLANCE_NUMBERS])
        more = f" +{len(ready) - GLANCE_NUMBERS}" if len(ready) > GLANCE_NUMBERS else ""
        said.append(f"{named}{more} wait for your `+merge`")
    if len(waiting) > len(ready):
        said.append(f"{len(waiting) - len(ready)} pull request(s) blocked")
    if red:
        said.append("suite red")
    return f"bestpractice · {' · '.join(said)}"


def _glance_rows(ctx: GitContext, others: list[SessionRecord], waiting: list[dict[str, Any]],
                 red: str, cards: list[Any]) -> list[str]:
    """The pane: a row per session with its card and branch, per pull request, and the red suite."""
    rows = [f"{rec.name or rec.session_id[:8]}: {doing(ctx, rec, cards)[:80] or 'no card yet'} · {rec.branch}"
            for rec in others[:GLANCE_SESSIONS]]
    rows += [f"{_numbered(row)} on {row.get('branch', '')}: "
             + (f"blocked by {str(row['blockers'][0])[:80]}" if row.get("blockers") else "ready to merge")
             for row in waiting[:GLANCE_PULL_REQUESTS]]
    if red:
        rows.append(f"suite: {red[:200]}")
    return rows


def _numbered(row: dict[str, Any]) -> str:
    """A pull request as the founder names it: `#<number>`, or its branch before it has one."""
    return f"#{row['number']}" if row.get("number") else str(row.get("branch") or "?")


def doing(ctx: GitContext, rec: SessionRecord, cards: list[Any] | None = None) -> str:
    """What a session is doing: the card it holds, or what it was last told when it holds
    none. The last message alone was the answer, typos and all, while the session's own card
    said what it had actually taken on (#253). `cards`, the ledger's `doing` loaded once by a
    reader that asks of every session."""
    from . import plan

    held = plan.held_by(ctx, rec.session_id, cards)
    return f"{held[0].id} {held[0].title}" if held else rec.task_statement


def _alerts(ctx: GitContext) -> list[str]:
    """State that must be seen before anything else, or it gets made worse.

    A Stop block lasts exactly the turn it fires in; these are committed or on-disk, so
    they follow the branch into every worktree and every future session. And an
    unfinished merge leaves a tree that reads as normal while half of it is conflict
    markers — a session that is not told will commit them.
    """
    from . import delivery, pullrequest, upgrade, worktree

    return [
        line for line in (
            red_suite_line(ctx).strip(),
            delivery.merge_state(ctx).render(),
            # A tree whose DATABASE_URL names a database nothing created. Every command in
            # it fails the same way, and the failure reads as a broken project rather than
            # a setup step (#167). Empty in every tree whose database is there, and in
            # every repository this plugin could not ask about.
            worktree.missing_database_line(ctx),
            # A worktree pointing at a database another tree of this clone also names.
            # Nothing fails loudly there: the suite fails intermittently, for whatever the
            # neighbours are doing, and the verdict reads as a broken branch (#182). Empty
            # in the main checkout, which is where the shared database belongs, and in
            # every tree whose database is its own.
            worktree.unisolated_database_line(ctx),
            # A pull request nobody comes back to is the one piece of state that looks
            # finished from inside the session that made it. It follows the repository,
            # not the session, so every later session is told until it is merged or closed.
            pullrequest.line(ctx),
            # A released version cannot be withdrawn, so the only place a known-bad one
            # can be named is inside the copy that is running. Empty for every version
            # that is not on the list, which is nearly all of them.
            upgrade.known_bad(),
        ) if line
    ]


def _siblings(ctx: GitContext, me: SessionRecord, others: list[SessionRecord]) -> list[SessionRecord]:
    """The live sessions that are not this one under any id it has had.

    Listed as another session, its own id in the main checkout told a session that had moved
    into its own tree that a sibling was on its task, holding its files (`sessions.identities`).
    Dropped where the board is written and nowhere earlier: the caller's list is also the live
    set the tree sweep reads, and a tree whose session is missing from it is swept as nobody's.
    """
    mine = sessions.identities(ctx, me.session_id)
    return [rec for rec in others if rec.session_id not in mine]


def this_chats_agents(ctx: GitContext, me: SessionRecord,
                      records: list[SessionRecord]) -> list[SessionRecord]:
    """The records of `me`'s chat standing in a tree this plugin made for it, other than the one
    `me` stands in: its agents', sent off with `isolation: "worktree"` (decision 0129).

    Told apart by the harness id they share with the chat and the registry of trees made for it,
    never by the pid: where no pid names the CLI they were listed as other live sessions, under
    the chat's own name, and `claude-bp status` gave each a row of its own.
    """
    from . import hookio, worktree

    trees = worktree.made_for(ctx, hookio.harness_of(me.session_id, me.worktree))
    trees.discard(Path(me.worktree).resolve())
    return [rec for rec in records
            if sessions.same_chat(me, rec) and Path(rec.worktree).resolve() in trees]


def agents_line(agents: list[SessionRecord]) -> list[str]:
    """The trees of this chat's agents, said as theirs, or nothing where it has none live."""
    trees = sorted({Path(rec.worktree).name for rec in agents})
    if not trees:
        return []
    return [f"THIS CHAT'S AGENTS ({len(trees)}), not other sessions, each in a tree made for "
            f"this chat and merging back here: {', '.join(trees)}"]


def render(
    ctx: GitContext,
    me: SessionRecord,
    others: list[SessionRecord],
    reaped: int,
    leases: dict[str, list[str]] | None = None,
    budget: int = BOARD_BYTES,
) -> str:
    """Build the board, health footer last and guaranteed present, in `budget` bytes.

    Over it, whole parts go, least needed first: what was tried here (unfiltered at a start,
    where no subject exists yet), then the open items, then the plan. A line says which went and
    where each is read in full. Only then is the rest cut, at a line.
    """
    leases = leases or {}
    agents = this_chats_agents(ctx, me, others)
    others = sessions.one_per_session([rec for rec in _siblings(ctx, me, others)
                                       if rec not in agents])
    now = time.time()
    head = [f"repo {ctx.worktree_root.name} | branch {me.branch} | baseline {me.baseline_commit[:12] or 'unborn'}",
            *_alerts(ctx), *_held_lines(ctx, me)]
    parts: dict[str, list[str]] = {}

    # Before anything else this session might redo: dead ends on the files it is about
    # to touch. Keyed on subject, so a billing dead end never reaches a landing-page turn.
    from . import attempts

    tried = attempts.render_for_board(ctx, me.last_touched + me.task_paths)
    if tried:
        parts["tried"] = ["", tried]

    parts["sessions"] = ["", *_sessions_block(ctx, others, leases, now), *agents_line(agents)]

    # Suppressed, not deleted. A claim whose subject was rewritten underneath it is
    # usually still mostly right, and stale context is measurably worse than none —
    # so it stops being asserted, and the count in the health line says it exists.
    items = _items_part(ctx, me.branch, now)
    if items:
        parts["items"] = items

    from . import plan

    ledger = plan.render_for_board(ctx)
    if ledger:
        parts["ledger"] = ["", ledger]

    return _fitted(head, parts, health_line(ctx, len(others) + 1, reaped), budget)


# This session's own cards the head names, and how much of what finishes each.
HELD_SHOWN = 2
HELD_DONE_WHEN_CHARS = 160


def _held_lines(ctx: GitContext, me: SessionRecord) -> list[str]:
    """The cards this session holds, each with what finishes it (#432).

    The plan part names a card by id and title and is the first to go for room, so a session
    resumed or restarted on its card was never told the condition it had agreed on, and a card
    filed with `--done-when` and no body came back as `(no detail)` in the restore. The body
    stays in the ledger (`claude-bp-plan show`): it is the long half, and the restore carries it.
    """
    from . import plan

    lines = []
    for task in plan.held_by(ctx, me.session_id)[:HELD_SHOWN]:
        condition = " ".join(task.done_when.split())
        if len(condition) > HELD_DONE_WHEN_CHARS:
            condition = condition[:HELD_DONE_WHEN_CHARS] + f" […`claude-bp-plan show {task.id}`]"
        lines.append(f"this session holds {task.id} {task.title[:80]}"
                     + (f"; done when: {condition}" if condition else ""))
    return lines


def _items_part(ctx: GitContext, branch: str, now: float) -> list[str]:
    """The board's OPEN ITEMS lines for `branch`, or none."""
    items = [i for i in open_items(ctx, branch=branch) if i.get("provenance") == provenance.FRESH]
    if not items:
        return []
    lines = ["", "OPEN ITEMS on this branch:"]
    for item in items:
        # The repeat count replaces the repeats. It is also the more useful signal:
        # a finding re-derived thirty times is one that thirty reviews agreed on.
        seen = int(item.get("seen", 1))
        again = f" (seen {seen}×, first {_age(now - float(item.get('created_at', now)))})" if seen > 1 else ""
        lines.append(f"  - [{item['id'][:8]}] {item.get('text', '')[:160]}{again}")
    return lines


def _fitted(head: list[str], parts: dict[str, list[str]], footer: str, budget: int) -> str:
    """The board in `budget` bytes, footer last: whole parts dropped in `_DROPPED_FIRST`'s order
    and named, then the rest cut at a line."""
    room = budget - size(footer) - 2
    left: list[str] = []
    for part in _DROPPED_FIRST:
        if size(_joined(head, parts)) <= room:
            break
        if parts.pop(part, None):
            left.append(_LEFT_OFF[part])
    if left:
        head = [*head, f"left off for room: {'; '.join(left)}"]
    body = _joined(head, parts)
    if size(body) > room:
        body = cut(body, room - 24) + "\n<elided reason=\"budget\" />"
    return f"{body}\n\n{footer}"


# The parts of the board that go when it is over its budget, in this order, and where each is
# read whole. The sessions and the alerts are what the board is for, and never go.
_DROPPED_FIRST = ("tried", "items", "ledger")
_LEFT_OFF = {"tried": "what was tried here (`claude-bp-attempt list`)",
             "items": "this branch's open items (`claude-bp status`)",
             "ledger": "the plan (`claude-bp-plan list`)"}


def _joined(head: list[str], parts: dict[str, list[str]]) -> str:
    return "\n".join([*head, *[line for part in ("tried", "sessions", "items", "ledger")
                               for line in parts.get(part, [])]])


def size(text: str) -> int:
    """Bytes, which is what a token is measured from (`rulescope.BYTES_PER_TOKEN`)."""
    return len(text.encode("utf-8"))


def cut(text: str, limit: int) -> str:
    """`text` at its last whole line inside `limit` bytes, a character never split."""
    shortened = text.encode("utf-8")[:max(limit, 0)].decode("utf-8", errors="ignore")
    return shortened.rsplit("\n", 1)[0] if "\n" in shortened else shortened


def _notice_key(note: str) -> str:
    """A notice by what it is about, not what it counts: its words before the first colon,
    numbers taken out, so `AUTO MODE REFUSED 20 call(s)` is one notice at 20 and at 21."""
    words = note.strip().split(":", 1)[0][:60]
    return re.sub(r"\d+", "#", words)


def fit_notices(ctx: GitContext, notices: list[str], room: int, now: float | None = None) -> str:
    """As many of `notices` as fit in `room` bytes, the ones shown longest ago first, a notice
    never shown before them all; the rest are kept for `claude-bp status` and named by count.

    These are `session-start`'s lines about the repository's housekeeping (trees nobody is in,
    branches nobody comes back to, what auto mode refused, the instruction layer's cost): true
    at every start, and each acted on at one. All of them at every start were most of the 8.2 KB
    (#393); in turn, each still reaches a session within a few starts. Decision 0115.
    """
    now = time.time() if now is None else now
    said = [note for note in notices if note.strip()]
    with store.guarded_json(store.tier_b(ctx, NOTICES_FILE), default={}) as box:
        state = box[0] if isinstance(box[0], dict) else {}
        held = state.get("shown")
        shown: dict = held if isinstance(held, dict) else {}
        kept = _chosen(said, shown, room)
        shown = _remembered(said, shown, kept, now)
        left = [said[index].strip() for index in range(len(said)) if index not in kept]
        state.update(shown=shown, left=left, at=now)
        box[0] = state
    out = "".join(said[index] for index in sorted(kept))
    if left:
        out += (f"\n{len(left)} more notice(s), ~{rulescope.tokens(sum(map(size, left))):,} tokens, "
                "left off this start for room: `claude-bp status` prints them, and the next start "
                "shows the ones held back longest.")
    return out


def _chosen(said: list[str], shown: dict, room: int) -> list[int]:
    """The indexes of `said` that fit in `room`, shown longest ago first; room for the line
    naming the rest is kept while anything would be left."""
    order = sorted(range(len(said)), key=lambda index: float(shown.get(_notice_key(said[index]), 0)))
    total = sum(map(size, said))
    kept: list[int] = []
    used = 0
    for index in order:
        reserve = 0 if total - used - size(said[index]) <= 0 else LEFT_OFF_LINE
        if used + size(said[index]) + reserve <= room:
            kept.append(index)
            used += size(said[index])
    return kept


def _remembered(said: list[str], shown: dict, kept: list[int], now: float) -> dict:
    """When each notice said now was last shown, the ones in `kept` at `now`. Only these are
    remembered: one that stopped holding drops out, so the file stays as long as the list of
    things a start can say, and a notice that comes back is new again."""
    keys = {_notice_key(note) for note in said}
    out = {key: stamp for key, stamp in shown.items() if key in keys}
    out.update({_notice_key(said[index]): now for index in kept})
    return out


# What only the founder can settle here, said once (#427). A repository with no knowledge layer,
# or one whose Tier A git cannot see, heard both at every start, in turn with the housekeeping:
# to sessions that can answer neither what the product is nor an exclude rule they did not write.
FOUNDERS_TODO = "FOR THE FOUNDER — only they can settle these; tell them once, then go on"


def founders_todo(ctx: GitContext) -> dict[str, str]:
    """What only the founder can resolve in this repository, by what each is about. Empty in
    the steady state, which is every repository past its first starts."""
    todo = {"knowledge": _no_layer(ctx), "hidden": _hidden(ctx)}
    return {key: note for key, note in todo.items() if note}


def _no_layer(ctx: GitContext) -> str:
    """The layer is absent, not merely in another shape: `claude-bp init` leaves placeholders
    only the founder can fill (decision 0007)."""
    from . import onboard

    if onboard.shape(ctx) != onboard.NONE:
        return ""
    return ("no knowledge layer here yet: run `claude-bp init`, then ASK THE FOUNDER for the "
            "placeholders it leaves — what this is, who it is for, its non-goals. Those cannot "
            "be derived from code and must not be invented.")


def _hidden(ctx: GitContext) -> str:
    """Git cannot see the layer this plugin calls committed (#66).

    Undetectable from inside the plugin otherwise: every command asks the filesystem, which is
    fine, and only git disagrees. The COUNT, because "eleven records die with this clone" is a
    decision; measured from what git tracks, so a file committed before the rule is not lost.
    """
    where = store.hidden_from_git(ctx)
    if not where:
        return ""
    lost = store.ignored_tier_a(ctx)
    cost = f"{len(lost)} record(s) not in git" if lost else "nothing lost yet"
    return (
        f"GIT CANNOT SEE `{store.TIER_A_DIRNAME}/` — hidden by {where}; {cost}. The config the "
        "gates read, the stage ratchet and the attempts a later session must not blindly redo "
        f"are being written where nothing will ever commit them. Fix the rule in "
        f"{where.split(':', 1)[0]}; the plugin does not edit it, because it did not write it. "
        "(The task ledger is deliberately out of git and is not counted here — its files live "
        "in the main checkout and outlive every worktree.)"
    )


def founders_todo_line(ctx: GitContext) -> str:
    """The founder's to-do, at the first start that has it and again only at one where what an
    item says changed, with only the items that changed. "" otherwise."""
    todo = founders_todo(ctx)
    fresh = said_once(ctx, todo)
    if not fresh:
        return ""
    return (f"\n{FOUNDERS_TODO} (said once; `claude-bp status` lists it until done):"
            + "".join(f"\n- {todo[key]}" for key in fresh))


def said_once(ctx: GitContext, notes: dict[str, str]) -> list[str]:
    """The keys of `notes` not said before in these words, remembered as said now.

    Remembered by a fingerprint of the words, numbers taken out as `_notice_key` takes them,
    so a count moving is not news and a different rule or a new item is. A key no longer
    holding is forgotten, so an item that comes back after it was settled is said again.
    """
    marks = {key: _fingerprint(note) for key, note in notes.items() if note.strip()}
    with store.guarded_json(store.tier_b(ctx, NOTICES_FILE), default={}) as box:
        state = box[0] if isinstance(box[0], dict) else {}
        held = state.get("once")
        once = held if isinstance(held, dict) else {}
        fresh = [key for key, mark in marks.items() if once.get(key) != mark]
        state["once"] = marks
        box[0] = state
    return fresh


def _fingerprint(note: str) -> str:
    return hashlib.sha1(re.sub(r"\d+", "#", note.strip()).encode("utf-8")).hexdigest()[:16]


def notices_left_off(ctx: GitContext) -> list[str]:
    """The notices the last session start here left off the board, for `claude-bp status`."""
    state = store.read_json(store.tier_b(ctx, NOTICES_FILE), default={})
    left = state.get("left") if isinstance(state, dict) else None
    return [str(note) for note in left] if isinstance(left, list) else []


DISMISSED = "review-dismissed.json"


def dismiss(ctx: GitContext, detector: str, path: str) -> None:
    """Record that the founder judged this finding false, for good.

    TIER A, so the judgement is committed and travels with the repository. It is about the
    code, not about one clone, and re-deciding it in every worktree is how a decision
    becomes noise.

    Keyed on detector and path rather than on the item id. A review writes a new id every
    run, so closing an item retires it until the next review and no further — which is why
    two false findings blocked a merge permanently with nothing to fix (#75).
    """
    from . import store

    current = store.read_json(store.tier_a(ctx, DISMISSED), default={}) or {}
    entries = set(current.get("findings") or [])
    entries.add(f"{detector}:{path}")
    store.write_json(store.tier_a(ctx, DISMISSED), {"findings": sorted(entries)}, mode=0o644)


def dismissed(ctx: GitContext) -> set[str]:
    """`detector:path` pairs the founder has ruled out."""
    from . import store

    current = store.read_json(store.tier_a(ctx, DISMISSED), default={}) or {}
    return {str(entry) for entry in (current.get("findings") or [])}
