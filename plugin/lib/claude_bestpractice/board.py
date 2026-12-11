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
import shlex
import time
from pathlib import Path
from typing import Any

from . import hostos, provenance, rulescope, sessions, store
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
        size = sum(f.stat().st_size for f in root.rglob("*") if hostos.is_file(f))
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
                    now: float, lite: bool = False) -> list[str]:
    """Who else is live, what they hold, and what they are doing — each by the name
    `SendMessage` takes, so writing to the one that holds a file needs nothing else (#253)."""
    if not others:
        return ["OTHER LIVE SESSIONS: none. This session is alone on the repository."]

    # Facts, never an order: the block is fenced as data, and Claude Code's hooks reference warns
    # that injected text framed as a command trips the model's prompt-injection defences.
    # A lease holds in its own tree (`sessions.lease_key`, #163): the same file written in
    # another tree is a merge to come. "Refused to every other session" was believed, and
    # two trees' pull requests on one file were each taken as safe to merge.
    # Under lite no file is held, so nothing is said of one (decision 0197).
    held_rule = "" if lite else (" a file one holds is refused to a session in the same tree; "
                                 "written in another tree, it is a merge to come.")
    out = [f"OTHER LIVE SESSIONS ({len(others)}) —{held_rule} SendMessage reaches each by the "
           "name its row starts with:"]
    for rec in sorted(others, key=lambda r: r.heartbeat_at, reverse=True):
        out.append(
            f"  - {sessions.label(rec)} on {rec.branch} "
            f"[{Path(rec.worktree).name}] active {_age(now - rec.heartbeat_at)}"
        )
        out.append(f"      touched: {', '.join(rec.last_touched[:3]) or 'nothing yet'}")
        held = leases.get(rec.session_id, [])
        if held:
            out.append(f"      holds: {', '.join(held[:5])}")
        task = doing(ctx, rec, lite=lite)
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
    from . import plan

    running = sessions.running()
    sessions.learn_names(ctx, running)
    live = sessions.live_sessions(ctx)
    others = sessions.one_per_session(_not_this_session(ctx, live, _chat_ids(ctx, live, harness_id)))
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
    from . import evidence, plan, pullrequest

    live = sessions.live_sessions(ctx)
    others = sessions.one_per_session(_not_this_session(ctx, live, _chat_ids(ctx, live, harness_id)))
    others.sort(key=lambda rec: rec.heartbeat_at, reverse=True)
    waiting = [row for row in pullrequest.outstanding(ctx) if not row.get("draft")]
    folded = pullrequest.superseded(ctx, waiting)
    stands, red = evidence.red_glance(ctx)
    cards = plan.load_all(ctx, plan.DOING) if others else []
    return {"line": _glance_line(len(others), waiting, stands, folded),
            "rows": _glance_rows(ctx, others, waiting, red, cards, folded)}


def _glance_line(others: int, waiting: list[dict[str, Any]], red: bool,
                 folded: dict[str, dict[str, Any]] | None = None) -> str:
    """The status line: the other sessions, the pull requests waiting on the founder, a red suite.
    One another open pull request carries (`folded`, `pullrequest.superseded`) waits for no word:
    it is counted as superseded, to be closed (#501)."""
    said = [f"{others} other session(s)" if others else "no other session"]
    said += _waiting_parts(waiting, folded or {})
    if red:
        said.append("suite red")
    return f"bestpractice · {' · '.join(said)}"


def _waiting_parts(waiting: list[dict[str, Any]], folded: dict[str, dict[str, Any]]) -> list[str]:
    """The status line's parts about pull requests: those that wait for the founder's word, those
    blocked, those superseded."""
    live = [row for row in waiting if row.get("branch") not in folded]
    ready = [row for row in live if not row.get("blockers")]
    said = []
    if ready:
        named = ", ".join(_numbered(row) for row in ready[:GLANCE_NUMBERS])
        more = f" +{len(ready) - GLANCE_NUMBERS}" if len(ready) > GLANCE_NUMBERS else ""
        said.append(f"{named}{more} wait for your `+merge`")
    if len(live) > len(ready):
        said.append(f"{len(live) - len(ready)} pull request(s) blocked")
    if len(waiting) > len(live):
        said.append(f"{len(waiting) - len(live)} superseded, to close")
    return said


def _glance_rows(ctx: GitContext, others: list[SessionRecord], waiting: list[dict[str, Any]],
                 red: str, cards: list[Any], folded: dict[str, dict[str, Any]] | None = None) -> list[str]:
    """The pane: a row per session with its card and branch, per pull request, and the red suite."""
    rows = [f"{rec.name or rec.session_id[:8]}: {doing(ctx, rec, cards)[:80] or 'no card yet'} · {rec.branch}"
            for rec in others[:GLANCE_SESSIONS]]
    rows += [f"{_numbered(row)} on {row.get('branch', '')}: " + _glance_state(row, folded or {})
             for row in waiting[:GLANCE_PULL_REQUESTS]]
    if red:
        rows.append(f"suite: {red[:200]}")
    return rows


def _glance_state(row: dict[str, Any], folded: dict[str, dict[str, Any]]) -> str:
    """A pull request's state in the pane: superseded, blocked or ready to merge."""
    from . import pullrequest

    if row.get("branch") in folded:
        return pullrequest.superseded_state(row, folded[str(row["branch"])])
    return f"blocked by {str(row['blockers'][0])[:80]}" if row.get("blockers") else "ready to merge"


def _numbered(row: dict[str, Any]) -> str:
    """A pull request as the founder names it: `#<number>`, or its branch before it has one."""
    return f"#{row['number']}" if row.get("number") else str(row.get("branch") or "?")


def doing(ctx: GitContext, rec: SessionRecord, cards: list[Any] | None = None,
          lite: bool = False) -> str:
    """What a session is doing: the card it holds, or what it was last told when it holds
    none. The last message alone was the answer, typos and all, while the session's own card
    said what it had actually taken on (#253). `cards`, the ledger's `doing` loaded once by a
    reader that asks of every session. Under lite, which keeps no cards, what it was told."""
    from . import plan

    from .founder import words_of

    held = [] if lite else plan.held_by(ctx, rec.session_id, cards)
    return f"{held[0].id} {plan.shorten(held[0].title, plan.MAX_TITLE_CHARS)}" if held \
        else words_of(rec.task_statement)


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
    return _not_this_session(ctx, others, [me.session_id])


def _not_this_session(ctx: GitContext, records: list[SessionRecord],
                      session_ids: list[str]) -> list[SessionRecord]:
    """`records` less every id the session behind `session_ids` has been registered under.

    The one listing `render`, `roster` and `glance` share. With `its_past`: after `/resume`
    the CLI wrote its startup record under a new harness id and its resume record under the old
    one, one pid and one start time, and every listing named the chat's own earlier conversation
    as another live session; `roster` and `glance`, filtering by harness id, did too. A
    `claude -p` the chat started is its own process, and stays listed. Its past's cards are still
    not this conversation's: that is the ledger's question, not this one (decision 0028).
    """
    mine: set[str] = set()
    for one in session_ids:
        mine |= sessions.identities(ctx, one, its_past=True)
    return [rec for rec in records if rec.session_id not in mine]


def _chat_ids(ctx: GitContext, records: list[SessionRecord], harness_id: str) -> list[str]:
    """The ids `harness_id` names the asking session by: its record in this tree, or, where it
    wrote none here (lite writes none on a call), every record of the harness id."""
    from . import hookio

    if not harness_id:
        return []
    here = hookio.compose_session_id(harness_id, str(ctx.worktree_root))
    if sessions.get(ctx, here) is not None:
        return [here]
    return [rec.session_id for rec in records
            if hookio.harness_of(rec.session_id, rec.worktree) == harness_id]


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
    trees.discard(hostos.resolve(Path(me.worktree)))
    return [rec for rec in records
            if sessions.same_chat(me, rec) and hostos.resolve(Path(rec.worktree)) in trees]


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
    lite: bool = False,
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
    # Under lite no card is named, the ones left from full included (decision 0197).
    head = [f"repo {ctx.worktree_root.name} | branch {me.branch} | baseline {me.baseline_commit[:12] or 'unborn'}",
            *_alerts(ctx), *([] if lite else _held_lines(ctx, me))]
    parts: dict[str, list[str]] = {}

    # Before anything else this session might redo: dead ends on the files it is about
    # to touch. Keyed on subject, so a billing dead end never reaches a landing-page turn.
    from . import attempts

    # Not under lite, which reads no dead ends at a start (decision 0197).
    tried = "" if lite else attempts.render_for_board(ctx, me.last_touched + me.task_paths)
    if tried:
        parts["tried"] = ["", tried]

    parts["sessions"] = ["", *_sessions_block(ctx, others, leases, now, lite), *agents_line(agents)]

    # Suppressed, not deleted. A claim whose subject was rewritten underneath it is
    # usually still mostly right, and stale context is measurably worse than none —
    # so it stops being asserted, and the count in the health line says it exists.
    items = _items_part(ctx, me.branch, now)
    if items:
        parts["items"] = items

    from . import plan

    ledger = "" if lite else plan.render_for_board(ctx)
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
        condition = plan.shorten(task.done_when, HELD_DONE_WHEN_CHARS)
        if condition != " ".join(task.done_when.split()):
            condition += f" [whole: `claude-bp-plan show {task.id}`]"
        lines.append(f"this session holds {task.id} {plan.shorten(task.title, 80)}"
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


def keep_for_status(ctx: GitContext, notices: list[str], now: float | None = None) -> None:
    """The start's housekeeping, kept for `claude-bp status` and never injected (card 0101).

    Trees nobody is in, branches nobody comes back to, what an upgrade repaired, the instruction
    layer's cost: true at every start, and none of it changes what the session does now. Injected,
    in turns or whole, it was 2-2.5k tokens at each start and compaction, and it pulled the model
    toward tidying instead of the work it was started for. The founder reads them where he looks.
    """
    said = [note.strip() for note in notices if note.strip()]
    with store.guarded_json(store.tier_b(ctx, NOTICES_FILE), default={}) as box:
        state = box[0] if isinstance(box[0], dict) else {}
        state.pop("shown", None)
        state.update(left=said, at=time.time() if now is None else now)
        box[0] = state


# What only the founder can settle here, said once per clone at the first start that has it (#427):
# a repository with no knowledge layer, or one whose Tier A git cannot see, heard both at every
# start, to sessions that can answer neither what the product is nor an exclude rule they did not
# write. Kept at the start when the rest of its housekeeping left it (card 0101): a record git
# cannot see is lost work, and the founder does not run `claude-bp status` (#464 review).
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
    command = unhide_command(ctx)
    # The command itself where the rule is in this clone's own exclude file (card 0131): told only
    # to "fix the rule", a session composed `cp … exclude.bak && sed …` and was refused by the
    # gates twice over.
    fix = (f"Remove that one line, from this tree or any other, with: {command} (the file as it was "
           "is kept beside it as exclude.bak)" if command else
           f"Fix the rule in {where.split(':', 1)[0]}")
    return (
        f"GIT CANNOT SEE `{store.TIER_A_DIRNAME}/` — hidden by {where}; {cost}. The config the "
        "gates read and the attempts a later session must not blindly redo "
        f"are being written where nothing will ever commit them. {fix}; the plugin does not "
        "edit it, because it did not write it. "
        "(The task ledger is deliberately out of git and is not counted here — its files live "
        "in the main checkout and outlive every worktree.)"
    )


# `<source>:<line>:<pattern>`, as `git check-ignore -v` names a rule. The source is lazy, so a
# pattern holding `:12:` stays the pattern.
_RULE_AT = re.compile(r"^(?P<source>.+?):(?P<line>\d+):(?P<pattern>.*)$")

# What a basic regular expression reads as other than itself, and the delimiter.
_SED_SPECIAL = re.compile(r"([\\/.*\[\]^$])")


def unhide_command(ctx: GitContext) -> str:
    """The one shell line that removes the rule hiding Tier A from this clone's
    `.git/info/exclude`, or "" where git sees Tier A, where the rule hides `.claude/` as a whole
    (`store.claude_kept_out`), or where it is in some other file (a tracked `.gitignore`, a global
    excludes file), which is not this clone's alone to change.

    Only the line git names as deciding goes; every other line stays as it was. By its text, not
    its number, so a line added above it between the start that said this and the run deletes
    nothing else. `sed -i.bak` because GNU sed (Linux, Git Bash) and BSD sed (macOS) both read it;
    the file by its absolute path and no `cd`, so the same line runs from the main checkout and
    from every worktree, and a `cd` into the main checkout is refused from a tree (decision 0167).
    """
    found = _RULE_AT.match(store.hidden_from_git(ctx))
    if not found:
        return ""
    exclude = ctx.common_dir / "info" / "exclude"
    source = Path(found["source"])
    try:
        if hostos.resolve(source if source.is_absolute() else ctx.worktree_root / source) \
                != hostos.resolve(exclude):
            return ""
        lines = exclude.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return ""
    at, pattern = int(found["line"]), found["pattern"]
    # Git drops the trailing blanks of a rule, and a file edited on Windows ends its lines in \r.
    if not pattern or not 0 < at <= len(lines) or lines[at - 1].rstrip() != pattern:
        return ""
    regex = _SED_SPECIAL.sub(r"\\\1", pattern)
    return (f"sed -i.bak -e {shlex.quote(f'/^{regex}[[:space:]]*$/d')} "
            f"{shlex.quote(hostos.resolve(exclude).as_posix())}")


def founders_todo_line(ctx: GitContext, lite: bool = False) -> str:
    """The founder's to-do, once per clone for each item, at the first start that has it; ""
    otherwise. `claude-bp status` lists it until it is done. Under lite no `claude-bp init` is
    asked for (decision 0197); left unsaid, it is said at the first full start after."""
    todo = founders_todo(ctx)
    if lite:
        todo.pop("knowledge", None)
    fresh = said_once(ctx, todo)
    if not fresh:
        return ""
    return (f"\n{FOUNDERS_TODO} (said once; `claude-bp status` lists it until done):"
            + "".join(f"\n- {todo[key]}" for key in fresh))


def said_once(ctx: GitContext, notes: dict[str, str]) -> list[str]:
    """The keys of `notes` not said before on this clone, remembered as said now.

    By key alone, in Tier B, so once per clone: the words of an item change with the tree that
    reads them (one tree's records not in git are not another's), and a fingerprint of them
    said GIT CANNOT SEE again at nearly every start. A key no longer holding is forgotten, so an
    item that comes back after it was settled is said again.
    """
    held_now = [key for key, note in notes.items() if note.strip()]
    with store.guarded_json(store.tier_b(ctx, NOTICES_FILE), default={}) as box:
        state = box[0] if isinstance(box[0], dict) else {}
        held = state.get("once")
        once = held if isinstance(held, dict) else {}
        fresh = [key for key in held_now if key not in once]
        state["once"] = {key: once.get(key, True) for key in held_now}
        box[0] = state
    return fresh


# The words each line `live_housekeeping` works out opens with. A start before decision 0182 kept
# its own copy of both, read after the upgrade and before the next start beside the one worked out
# now: the copy still offered for removal a tree that had taken new work since (card 0161). That
# start rewrites the kept notices whole, so this matches only what a start before 0182 kept.
_WORKED_OUT_WHEN_READ = re.compile(
    r"^(TREES NOBODY IS IN:|\d+ scratch TODO file\(s\) tracked outside the work ledger)")


def saved_housekeeping(ctx: GitContext) -> tuple[list[str], str]:
    """The notices the last session start here kept for `claude-bp status` (`keep_for_status`),
    and how long ago it kept them ("3h ago"; "" where unknown). A kept copy of a line
    `live_housekeeping` works out is left out: it was true when that start ran, not now."""
    state = store.read_json(store.tier_b(ctx, NOTICES_FILE), default={})
    state = state if isinstance(state, dict) else {}
    left = state.get("left")
    kept = [str(note) for note in left] if isinstance(left, list) else []
    at = state.get("at")
    known = isinstance(at, (int, float)) and not isinstance(at, bool)
    return ([note for note in kept if not _WORKED_OUT_WHEN_READ.match(note.strip())],
            _age(max(time.time() - float(at), 0)) if known else "")


def live_housekeeping(ctx: GitContext) -> list[str]:
    """The trees nobody is in (decision 0054) and a scratch TODO file a session wrote (decision
    0143), worked out as they are read (decision 0182).

    They cost a start about twelve git commands per tree and a read of every transcript of the
    repository: 8 s a start, 18 s from disk, in a clone of 51 trees and 3.8 GB of transcripts, for
    lines no session is shown (decision 0160). Here they are paid for only when they are read.
    """
    from . import migrate, worktree

    # The databases of trees that are gone (#513): one bounded call to the server, here and never
    # at a session start, which opens no connection on a schedule.
    notes = (worktree.removable_line(ctx), migrate.line(ctx), worktree.orphans_line(ctx),
             worktree.salvage_line(ctx))
    return [note.strip() for note in notes if note.strip()]


def housekeeping(ctx: GitContext) -> list[str]:
    """`saved_housekeeping`'s notices, then `live_housekeeping`'s, as one list."""
    return saved_housekeeping(ctx)[0] + live_housekeeping(ctx)

