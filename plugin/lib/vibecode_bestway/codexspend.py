"""Read a Codex conversation and its agents on demand, without storing their messages.

The per-response usage already includes cached input in input, reasoning in output and
compactions in the stream. Neither the cumulative counters nor the copy of the last
response inside a compaction is another request.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import codexinstall, rollout, store

_EARLIEST = datetime.min.replace(tzinfo=timezone.utc)
_LATEST = datetime.max.replace(tzinfo=timezone.utc)


def _utc(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return stamp.astimezone(timezone.utc) if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _interval(days: float, between: list[str] | None) -> tuple[datetime, datetime]:
    try:
        if between:
            start, end = map(_utc, between)
            if start < end:
                return start, end
        elif days >= 0:
            return (datetime.now(timezone.utc) - timedelta(days=days) if days else _EARLIEST), _LATEST
    except (ValueError, OverflowError) as error:
        raise ValueError("Invalid date or day count") from error
    raise ValueError("Expected non-negative days or an increasing pair of ISO 8601 timestamps")


def _object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _id(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError
    return value


def _label(value: object, fallback: str) -> str:
    """Only print model and role names, never arbitrary transcript text or terminal controls."""
    return value if isinstance(value, str) and re.fullmatch(r"[\w./:-]{1,100}", value) else fallback


@dataclass
class _Thread:
    path: Path
    ident: str
    parent: str
    role: str
    cwd: Path


def _location(value: str) -> Path:
    """Strip Windows long-path prefixes without resolving a missing or relative cwd here."""
    path = Path(value)
    return Path(codexinstall._plain(value)) if path.is_absolute() else path


def _header(path: Path) -> _Thread | None:
    with path.open("rb") as stream:
        entry = rollout._entry(stream.readline())
    meta = _object(entry.get("payload"))
    ident = _id(meta.get("id") or meta.get("session_id"))
    if entry.get("type") != "session_meta":
        raise ValueError
    if meta.get("thread_source") == "guardian_review":
        return None
    agent = _object(_object(meta.get("source")).get("subagent"))
    spawn = _object(agent.get("thread_spawn"))
    parent = meta.get("parent_thread_id") or spawn.get("parent_thread_id") or ""
    role = _label(meta.get("agent_role") or spawn.get("agent_role"), "agent") if parent else "main"
    return _Thread(path, ident, str(parent), role, _location(str(meta.get("cwd") or "")))


@dataclass
class _Totals:
    requests: int = 0
    uncached: int = 0
    cached: int = 0
    output: int = 0

    def add(self, usage: dict) -> None:
        inputs, cached, output = (usage.get(k) for k in ("input_tokens", "cached_input_tokens",
                                                        "output_tokens"))
        if not all(type(n) is int and n >= 0 for n in (inputs, cached, output)) or cached > inputs:
            raise ValueError
        self.requests += 1
        self.uncached += inputs - cached
        self.cached += cached
        self.output += output


def _needs_parse(raw: bytes) -> bool:
    """Also check a possible torn write, even if it ended before the type was complete."""
    return not raw.endswith((b"}\n", b"}\r\n")) or b'"token_usage_record"' in raw or b'"compacted"' in raw


@dataclass
class _Report:
    since: datetime
    until: datetime
    groups: dict[tuple[str, str], _Totals] = field(default_factory=lambda: defaultdict(_Totals))
    responses: set[str] = field(default_factory=set)
    compactions: set[str] = field(default_factory=set)
    threads: set[str] = field(default_factory=set)
    turns: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    first: datetime = _LATEST
    last: datetime = _EARLIEST
    incomplete: bool = False

    def compacted(self, payload: dict, stamp: datetime) -> None:
        if self.since <= stamp < self.until:
            self.compactions.add(_id(payload.get("compaction_response_id")))

    def read(self, thread: _Thread) -> None:
        """A child can inherit the parent's history. Attribute only the child's own rows."""
        found = False
        with thread.path.open("rb") as stream:
            for raw in stream:
                if not _needs_parse(raw):
                    continue
                try:
                    entry = rollout._entry(raw)
                    payload = _object(entry.get("payload"))
                    if not entry:
                        raise ValueError
                    if entry.get("type") == "compacted":
                        self.compacted(payload, _utc(entry.get("timestamp")))
                    elif entry.get("type") == "token_usage_record":
                        if payload.get("thread_id", thread.ident) == thread.ident:
                            found = True
                            self.request(thread, payload, _utc(entry.get("timestamp")))
                except (ValueError, OverflowError):
                    self.incomplete = True
        self.incomplete |= not found

    def request(self, thread: _Thread, payload: dict, stamp: datetime) -> None:
        if not self.since <= stamp < self.until:
            return
        response = _id(payload.get("response_id"))
        if response in self.responses:
            return
        model = _label(payload.get("model"), "unknown")
        self.groups[thread.role, model].add(_object(payload.get("usage")))
        self.responses.add(response)
        self.threads.add(thread.ident)
        if thread.parent and payload.get("turn_id"):
            self.turns[thread.ident].add(str(payload["turn_id"]))
        self.first, self.last = min(self.first, stamp), max(self.last, stamp)

    def render(self) -> str:
        total = _Totals()
        row = "{:<20} {:<15} {:>8} {:>14} {:>12} {:>9}".format
        rows = [row("Role", "Model", "Requests", "Uncached-input", "Cached-input", "Output")]
        for (role, model), group in sorted(self.groups.items()):
            rows.append(row(role, model, group.requests, group.uncached, group.cached, group.output))
            total.uncached += group.uncached
            total.cached += group.cached
            total.output += group.output
        n = len(self.responses)
        rows.append(row("Total", "-", n, total.uncached, total.cached, total.output))
        tokens = total.uncached + total.cached + total.output
        follows = sum(len(turns) - 1 for turns in self.turns.values())
        lines = [f"Codex (excluding guardian reviews) | {len(self.threads)} threads | {n} requests | {tokens} tokens",
                 f"{len(self.compactions)} compactions | {follows} agent follow-up turns"]
        if n:
            lines.append(f"{self.first.isoformat()} to {self.last.isoformat()}")
        if self.incomplete or self.compactions - self.responses:
            lines.append("Incomplete data. Some rollouts or request records are missing or unreadable.")
        return "\n".join(lines + rows)


def _files(sessions: Path, result: _Report) -> list[_Thread]:
    files = []
    for path in store.files_under(sessions):
        if path.suffix != ".jsonl":
            continue
        try:
            item = _header(path)
        except (ValueError, OSError):
            result.incomplete = True
            continue
        if item is not None:
            files.append(item)
    if not files:
        result.incomplete = True
    return files


def _scope(files: list[_Thread], roots: list[Path] | None, thread: str | None) -> set[str]:
    """Follow parent links independently of file order, date and each agent's own directory."""
    children = defaultdict(set)
    selected = set()
    for item in files:
        children[item.parent].add(item.ident)
        if thread and item.ident == thread:
            selected.add(item.ident)
        elif roots is not None and not item.parent and any(item.cwd.is_relative_to(root) for root in roots):
            selected.add(item.ident)
    pending = list(selected)
    while pending:
        more = children[pending.pop()] - selected
        pending.extend(more)
        selected.update(more)
    return selected


def report(sessions: Path | None, roots: list[Path] | None, thread: str | None,
           days: float, between: list[str] | None) -> str:
    result = _Report(*_interval(days, between))
    files = _files(sessions or codexinstall.codex_home() / "sessions", result)
    selected = _scope(files, roots, thread) if thread or roots is not None else None
    if thread and not selected:
        result.incomplete = True
    for item in files:
        if selected is None or item.ident in selected:
            try:
                result.read(item)
            except OSError:
                result.incomplete = True
    return (result.render() + "\nSaved rollouts only. Runs without logs (e.g. --ephemeral) are missing. "
            "Thread totals exclude unlinked CLI runs.")
