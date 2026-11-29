"""The fuse: what each card cost against this repository's first twenty, and a ladder that
makes the work cheaper when it gets dearer, never at the price of bugs (decision 0123).

A card's cost is the model-weighted spend (`spend.Turn.spend`) of the requests its holding
sessions made between `claim` and `done`, their subagents' among them, read off those
sessions' transcripts only. A request made while its session held several cards is split
between them. A card nothing can be read for has no cost, never 0: a zero would pull the
median down and read as cheap work.

The baseline is the median of the first `BASELINE_CARDS` costed cards. Before it, the fuse is
off. After it, every `WINDOW` new costed cards at most, the median of the last `WINDOW` is
compared with it: past it by more than `RISE` steps one rung down the ladder, at or under it
steps back up.

    rung 1  the planner runs at `high`, not `xhigh` (`subagents.role_refusal`)
    rung 2  and the second review pass is asked on auth, payments and migrations alone

Nothing else moves: the tests, the independent reviewer, the merge check and the migration
gate are the same on every rung. Beside the cost, each card's escaped bugs: `fix`/`revert`
commits on its files within `ESCAPE_DAYS` of its close. Quality first: when the rate per day
of exposure after a step down the ladder is higher than before it, the fuse steps back and
never takes that rung again (`ceiling`).

All of it is one Tier B file, `FILE`, kept through a purge (`store.CARRIED`): the claim
moments it holds are events no rescan brings back.
"""

from __future__ import annotations

import re
import time

from . import plan, spend, store
from .gitctx import GitContext

FILE = "fuse.json"
BASELINE_CARDS = 20
WINDOW = 10
# Past the baseline by more than this share, the last cards are dearer and the fuse steps.
RISE = 0.20
TOP_RUNG = 2
ESCAPE_DAYS = 14
# The cards the record keeps once the baseline is fixed: the windows a move is judged over.
KEPT_CARDS = 200
# A claim the record keeps for a card that never closed: paused, released, reopened.
HELD_DAYS = 30
# The commits one count of escaped bugs reads at most.
MAX_COMMITS = 5000
# `spend` counts Sonnet-input-token equivalents, and Sonnet 5.5 input lists at $2 a million.
DOLLARS_PER_UNIT = 2 / 1_000_000
DAY = 86400.0

RUNG_SAYS = {
    0: "every role as its definition says",
    1: "planner at high",
    2: "planner at high, second review pass only on auth, payments and migrations",
}

# A conventional fix or revert, and git's own `Revert "…"`.
_ESCAPE = re.compile(r'^(?:(?:fix|revert)(?:\([^)]*\))?!?:|Revert ")', re.I)


def _path(ctx: GitContext):
    return store.tier_b(ctx, FILE)


def _state(ctx: GitContext) -> dict:
    found = store.read_json(_path(ctx), default={})
    return found if isinstance(found, dict) else {}


def rung(ctx: GitContext) -> int:
    """The rung the fuse stands on now, 0 to `TOP_RUNG`."""
    value = _state(ctx).get("rung")
    return value if isinstance(value, int) and 0 <= value <= TOP_RUNG else 0


def _harness(ctx: GitContext, session_id: str) -> str:
    """The harness id a ledger identity was composed from: the name its transcript has."""
    from . import hookio

    return hookio.harness_of(session_id, str(ctx.worktree_root)) or session_id


def claimed(ctx: GitContext, card_id: str, session_id: str, at: float) -> None:
    """A session took the card at `at`: the start of the window its cost is read over."""
    harness = _harness(ctx, session_id)
    if not harness:
        return
    try:
        with store.guarded_json(_path(ctx), default={}) as box:
            state = box[0] if isinstance(box[0], dict) else {}
            held = state.setdefault("held", {}).setdefault(card_id, [])
            if not held or held[-1][0] != harness:
                held.append([harness, at])
            box[0] = state
    except store.LockTimeout:
        # A claim is never refused over a count: this holder's window goes unread.
        return


def closed(ctx: GitContext, task: plan.Task, at: float) -> float | None:
    """Cost the card that just went to done, book it, and judge the ladder. The cost, or None
    where none could be read. A card closed again after a reopen keeps its first booking."""
    state = _state(ctx)
    if any(card.get("id") == task.id for card in state.get("cards", [])):
        return None
    holders = state.get("held", {}).get(task.id) or []
    windows = _windows(holders, at)
    # Only a card still in `doing` is held beside it: a paused, released or reopened card's
    # claim stays in the record until `HELD_DAYS`, and splits nothing.
    doing = {card.id for card in plan.load_all(ctx, plan.DOING)} - {task.id}
    others = [window for card_id, rows in state.get("held", {}).items() if card_id in doing
              for window in _windows(rows, at)]
    others += [window for card in state.get("cards", []) for window in card.get("windows", [])]
    cost = _cost(windows, others)
    book(ctx, {"id": task.id, "title": task.title, "cost": cost, "done": at,
               "paths": list(task.paths), "windows": windows}, now=at)
    return cost


def holders(ctx: GitContext) -> set[str]:
    """The harness ids the record holds or booked a card for: this repository's sessions,
    whichever folder each was started in and filed under."""
    state = _state(ctx)
    rows = _held_rows(state) + [row for card in _dicts(state.get("cards"))
                                for row in card.get("windows") or []]
    return {row[0] for row in rows if isinstance(row, list) and row and isinstance(row[0], str)}


def _held_rows(state: dict) -> list:
    held = state.get("held")
    return [row for claims in (held.values() if isinstance(held, dict) else [])
            if isinstance(claims, list) for row in claims]


def _dicts(items) -> list[dict]:
    return [item for item in items or [] if isinstance(item, dict)]


def _windows(holders: list, until: float) -> list[list]:
    """[harness, from, to] for each holder in turn: a holder's window ends where the next
    one's begins, and the last at `until`."""
    rows = [row for row in holders if isinstance(row, list) and len(row) == 2]
    return [[harness, since, rows[n + 1][1] if n + 1 < len(rows) else until]
            for n, (harness, since) in enumerate(rows)]


def _cost(windows: list[list], others: list[list]) -> float | None:
    """What the requests inside `windows` spent, each split with the other cards its session
    held at that moment. None when no request in them could be read."""
    total, seen = 0.0, False
    for harness, since, until in windows:
        beside = [(low, high) for who, low, high in others if who == harness]
        for path in spend.session_files(harness):
            for turn in spend.turns(path):
                if turn.at and since <= turn.at <= until:
                    shared = 1 + sum(1 for low, high in beside if low <= turn.at <= high)
                    total, seen = total + turn.spend / shared, True
    return total if seen else None


def book(ctx: GitContext, card: dict, now: float) -> int:
    """Add a closed card to the record and judge the ladder over it. The rung after."""
    try:
        with store.guarded_json(_path(ctx), default={}) as box:
            state = box[0] if isinstance(box[0], dict) else {}
            state["held"] = {card_id: rows for card_id, rows in state.get("held", {}).items()
                             if card_id != card["id"] and _claimed_since(rows, now - HELD_DAYS * DAY)}
            state.setdefault("cards", []).append(card)
            if _priced(card):
                state["count"] = int(state.get("count") or 0) + 1
                _judge(ctx, state, now)
            box[0] = state
    except store.LockTimeout:
        # Another close holds the record past the wait: this card goes uncosted, which the
        # ladder reads as no card at all, and the ledger's close is never refused over a count.
        return rung(ctx)
    return state.get("rung", 0)


def _claimed_since(rows: object, moment: float) -> bool:
    """Was the card's last claim at or after `moment`?"""
    last = rows[-1] if isinstance(rows, list) and rows and isinstance(rows[-1], list) else []
    return len(last) == 2 and isinstance(last[1], (int, float)) and last[1] >= moment


def _costed(state: dict) -> list[dict]:
    return [card for card in state.get("cards", []) if _priced(card)]


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def _judge(ctx: GitContext, state: dict, now: float) -> None:
    """Fix the baseline at the twentieth costed card; past it, move one rung at most once per
    `WINDOW` new costed cards: back where bugs escaped more, else by what the cards cost."""
    costed = _costed(state)
    if not _based(state, costed):
        return
    moves = state.setdefault("moves", [])
    since = moves[-1]["after"] if moves else state["based_at"]
    if state["count"] - since < WINDOW:
        return
    recent = _median([card["cost"] for card in costed[-WINDOW:]])
    move = _escaped_move(ctx, state, now) or _cost_move(state, recent)
    if not move:
        return
    state["rung"] = state.get("rung", 0) + (1 if move == "up" else -1)
    if move == "escaped":
        state["ceiling"] = state["rung"]
    moves.append({"why": move, "rung": state["rung"], "at": now, "after": state["count"],
                  "baseline": state["baseline"], "recent": recent})


def _based(state: dict, costed: list[dict]) -> bool:
    """Whether the baseline stands, fixing it at the twentieth costed card. Once it is fixed,
    the record keeps the last `KEPT_CARDS` cards: the windows a move is judged over."""
    if "baseline" not in state:
        if len(costed) < BASELINE_CARDS:
            return False
        state["baseline"] = _median([card["cost"] for card in costed[:BASELINE_CARDS]])
        state["based_at"] = state["count"]
    state["cards"] = state["cards"][-KEPT_CARDS:]
    return True


def _cost_move(state: dict, recent: float) -> str:
    """"up" a rung when the last cards cost past the margin, "down" when back at the baseline."""
    standing, ceiling = state.get("rung", 0), state.get("ceiling", TOP_RUNG)
    if recent > state["baseline"] * (1 + RISE) and standing < min(TOP_RUNG, ceiling):
        return "up"
    return "down" if recent <= state["baseline"] and standing > 0 else ""


def _escaped_move(ctx: GitContext, state: dict, now: float) -> str:
    """"escaped" when bugs escaped the cards closed since the last step up at a higher rate
    than the `WINDOW` before it, over `WINDOW` cards at least on each side."""
    moves = state.get("moves") or []
    if not moves or moves[-1]["why"] != "up":
        return ""
    moved = moves[-1]["at"]
    costed = _costed(state)
    after = [card for card in costed if card["done"] > moved]
    before = [card for card in costed if card["done"] <= moved][-WINDOW:]
    if len(after) < WINDOW or len(before) < WINDOW:
        return ""
    counts = escaped(ctx, before + after, ESCAPE_DAYS, now)
    return "escaped" if _rate(after, counts, now) > _rate(before, counts, now) else ""


def _exposure(card: dict, now: float) -> float:
    """The days a card's escaped bugs have had to show: its fortnight, or less while it is young."""
    return max(0.0, min(ESCAPE_DAYS * DAY, now - float(card.get("done") or now))) / DAY


def _rate(cards: list[dict], counts: dict[str, int], now: float) -> float:
    """Escaped bugs per day of exposure. Escapes come early in a fortnight, so a young group
    reads high rather than low: the error falls on the side of quality."""
    days = sum(_exposure(card, now) for card in cards)
    return sum(counts.get(card["id"], 0) for card in cards) / days if days else 0.0


def escaped(ctx: GitContext, cards: list[dict], days: float, now: float | None = None) -> dict[str, int]:
    """For each card, the fix and revert commits that touched its files after it closed: within
    `days` of the close, and up to `now`. One `git log` over the trunk, bounded by the oldest."""
    now = time.time() if now is None else now
    dated = [card for card in cards if card.get("done")]
    if not dated:
        return {}
    fixes = _fixes(ctx, min(float(card["done"]) for card in dated))
    return {card["id"]: sum(1 for at, files in fixes
                            if card["done"] < at <= min(now, card["done"] + days * DAY)
                            and _touches(files, card.get("paths") or []))
            for card in dated}


def _touches(files: list[str], paths: list[str]) -> bool:
    roots = [path.rstrip("/") for path in paths if path.strip("/")]
    return any(name == root or name.startswith(f"{root}/") for name in files for root in roots)


def _fixes(ctx: GitContext, since: float) -> list[tuple[float, list[str]]]:
    """(commit time, files) of each fix or revert on the trunk from `since` on."""
    from .gitctx import _status, trunk_ref

    # NUL and SOH mark a commit and its subject: `_status` strips its output, and Python counts
    # the ASCII separators \x1c-\x1f as whitespace, so the first commit's mark went with it.
    code, out = _status(["log", trunk_ref(ctx) or "HEAD", f"--since=@{int(since)}",
                         f"--max-count={MAX_COMMITS}", "--format=%x00%ct%x01%s", "--name-only"],
                        ctx.worktree_root)
    if code != 0:
        return []
    found: list[tuple[float, list[str]]] = []
    for chunk in out.split("\x00")[1:]:
        head, _, names = chunk.partition("\n")
        stamp, _, subject = head.partition("\x01")
        if _ESCAPE.match(subject.strip()) and stamp.strip().isdigit():
            found.append((float(stamp), [name for name in names.splitlines() if name.strip()]))
    return found


def _dollars(units: float) -> str:
    return f"${units * DOLLARS_PER_UNIT:,.2f}"


def status(ctx: GitContext) -> str:
    """The fuse in one line, as `claude-bp spend` ends."""
    state = _state(ctx)
    if "baseline" not in state:
        return (f"fuse: off — {len(_costed(state))} of {BASELINE_CARDS} cards costed; the "
                "first twenty set the baseline. `claude-bp spend --fuse` lists them.")
    standing = rung(ctx)
    recent = _median([card["cost"] for card in _costed(state)[-WINDOW:]])
    return (f"fuse: rung {standing} ({RUNG_SAYS[standing]}); baseline {_dollars(state['baseline'])}"
            f" a card, last {WINDOW} {_dollars(recent)}. `claude-bp spend --fuse` breaks it down.")


def board_line(ctx: GitContext) -> str:
    """At the first session start after the rung changed, one line; nothing otherwise."""
    if not _state(ctx).get("moves"):
        return ""
    try:
        with store.guarded_json(_path(ctx), default={}) as box:
            state = box[0] if isinstance(box[0], dict) else {}
            moves = state.get("moves") or []
            if int(state.get("said") or 0) >= len(moves):
                return ""
            state["said"] = len(moves)
            box[0] = state
    except store.LockTimeout:
        # A close holds the record past the wait: the move is said at the next start instead,
        # and this one starts without waiting on a count.
        return ""
    move = moves[-1]
    when = time.strftime("%Y-%m-%d", time.gmtime(move["at"]))
    return (f"\nfuse: rung {move['rung']} since {when} — {RUNG_SAYS[move['rung']]}; baseline "
            f"{_dollars(move['baseline'])}, last {WINDOW} {_dollars(move['recent'])}"
            + (" (stepped back: more bugs escaped)" if move["why"] == "escaped" else ""))


def render(ctx: GitContext, now: float | None = None) -> str:
    """`claude-bp spend --fuse`: every card kept, its cost and escaped bugs, and the escaped-bug
    rate before and after each move of the ladder."""
    now = time.time() if now is None else now
    state = _state(ctx)
    cards = state.get("cards", [])
    counts = escaped(ctx, cards, ESCAPE_DAYS, now)
    lines = [status(ctx), "", f"Cards (cost at list price; fix/revert commits on their files "
                              f"within {ESCAPE_DAYS} days):"]
    lines += [f"  {card['id']}  {_dollars(card['cost']) if _priced(card) else 'no cost':>9}  "
              f"{counts.get(card['id'], 0)} escaped  {str(card.get('title') or '')[:60]}"
              for card in cards] or ["  none closed since the fuse began"]
    for move in state.get("moves", []):
        before = [card for card in cards if card["done"] <= move["at"]][-WINDOW:]
        after = [card for card in cards if card["done"] > move["at"]][:WINDOW]
        lines.append(f"Rung {move['rung']} ({move['why']}) at card {move['after']}: escaped per "
                     f"card-day {_rate(before, counts, now):.3f} before, "
                     f"{_rate(after, counts, now):.3f} after.")
    return "\n".join(lines)


def _priced(card: dict) -> bool:
    return isinstance(card.get("cost"), (int, float))
