"""What the main session did itself since the founder's last message, so `pre-tool` can hand the
rest to agents (card 0214, decision 0189): the images it read, and the code files it wrote.

One Tier B file for every chat, keyed by the harness's session id, which a move into a worktree
does not change. `prompt-capture` opens a chat's window at each message of the founder's; a chat
with none yet (`claude -p`, a capture that failed) counts from its first call. A message the
founder typed while the turn ran reaches no hook: read back from the transcript, and only when a
call is about to be refused, it opens a new window there.
"""

from __future__ import annotations

import contextlib
import re
import time
from typing import Iterator

from . import founder, store
from .gitctx import GitContext

FILE = "own-work.json"
# A window untouched this long belongs to a chat nobody will resume; dropped at the next write.
KEPT_SECONDS = 7 * 86400
# The founder's own word that this message is the session's to do by hand (founder-defaults,
# "Solo when the founder says so"). Whole words: «самый» and «сама» say nothing of the kind.
_SOLO = re.compile(r"(?<!\w)(?:сам|без\s+агентов)(?!\w)", re.IGNORECASE)
_NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
            "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
            "eighteen", "nineteen")


def solo(text: str) -> bool:
    """Whether the founder's message says the session does this one itself."""
    return bool(_SOLO.search(text or ""))


def _fresh(at: float, alone: bool = False) -> dict:
    return {"since": at, "solo": alone, "images": 0, "files": [], "refused_at": 0}


@contextlib.contextmanager
def window(ctx: GitContext, chat: str) -> Iterator[dict]:
    """The chat's window, read and written back under the file's lock; windows a week old go."""
    now = time.time()
    with store.guarded_json(store.tier_b(ctx, FILE), default={}) as box:
        held = box[0] if isinstance(box[0], dict) else {}
        held = {key: value for key, value in held.items()
                if isinstance(value, dict) and now - float(value.get("since") or 0) < KEPT_SECONDS}
        mine = {**_fresh(now), **held.get(chat, {})}
        held[chat] = mine
        box[0] = held
        yield mine


def opened(ctx: GitContext, chat: str, at: float, text: str) -> None:
    """A message of the founder's: the window starts again, exempt when it says «сам»."""
    if not chat:
        return
    with window(ctx, chat) as mine:
        mine.clear()
        mine.update(_fresh(at, solo(text)))


def _spoke_since(mine: dict, transcript_path: str) -> bool:
    """Whether the founder wrote into the running turn since the window opened; if so, a new one
    opens at that message."""
    latest = max(founder.interjected(transcript_path), default=0.0)
    if latest <= float(mine.get("since") or 0):
        return False
    mine.clear()
    mine.update(_fresh(latest))
    return True


def looked(ctx: GitContext, chat: str, budget: int, transcript_path: str) -> str:
    """The refusal of an image the main session is about to read, or "" when it may."""
    if budget <= 0 or not chat:
        return ""
    with window(ctx, chat) as mine:
        if int(mine["images"]) >= budget and not _spoke_since(mine, transcript_path):
            return (f"claude-bestpractice: the main session has viewed {budget} images since the "
                    "founder's last message; this one stays out of your context. Give screenshot "
                    "sweeps to an agent that views them and returns defects as text with paths; "
                    "the budget resets at the founder's next message.")
        mine["images"] = int(mine["images"]) + 1
    return ""


def _ordinal(n: int) -> str:
    tail = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{tail}"


def _due(mine: dict, paths: list[str], every: int) -> int:
    """The multiple of `every` these paths bring the window's count to, not yet refused; else 0."""
    files = list(mine["files"])
    new = [path for path in dict.fromkeys(paths) if path not in files]
    mark = (len(files) // every + 1) * every
    return mark if new and len(files) + len(new) >= mark > int(mine["refused_at"]) else 0


def _handed_to_agents(mark: int, every: int) -> str:
    rest = _NUMBERS[every - 2] if 2 <= every <= len(_NUMBERS) + 1 else str(every - 1)
    return (f"claude-bestpractice: {_ordinal(mark)} code file this session wrote itself since the "
            "founder's last message. What ships is an agent's: hand the rest to "
            "bestpractice:implementer and merge its branch; sent again, this write goes through, "
            f"and so do the next {rest}.")


def wrote(ctx: GitContext, chat: str, paths: list[str], every: int, transcript_path: str) -> str:
    """The refusal of a write that brings the code files the main session wrote itself to a
    multiple of `every`, refused once at each; "" when the write goes, and it is counted."""
    if every <= 0 or not chat or not paths:
        return ""
    with window(ctx, chat) as mine:
        if mine.get("solo"):
            return ""
        mark = _due(mine, paths, every)
        if mark and _spoke_since(mine, transcript_path):
            mark = _due(mine, paths, every)
        if mark:
            mine["refused_at"] = mark
            return _handed_to_agents(mark, every)
        mine["files"] = list(dict.fromkeys([*mine["files"], *paths]))
    return ""
