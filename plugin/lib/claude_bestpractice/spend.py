"""What the sessions of this repository spent, read off the transcripts Claude Code keeps.

A request to the model carries the whole conversation so far. Most of it is read from the
prompt cache at a tenth of the price, and it is still read on every request: in one session
of this plugin's own, 271 requests with a mean context of 478,000 tokens, 73% of the spend
was that re-reading and 64% of the spend fell on requests past 400,000 of context. Nothing
showed it: a ceiling on the context (`autoCompactWindow`) is a setting nobody had set, and
Fable, Sonnet 5 and Opus 4.7 onward compact only near 967,000.

This reads every request once and says where the spend went, and what the same conversation
would have cost compacted at a ceiling. Read-only, and nothing here is sent to the model.

The replay is the least a ceiling costs in quality and the most it saves: after a compaction
a session reads again what it needs, which the replay does not count, and works from a
summary of what it had read. The founder runs the large context on purpose (decision 0085).

Spend is in Sonnet-input-token equivalents at list-price ratios: fresh input 1, a cache write
1.25 (five minutes) or 2 (one hour), a cache read 0.1, output 5, each times its model's tier
(`MODEL_TIERS`). A subscription's limits are not published per model, so this is the list
price's share, which is what a limit can at most be.
"""

from __future__ import annotations

import glob
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import store
from .gitctx import GitContext

READ, WRITE_5M, WRITE_1H, FRESH, OUT = 0.1, 1.25, 2.0, 1.0, 5.0

# The ceilings a history is replayed under. `autoCompactWindow` takes 100,000 to 1,000,000.
CEILINGS = (300_000, 400_000, 500_000, 600_000, 800_000)

# A model's list price against Sonnet 5.5's ($2 / $10 per million): Haiku 5.5 $0.10, Opus 5.5
# $4, Fable 5.2 $8. A tier, not a version: a price table by version goes stale with the next
# release, while the tiers have kept their order. A model none of these names is priced as
# Sonnet.
MODEL_TIERS = (("haiku", 0.05), ("sonnet", 1.0), ("opus", 2.0), ("fable", 4.0))

# The week's line at a session start: the file it is kept in, beside the plugin's other data
# that outlives a version, and how often it is worked out again.
WEEK_FILE = "spend-week.json"
WEEK = 7 * 86400
# Where a context's size is counted: under, between and past the ceilings above.
BANDS = ((0, 100_000), (100_000, 200_000), (200_000, 400_000), (400_000, 0))

# What a compaction costs in a replay: the summary it writes, and what it leaves in the
# conversation besides the always-on part: that summary and the files Claude Code reads again.
SUMMARY_OUT = 5_000
KEPT = 25_000

# Most of a prefix written again in the middle of a session: its cache had expired, or a
# compaction or a changed prefix rebuilt it.
REWRITTEN_SHARE = 0.5
SMALLEST_REWRITE = 20_000

# How much of the context sent the cache should serve, over a conversation's last requests.
# A healthy session reads 95.8% (measured, `docs/ECONOMICS.md`); under this, something keeps
# rebuilding the prefix: an expired cache, a model or effort switched, a changed prompt.
CACHE_HEALTHY = 0.90
# The requests a conversation's cache is judged over. Its first request writes everything, so
# a conversation is judged only once it has made more than this many.
CACHE_WINDOW = 10


@dataclass
class Turn:
    """One request to the model, as its `usage` says it: what was read, written and answered."""

    fresh: int = 0
    write_5m: int = 0
    write_1h: int = 0
    read: int = 0
    out: int = 0
    side: bool = False
    tier: float = 1.0
    # When the request was made, epoch seconds; 0 where the line does not say.
    at: float = 0.0

    @property
    def written(self) -> int:
        return self.write_5m + self.write_1h

    @property
    def context(self) -> int:
        return self.fresh + self.written + self.read

    @property
    def spend(self) -> float:
        return self.tier * (self.fresh * FRESH + self.write_5m * WRITE_5M
                            + self.write_1h * WRITE_1H + self.read * READ + self.out * OUT)


@dataclass
class Report:
    """What a set of transcripts adds up to. Every share is of `spend`."""

    transcripts: int = 0
    conversations: int = 0
    requests: int = 0
    by_agents: int = 0
    spend: float = 0.0
    kinds: dict = field(default_factory=dict)
    bands: dict = field(default_factory=dict)
    floors: list = field(default_factory=list)
    peaks: list = field(default_factory=list)
    rewrites: int = 0
    rewritten: int = 0
    replayed: dict = field(default_factory=dict)
    compactions: dict = field(default_factory=dict)
    # Tokens the cache served, and every context token sent, over all requests.
    cached: int = 0
    sent: int = 0
    # Each conversation's share read from the cache over its last `CACHE_WINDOW` requests,
    # for those that made more than that many.
    recent_hits: list = field(default_factory=list)
    # Conversations that wrote the five-minute cache, which an API key or usage credits get
    # in place of the subscription's hour.
    short_lived: int = 0


def turns(path: Path) -> list[Turn]:
    """The requests of one transcript, each once and in the order they were made.

    A reply is written as one line per block of it, every line carrying the same `usage`
    under the same message id: counted per line, a reply of three tool calls was three
    requests.
    """
    seen: set = set()
    found: list[Turn] = []
    try:
        with path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                turn = _turn(line, seen, "subagents" in path.parts)
                if turn is not None:
                    found.append(turn)
    except OSError:
        return []
    return found


def _turn(line: str, seen: set, in_an_agents_file: bool) -> Turn | None:
    """The request one transcript line records, or None: no usage on it, a line of a reply
    already counted, or a message the harness wrote itself (`<synthetic>`)."""
    row = _assistant_row(line)
    if row is None:
        return None
    message = row["message"]
    ident = message.get("id") or row.get("requestId") or row.get("uuid")
    if ident in seen or str(message.get("model") or "").startswith("<"):
        return None
    seen.add(ident)
    turn = _read_usage(message["usage"], in_an_agents_file or bool(row.get("isSidechain")))
    turn.tier = model_tier(str(message.get("model") or ""))
    turn.at = _moment(row.get("timestamp"))
    return turn


def _moment(stamp: object) -> float:
    """An ISO timestamp as Claude Code writes it (`…Z`), in epoch seconds; 0 for none."""
    from datetime import datetime

    try:
        return datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def model_tier(model: str) -> float:
    """What `model` costs against Sonnet, by the tier its id names."""
    family = model_family(model)
    return next((price for tier, price in MODEL_TIERS if tier == family), 1.0)


def model_family(model: str) -> str:
    """The tier a model id or alias names — `claude-opus-5-5[1m]` and `opus` are both "opus" — or
    "" where it names none of `MODEL_TIERS`."""
    named = (model or "").lower()
    return next((tier for tier, _ in MODEL_TIERS if tier in named), "")


def _assistant_row(line: str) -> dict | None:
    """A transcript line as the model's reply it records, with its `usage`, or None."""
    if '"usage"' not in line:
        return None
    try:
        row = json.loads(line)
    except ValueError:
        return None
    message = row.get("message") if isinstance(row, dict) else None
    if not isinstance(message, dict) or row.get("type") != "assistant":
        return None
    return row if isinstance(message.get("usage"), dict) else None


def _read_usage(usage: dict, side: bool) -> Turn:
    written = _count(usage.get("cache_creation_input_tokens"))
    split = usage.get("cache_creation")
    split = split if isinstance(split, dict) else {}
    hour = _count(split.get("ephemeral_1h_input_tokens"))
    five = _count(split.get("ephemeral_5m_input_tokens"))
    if hour + five != written:
        # No split given, or one that does not add up: priced as the cheaper write.
        five, hour = written, 0
    return Turn(_count(usage.get("input_tokens")), five, hour,
                _count(usage.get("cache_read_input_tokens")), _count(usage.get("output_tokens")),
                side)


def _count(value: object) -> int:
    return value if isinstance(value, int) and value > 0 else 0


def replay(history: list[Turn], ceiling: int, since: float = 0.0) -> tuple[float, int]:
    """What one conversation would have spent compacted whenever it passed `ceiling`, and how
    many compactions that takes. 0 for no ceiling. With `since`, only the requests from then on
    are added up, the whole conversation still replayed: cut at the window, its first request
    there was taken for the always-on part, and every ceiling under it compacted on each one.

    Each request adds what it added in fact. A compaction reads the whole context once,
    writes a summary, and leaves the always-on part (the first request's context) plus
    `KEPT`. With no ceiling this comes out near what was spent in fact, short of the
    prefixes written again after an expired cache: that is the check on the model, and
    `Report.replayed[0]` carries it.
    """
    spent, context, before, count, floor = 0.0, 0, 0, 0, 0
    for turn in history:
        added, context = _grown(turn, before, context, ceiling)
        floor = floor or turn.context
        before = turn.context
        cost, counted = 0.0, in_window(turn, since)
        if ceiling and context > ceiling:
            cost = turn.tier * ((context - added) * READ + SUMMARY_OUT * OUT + KEPT * WRITE_1H)
            context = floor + KEPT + added
            count += counted
        spent += (cost + _spent_on(turn, context, added)) * counted
    return spent, count


def in_window(turn: Turn, since: float) -> bool:
    """Whether a request counts from `since` on; one whose line names no time always does."""
    return not since or not turn.at or turn.at >= since


def _grown(turn: Turn, before: int, context: int, ceiling: int) -> tuple[int, int]:
    """(what this request added to the conversation, the replayed context with it)."""
    if not before:
        return turn.fresh + turn.written, turn.context
    if turn.context >= before:
        added = turn.context - before
        return added, context + added
    # Compacted in fact: what it wrote is what it added, and with no ceiling the replay
    # follows the conversation down.
    added = min(turn.fresh + turn.written, turn.context)
    return added, (context if ceiling else turn.context - added) + added


def _spent_on(turn: Turn, context: int, added: int) -> float:
    written = min(added, turn.written)
    price = WRITE_1H if turn.write_1h else WRITE_5M
    return turn.tier * ((context - added) * READ + written * price + (added - written) * FRESH
                        + turn.out * OUT)


def measure(files: list[Path], since: float = 0.0, ceiling: int = 0) -> Report:
    """Every transcript in `files`, added up: from `since` on where it is given, a file touched
    in the window holding older requests too, and replayed at `ceiling` besides `CEILINGS`."""
    limits = sorted({*CEILINGS, *([ceiling] if ceiling else [])})
    report = Report(transcripts=len(files), kinds=dict.fromkeys(
        ("fresh input", "cache write (5 min)", "cache write (1 h)", "cache read", "output"), 0.0),
        bands={band: 0.0 for band in BANDS},
        replayed=dict.fromkeys((0, *limits), 0.0), compactions=dict.fromkeys(limits, 0))
    for path in files:
        history = turns(path)
        if any(in_window(turn, since) for turn in history):
            _add(report, history, since)
    return report


def _add(report: Report, whole: list[Turn], since: float = 0.0) -> None:
    """One conversation: what of it falls from `since` on is counted, the whole of it replayed."""
    history = [turn for turn in whole if in_window(turn, since)]
    own = [turn for turn in history if not turn.side]
    report.conversations += 1
    report.requests += len(history)
    report.by_agents += len(history) - len(own)
    report.peaks.append(max(turn.context for turn in history))
    _judge_the_cache(report, history, own)
    if own:
        report.floors.append(own[0].context)
    for at, turn in enumerate(history):
        _count_turn(report, turn, first=at == 0)
    _replay_into(report, whole, history, since)


def _replay_into(report: Report, whole: list[Turn], history: list[Turn], since: float) -> None:
    """The conversation replayed under each ceiling, `history` being its part in the window.

    A subagent's transcript is a conversation of its own, under the same ceiling. Agent turns
    written into a session's own file are not one: they stay as they were spent."""
    mine = [turn for turn in whole if not turn.side]
    one, beside = (mine, history) if mine else (whole, [])
    apart = sum(turn.spend for turn in beside if turn.side)
    for ceiling in report.replayed:
        spent, count = replay(one, ceiling, since)
        report.replayed[ceiling] += spent + apart
        if ceiling:
            report.compactions[ceiling] += count


def _judge_the_cache(report: Report, history: list[Turn], own: list[Turn]) -> None:
    """A conversation's last requests' cache share, once it made enough to judge, and whether
    it wrote the five-minute cache."""
    if len(own) > CACHE_WINDOW:
        report.recent_hits.append(cache_share(own[-CACHE_WINDOW:]))
    if any(turn.write_5m for turn in history):
        report.short_lived += 1


def cache_share(history: list[Turn]) -> float:
    """How much of the context these requests sent the cache served, 0 to 1."""
    sent = sum(turn.context for turn in history)
    return sum(turn.read for turn in history) / sent if sent else 0.0


def _count_turn(report: Report, turn: Turn, first: bool) -> None:
    report.spend += turn.spend
    report.cached += turn.read
    report.sent += turn.context
    for name, value in zip(report.kinds, (
            turn.fresh * FRESH, turn.write_5m * WRITE_5M, turn.write_1h * WRITE_1H,
            turn.read * READ, turn.out * OUT)):
        report.kinds[name] += turn.tier * value
    for low, high in BANDS:
        if turn.context >= low and (not high or turn.context < high):
            report.bands[(low, high)] += turn.spend
    if (not first and turn.context > SMALLEST_REWRITE
            and turn.written >= REWRITTEN_SHARE * turn.context):
        report.rewrites += 1
        report.rewritten += turn.written


def transcripts(ctx: GitContext, days: float = 0, home: Path | None = None,
                everywhere: bool = False) -> list[Path]:
    """The transcripts of this repository's sessions: its main checkout's and every tree's;
    with `everywhere`, every project's on the machine, which is what one subscription pays.

    Claude Code files a session under the directory it started in, each character that is
    not a letter or a digit written as `-`. A tree inside the checkout, and one beside it
    named `<checkout>-<topic>`, both begin with the checkout's own name, and so does a
    neighbour that only shares the prefix: its sessions are counted too.

    A session started in a folder above the repository, one that is no repository itself, is
    filed under that folder's name and matches none of these (#425). The sessions the fuse
    holds or booked a card for are this repository's wherever they are filed, and their own
    files are added by id; the folder's other sessions are not.
    """
    since = time.time() - days * 86400 if days else 0
    found = [path for project in _projects(ctx, home, everywhere)
             for path in sorted(project.rglob("*.jsonl"))]
    if not everywhere:
        stems = {path.stem for path in found}
        found += [path for harness in sorted(_fused(ctx) - stems)
                  for path in session_files(harness, home)]
    return [path for path in found if _since(path, since)]


def _fused(ctx: GitContext) -> set[str]:
    """The harness ids of the sessions this repository knows worked in it: those the fuse holds
    or booked, and every one a record here names. A record is the plugin's own trace of a
    session's calls in this clone, so its transcript is this repository's wherever it is filed:
    the skill listing and the servers used were read off no transcript for a session started a
    folder above the repository (#433)."""
    from . import fuse, hookio, sessions

    named = {hookio.harness_of(rec.session_id, rec.worktree) for rec in sessions.load_all(ctx)}
    return fuse.holders(ctx) | {harness for harness in named if harness}


def session_files(harness: str, home: Path | None = None) -> list[Path]:
    """One session's own transcript and its subagents', by the harness id it is filed under: a
    glob each, never a walk of every session's. Under every project directory: the id is the
    session's alone, and the directory is the folder it started in, which may be one above the
    repository that is no repository itself (#425)."""
    if not harness or "/" in harness or "\\" in harness or harness.startswith("."):
        return []
    projects, name = _config(home) / "projects", glob.escape(harness)
    return (sorted(projects.glob(f"*/{name}.jsonl"))
            + sorted(projects.glob(f"*/{name}/subagents/*.jsonl")))


def _config(home: Path | None) -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or (home or Path.home()) / ".claude")


def _projects(ctx: GitContext, home: Path | None, everywhere: bool) -> list[Path]:
    """The project directories Claude Code filed this repository's sessions under, or every
    project's with `everywhere`."""
    from . import worktree

    key = re.sub(r"[^A-Za-z0-9]", "-", worktree.main_checkout(ctx).as_posix())
    try:
        projects = sorted(_config(home).joinpath("projects").iterdir())
    except OSError:
        return []
    return [project for project in projects
            if everywhere or project.name == key or project.name.startswith(f"{key}-")]


def week_file(home: Path | None = None) -> Path:
    from . import selfupdate

    return selfupdate.data_dir(home) / WEEK_FILE


def weekly_line(ctx: GitContext, home: Path | None = None) -> str:
    """At most once a week, at a session start: what the last seven days of every project cost
    at the ceiling in effect, and at each lower one. Read off the transcripts on the machine,
    about a second for a week of them, and never a call to the model. Empty the rest of the
    week and where there is nothing to read.
    """
    path = week_file(home)
    now = time.time()
    # Claimed before the scan, so starts at the same moment do not each scan and each say it,
    # and a start cut off mid-scan is not retried at every start after.
    with store.file_lock(path.with_suffix(".lock")):
        week = store.read_json(path, default={}) or {}
        due = now - float(week.get("at") or 0) >= WEEK
        if not due and week.get("shown"):
            return ""
        store.write_json(path, {**week, "at": now if due else week["at"], "shown": True})
    if due:
        # Every project's week under the founder's own ceiling, not this tree's.
        ceiling = ceiling_in_effect(ctx, home, project=False)[0]
        report = measure(transcripts(ctx, days=7, home=home, everywhere=True),
                         since=now - WEEK, ceiling=ceiling)
        week = {"at": now, "line": _week_text(report, ceiling), "shown": True}
        store.write_json(path, week)
    return f"\n{week['line']}" if week.get("line") else ""


def _week_text(report: Report, ceiling: int) -> str:
    """The week's line: each ceiling's share of what the one in effect cost."""
    if not report.requests:
        return ""
    base = report.replayed.get(ceiling, 0.0) if ceiling else report.replayed[0]
    current = f"{ceiling // 1000}k" if ceiling else "none"
    shown = [limit for limit in CEILINGS if not ceiling or limit < ceiling]
    deltas = ", ".join(f"{limit // 1000}k {100 * (report.replayed[limit] - base) / base:+.0f}%"
                       for limit in shown) if base and shown else "none replayed"
    return (f"spend, last 7 days, every project ({report.requests} requests, read from the "
            f"transcripts, no model call): ceiling in effect {current}; compacted lower: {deltas}. "
            "Re-reads after a compaction are not counted, so a lower ceiling saves less than "
            "this. `claude-bp spend --all --days 7` breaks it down.")


def _since(path: Path, since: float) -> bool:
    try:
        return path.stat().st_mtime >= since
    except OSError:
        return False


# The window a percentage override is taken of where no window is set: the model's own.
MODEL_WINDOW = 1_000_000


def ceiling_in_effect(ctx: GitContext, home: Path | None = None,
                      project: bool = True) -> tuple[int, str]:
    """The context ceiling a session started here runs under, and where it is set. (0, "")
    for none, which is the model's own: near 967,000 on a model with a million-token window.

    The window is read where Claude Code reads it, the nearest first: the environment, this
    tree's local and committed settings, then the founder's own. A window saved for one model
    with `/autocompact` is not read: it holds for that model alone.
    `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` then compacts at that share of it: the founder's 60 of a
    million was reported as a million, when their sessions compact at 600k.
    """
    named = os.environ.get("CLAUDE_CONFIG_DIR")
    user = Path(named) / "settings.json" if named else (home or Path.home()) / ".claude" / "settings.json"
    settings = ([ctx.worktree_root / ".claude" / "settings.local.json",
                 ctx.worktree_root / ".claude" / "settings.json"] if project else []) + [user]
    size, where = _window(settings)
    share = _share_override(settings)
    if share:
        return (size or MODEL_WINDOW) * share // 100, \
            f"{where or 'the model window'} at {share}% (CLAUDE_AUTOCOMPACT_PCT_OVERRIDE)"
    return size, where


def _settings_of(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _window(settings: list[Path]) -> tuple[int, str]:
    spoken = _tokens(os.environ.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW"))
    if spoken:
        return spoken, "CLAUDE_CODE_AUTO_COMPACT_WINDOW"
    for path in settings:
        found = _tokens(_settings_of(path).get("autoCompactWindow"))
        if found:
            return found, str(path)
    return 0, ""


def _share_override(settings: list[Path]) -> int:
    """`CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` from the environment or a settings file's `env`, 1-99;
    0 where none is set. It only lowers the threshold, so 100 and over change nothing."""
    values = [os.environ.get("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE")]
    values += [(_settings_of(path).get("env") or {}).get("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE")
               if isinstance(_settings_of(path).get("env"), dict) else None for path in settings]
    for value in values:
        text = str(value or "").strip()
        if text.isdigit() and 0 < int(text) < 100:
            return int(text)
    return 0


def _tokens(value: object) -> int:
    """A window as a settings file or the environment spells it: `300000`, `300k`, `1M`."""
    text = str(value or "").strip().lower()
    scale = {"k": 1_000, "m": 1_000_000}.get(text[-1:], 1)
    digits = text[:-1] if scale > 1 else text
    return int(float(digits) * scale) if re.fullmatch(r"\d+(\.\d+)?", digits) else 0


def render(report: Report, ceiling: tuple[int, str]) -> str:
    """The report as `claude-bp spend` prints it."""
    if not report.requests:
        return "No requests to the model in the transcripts found for this repository."
    lines = [
        f"{report.conversations} conversation(s), a subagent's among them, "
        f"{report.requests} requests ({report.by_agents} by subagents), "
        f"{_k(report.spend)} Sonnet-input-token equivalents (each model at its list price).",
        "", "Where it went:",
        *(f"  {name:<20} {_share(value, report.spend)}" for name, value in report.kinds.items()),
        "", "By how full the context was on the request:",
        *(f"  {_band(band):<20} {_share(value, report.spend)}"
          for band, value in report.bands.items()),
        "",
        f"A session's first request (the always-on context and the first message): "
        f"median {_k(_median(report.floors))}.",
        f"A conversation's largest context: median {_k(_median(report.peaks))}, "
        f"largest {_k(max(report.peaks))}.",
        f"A prefix written again mid-session (expired cache, compaction): "
        f"{report.rewrites} time(s), {_k(report.rewritten)} tokens.",
        "", *_cache_lines(report),
        "", "The same conversations, compacted at a ceiling "
        f"(replayed with none: {_share(report.replayed[0], report.spend)} of the spend, "
        "the check on the replay):",
        *(_replay_line(report, limit, ceiling[0]) for limit in CEILINGS),
        "What a session reads again after a compaction is not counted, so a ceiling saves "
        "less than this, and each compaction leaves the session a summary of what it had read.",
        "", _ceiling_line(ceiling),
    ]
    return "\n".join(lines)


def _replay_line(report: Report, limit: int, in_effect: int) -> str:
    """One ceiling's replay, or why there is none. Above the ceiling the sessions ran under,
    they compacted in fact where the replay cannot say what they would have held instead, and
    it read 800k as dearer than no ceiling at all."""
    if in_effect and limit > in_effect:
        return (f"  at {limit // 1000}k: not replayed, above the {in_effect // 1000}k these "
                "sessions compacted at")
    return (f"  at {limit // 1000}k: {_share(report.replayed[limit], report.spend)} of the spend, "
            f"{report.compactions[limit]} compaction(s)")


def _cache_lines(report: Report) -> list[str]:
    """How much the cache served, which conversations it served badly at the end, and
    which paid for the five-minute cache."""
    lines = [f"Read from the cache: {_share(report.cached, report.sent).strip()} of the context "
             f"sent ({CACHE_HEALTHY:.0%} and over is healthy)."]
    cold = sorted(share for share in report.recent_hits if share < CACHE_HEALTHY)
    if cold:
        lines.append(f"Conversations whose last {CACHE_WINDOW} requests read under "
                     f"{CACHE_HEALTHY:.0%} from the cache: {len(cold)} of {len(report.recent_hits)} "
                     f"(lowest {cold[0]:.1%}). Something rebuilt the prefix: an expired cache, "
                     "a model or effort switched mid-session, a changed system prompt.")
    if report.short_lived:
        lines.append(f"Written to the five-minute cache: {report.short_lived} conversation(s). "
                     "An API key or usage credits get it in place of the subscription's hour, "
                     "and a pause past five minutes writes the whole context again.")
    return lines


def _ceiling_line(ceiling: tuple[int, str]) -> str:
    size, where = ceiling
    if size:
        return f"Ceiling in effect here: {size // 1000}k, set in {where}."
    return ("Ceiling in effect here: none, so a session compacts near the model's window "
            "(about 967k on Fable, Sonnet 5 and Opus 4.7 onward). `autoCompactWindow` in "
            "~/.claude/settings.json, or in the project's .claude/settings.json, sets one.")


def _band(band: tuple[int, int]) -> str:
    low, high = band
    return f"{low // 1000}k-{high // 1000}k" if high else f"{low // 1000}k and over"


def _share(value: float, whole: float) -> str:
    return f"{100 * value / whole:5.1f}%" if whole else "    -"


def _k(value: float) -> str:
    return f"{value / 1000:,.0f}k"


def _median(values: list) -> float:
    return sorted(values)[len(values) // 2] if values else 0
