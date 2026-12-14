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

The rate limits are those of the last `token_count` event, as the status line bridge hands
Claude Code's to `limits.record`.

Every failure reads as nothing said: an unknown shape is no word and no limit.
"""

from __future__ import annotations

import json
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


def rate_limits(lines: Iterator[bytes]) -> dict[str, Any]:
    """The last `token_count`'s rate limits in the shape Claude Code hands the status line,
    `{"rate_limits": {"five_hour": ..., "seven_day": ...}}`; {} where none is written."""
    last: dict[str, Any] = {}
    for raw in lines:
        if _TOKEN_COUNT in raw:
            last = _rate_limits_of(_event(_entry(raw), "token_count")) or last
    windows: dict[str, Any] = {}
    for name in ("primary", "secondary"):
        body = last.get(name)
        if not isinstance(body, dict):
            continue
        minutes = body.get("window_minutes")
        # Codex names its windows by length: five hours, and the week Claude Code calls seven days.
        key = "five_hour" if isinstance(minutes, (int, float)) and minutes < 24 * 60 else "seven_day"
        windows[key] = {"used_percentage": body.get("used_percent"), "resets_at": body.get("resets_at")}
    return {"rate_limits": windows} if windows else {}


def _rate_limits_of(payload: dict[str, Any]) -> dict[str, Any]:
    found = payload.get("rate_limits")
    return found if isinstance(found, dict) else {}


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
