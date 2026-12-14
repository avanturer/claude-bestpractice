"""What a Codex rollout says: the founder's words, and the account's rate limits.

Under Codex a hook's `transcript_path` names the thread's rollout, one JSON line per record,
`{timestamp, ordinal, type, payload}` (Codex 0.177, paginated history). The founder's words are the
`event_msg` records whose payload is `item_completed` with an item of type `UserMessage`: Codex
files there only what a person typed, having set aside the `<environment_context>` it writes as a
user message and the `<hook_prompt hook_run_id=...>` a Stop gate's block leaves (`HookPrompt`
items). So a `response_item` with role `user` is never read, nor an `AgentMessage`, nor any
line of a subagent's rollout, whose one user message the parent model wrote
(`session_meta.source` names it a subagent's). `prompt-capture` stays the record of a word; this
is the read-back `founder` does under Codex where it reads Claude Code's transcript.

The rate limits carry the time of the latest `token_count` sample, even in a resumed thread.

Every failure reads as nothing said: an unknown shape is no word and no limit.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Iterator

# How far into a rollout its `session_meta` is looked for: it is the first line, and carries the
# thread's base instructions.
_HEAD_BYTES = 4 * 1024 * 1024

_USER_MESSAGE = b'"UserMessage"'
_TOKEN_COUNT = b'"token_count"'


@dataclass(frozen=True)
class Said:
    """One message the founder typed: Codex's id for it, the turn it fell in, when, and its text."""

    ident: str
    turn: str
    at: float
    text: str


def said(rollout_path: str, lines: Iterator[bytes]) -> list[Said]:
    """The founder's messages among `lines` of the rollout at `rollout_path`, oldest first. None
    from a subagent's rollout."""
    if not rollout_path or a_subagents(rollout_path):
        return []
    found: list[Said] = []
    for raw in lines:
        if _USER_MESSAGE not in raw:
            continue
        message = _typed(_entry(raw))
        if message is not None:
            found.append(message)
    return found


def first(rollout_path: str) -> Iterator[Said]:
    """The founder's messages from the head of the rollout, oldest first, until `_HEAD_BYTES`."""
    if not rollout_path or a_subagents(rollout_path):
        return
    for raw in _head(rollout_path):
        if _USER_MESSAGE in raw:
            message = _typed(_entry(raw))
            if message is not None:
                yield message


def typed(raw: bytes) -> Said | None:
    """The founder's message one rollout line files, or None for any other line."""
    return _typed(_entry(raw)) if _USER_MESSAGE in raw else None


def interjected(messages: list[Said]) -> list[float]:
    """When the founder wrote into a turn already running: every message of a turn but its first."""
    turns: set[str] = set()
    moments: list[float] = []
    for message in messages:
        if message.turn and message.turn in turns:
            moments.append(message.at)
        turns.add(message.turn)
    return moments


def a_subagents(rollout_path: str) -> bool:
    """Is this the rollout of a thread another thread spawned? Read off its `session_meta`."""
    for raw in _head(rollout_path):
        entry = _entry(raw)
        if entry.get("type") != "session_meta":
            continue
        meta = entry.get("payload")
        if not isinstance(meta, dict):
            return False
        source = meta.get("source")
        return (isinstance(source, dict) and "subagent" in source) \
            or (isinstance(source, str) and source.startswith("subagent")) \
            or meta.get("thread_source") == "subagent"
    return False


def rate_limits(lines: Iterator[bytes]) -> dict[str, object]:
    """Keep the event time with its windows. A later token count can carry no sample at all."""
    from .founder import moment

    last: dict[str, object] = {}
    latest, now = 0.0, time.time()
    for raw in lines:
        if _TOKEN_COUNT not in raw:
            continue
        entry = _entry(raw)
        sample = _event(entry, "token_count").get("rate_limits")
        if not isinstance(sample, dict):
            continue
        at = moment(entry.get("timestamp"))
        if at and latest <= at <= now:
            windows = _windows(sample, at)
            if windows:
                latest, last = at, {"sampled_at": at, **windows}
    return last


def active_window(used: object, resets: object, at: float) -> bool:
    return (isinstance(used, (int, float)) and not isinstance(used, bool) and 0 <= used <= 100
            and isinstance(resets, (int, float)) and at < resets <= at + 7 * 86_400)


def _windows(sample: dict[str, object], at: float) -> dict[str, object]:
    windows: dict[str, object] = {}
    for name in ("primary", "secondary"):
        body = sample.get(name)
        if not isinstance(body, dict):
            continue
        minutes = body.get("window_minutes")
        used, resets = body.get("used_percent"), body.get("resets_at")
        if minutes not in (300, 10080) or not active_window(used, resets, at):
            continue
        key = "five_hour" if minutes == 300 else "seven_day"
        windows[key] = {"used_percentage": used, "resets_at": resets}
    return windows


def _event(entry: dict[str, Any], kind: str) -> dict[str, Any]:
    """The payload of an `event_msg` of this `kind`; {} for any other line."""
    payload = entry.get("payload")
    if entry.get("type") != "event_msg" or not isinstance(payload, dict) or payload.get("type") != kind:
        return {}
    return payload


def _typed(entry: dict[str, Any]) -> Said | None:
    payload = _event(entry, "item_completed")
    item = payload.get("item")
    if not isinstance(item, dict) or item.get("type") != "UserMessage":
        return None
    text = _text_of(item.get("content"))
    from .founder import moment

    at = moment(entry.get("timestamp"))
    if not text or not at:
        return None
    return Said(str(item.get("id") or f"at:{at:.3f}"), str(payload.get("turn_id") or ""), at, text)


def _text_of(content: Any) -> str:
    """A message's text parts, without the line end Codex on Windows adds: as `hookio` hands
    `prompt-capture` the prompt."""
    parts = content if isinstance(content, list) else []
    return "\n".join(str(part.get("text") or "") for part in parts
                     if isinstance(part, dict) and part.get("type") == "text").rstrip("\r\n")


def _entry(raw: bytes) -> dict[str, Any]:
    try:
        entry = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    return entry if isinstance(entry, dict) else {}


def _head(rollout_path: str) -> Iterator[bytes]:
    try:
        with open(rollout_path, "rb") as handle:
            read = 0
            for raw in handle:
                read += len(raw)
                if read > _HEAD_BYTES:
                    return
                yield raw
    except (OSError, TypeError, ValueError):
        return
