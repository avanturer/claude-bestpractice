"""The main session's prompt cache kept warm while its agents work.

A main session that ends its turn to wait on background agents can sit idle past the hour its prompt cache
lives, and the turn their report wakes writes the whole context again: in the Real City chat four waits of over
an hour re-wrote ~400k tokens each, about $6.5 a time, $26 in all, 30% of the main session's spend, and Claude
Code's own idle compaction fired in none of them. One request read at ~55 minutes refreshes that hour for
$0.1-0.34.

So the Stop gate after the turn, once it has decided to let the turn end in silence, waits: in `STEP` steps
until `WINDOW` after the Stop, then wakes the session (exit 2) with one line to say and nothing to do. It gives
up at once, silently, when the founder speaks or the session goes on (which also retires an older wait of the
same chat), when the chat's Claude Code is gone, or when too little of the window is left. It never waits under
Codex (no `asyncRewake`), in a `claude -p` that holds its turn for the hook, where the plugin stands down, or
after `MOST_IN_A_ROW` wakes with nothing else in between. A process bounded by the hook's timeout that ends on
any activity, not a daemon.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import time
from typing import Any

from claude_bestpractice import claude_process, config, founder, hookio, quick

# How often the wait looks for the founder, the session and the CLI, and how long after the Stop it wakes the
# session: under the hour the prompt cache lives, with a step to spare.
STEP = 60.0
WINDOW = 55 * 60.0
# Wakes in a row, each with nothing but the wake between, after which a chat is let go cold: four cover the
# better part of four hours.
MOST_IN_A_ROW = 4
# Tier B, one file per chat: how many wakes in a row it has had.
DIRNAME = "keepalive"
# What the wake says, and what the transcript carries of it once it has woken the session.
MARK = "Prompt-cache keep-alive:"
# The clock and the wait, put here for a test to run the window in seconds.
now = time.time
sleep = time.sleep


def wake_text(agents: int, language: str) -> str:
    """The one instruction a wake carries: a fixed line, in words that ask for no work."""
    language = language or "the founder's language"
    return f"{MARK} {agents} agents still running. Do nothing — no tool calls; one short line in {language}, end the turn."


def hold(raw: dict[str, Any], agents: int, *, stopped_at: float, offset: int, since: float) -> None:
    """Wait for this Stop's chat and wake it before its cache expires; return where it should not wait or
    something else happened first. `offset` and `since` are the transcript's size and the time when the
    hook began, so the founder's word said while the gate ran counts too."""
    event = hookio.HookEvent(raw)
    mark = _may_wait(event, agents)
    cli = claude_process.cli_of_this_process() if mark else 0
    deadline = stopped_at + WINDOW
    if not cli or deadline - now() < STEP:
        return
    listening = founder.Listener(event.transcript_path, after_the_turn=True, offset=offset, since=since)
    if _interrupted(listening, cli, deadline):
        return
    wakes = _count(mark) + 1
    with contextlib.suppress(OSError):
        os.makedirs(os.path.dirname(mark), exist_ok=True)
        with open(mark, "w", encoding="utf-8") as handle:
            json.dump({"wakes": wakes, "at": now()}, handle)
    sys.stderr.write(wake_text(agents, quick.founders_language(event.cwd)) + "\n")
    sys.stderr.flush()
    raise SystemExit(2)


def _may_wait(event: hookio.HookEvent, agents: int) -> str:
    """Where this chat's wakes in a row are counted, when this Stop may wait at all; "" where it may not."""
    chat = str(event.raw.get("session_id") or "")
    common = quick.common_dir(event.cwd or os.getcwd())
    if hookio.codex() or not (agents and chat and common and event.transcript_path):
        return ""
    mark = _mark(common, chat)
    return "" if _held_back(mark, event) else mark


def _held_back(mark: str, event: hookio.HookEvent) -> bool:
    """Whether a wait this chat could have is not waited: a fifth wake in a row, the plugin standing down, or a
    `claude -p` that holds its turn for this hook."""
    return _in_a_row(mark, event.transcript_path) >= MOST_IN_A_ROW or not _enforcing(event.cwd) \
        or hookio._the_cli_waits()


def _interrupted(listening: founder.Listener, cli: int, deadline: float) -> bool:
    """Wait in `STEP` steps until `deadline`: True as soon as the founder or the session is heard or the chat's
    Claude Code is gone, False once the deadline is reached."""
    while not (listening.heard() or claude_process.cli_of_this_process() != cli):
        left = deadline - now()
        if left <= 0:
            return False
        sleep(min(STEP, left))
    return True


def _enforcing(cwd: str) -> bool:
    try:
        return bool(config.enforcing(hookio.repo(cwd))[0])
    except Exception:  # noqa: BLE001 - out of a repository, or unreadable: never wait
        return False


def _mark(common: str, chat: str) -> str:
    return os.path.join(common, quick.TIER_B_DIRNAME, DIRNAME, re.sub(r"[^\w.-]", "_", chat))


def _count(mark: str) -> int:
    """The wakes `mark` counts; 0 for none or one that cannot be read."""
    try:
        with open(mark, encoding="utf-8") as handle:
            kept = json.load(handle)
    except (OSError, ValueError):
        return 0
    wakes = kept.get("wakes") if isinstance(kept, dict) else None
    return wakes if isinstance(wakes, int) and wakes > 0 else 0


def _in_a_row(mark: str, transcript_path: str) -> int:
    """The wakes this chat has had in a row: what the mark counts while the turn this Stop ends began with a
    wake, else 0, the mark then forgotten."""
    wakes = _count(mark)
    if wakes and _began_with_a_wake(transcript_path):
        return wakes
    with contextlib.suppress(OSError):
        os.remove(mark)
    return 0


def _began_with_a_wake(transcript_path: str) -> bool:
    """Whether the last thing that started a turn of this chat is a wake of this module's: a line that is not
    the model's and carries `MARK`, found before any message, queued or typed, that does not."""
    for line in reversed(quick.tail_lines(transcript_path)):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get("type") == "assistant" or row.get("isSidechain"):
            continue
        if MARK in line:
            return True
        if _starts_a_turn(row):
            return False
    return False


def _starts_a_turn(row: dict) -> bool:
    """A message that gives the session a turn: one queued, or a user row with words, not a tool's result."""
    if row.get("type") == "queue-operation":
        return row.get("operation") == "enqueue"
    message = row.get("message")
    if row.get("type") != "user" or not isinstance(message, dict):
        return False
    content = message.get("content")
    if isinstance(content, str):
        return bool(content.strip())
    return isinstance(content, list) and any(
        isinstance(block, dict) and block.get("type") == "text" for block in content)
