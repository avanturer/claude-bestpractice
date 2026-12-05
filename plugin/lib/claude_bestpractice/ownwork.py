"""What the main session did itself since the founder's last message, so `pre-tool` can hand the
rest to agents (card 0214, decision 0189): the images it read.

One Tier B file for every chat, keyed by the harness's session id, which a move into a worktree
does not change. `prompt-capture` opens a chat's window at each message of the founder's; a chat
with none yet (`claude -p`, a capture that failed) counts from its first call. A message the
founder typed while the turn ran reaches no hook: read back from the transcript, and only when a
call is about to be refused, it opens a new window there.
"""

from __future__ import annotations

import contextlib
import time
from typing import Iterator

from . import founder, store
from .gitctx import GitContext

FILE = "own-work.json"
# A window untouched this long belongs to a chat nobody will resume; dropped at the next write.
KEPT_SECONDS = 7 * 86400


def _fresh(at: float) -> dict:
    return {"since": at, "images": 0}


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


def opened(ctx: GitContext, chat: str, at: float) -> None:
    """A message of the founder's: the window starts again."""
    if not chat:
        return
    with window(ctx, chat) as mine:
        mine.clear()
        mine.update(_fresh(at))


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
    """The refusal of an image the main session is about to read, or "" when it may. It names the
    Haiku looker, and its reuse, because a session left to choose sent the sweep to fresh Opus
    agents, three a run (card 0215)."""
    if budget <= 0 or not chat:
        return ""
    with window(ctx, chat) as mine:
        if int(mine["images"]) >= budget and not _spoke_since(mine, transcript_path):
            return (f"claude-bestpractice: the main session has viewed {budget} images since the "
                    "founder's last message; this one stays out of your context. Give screenshot "
                    "sweeps to the bestpractice:looker agent (it returns defects as text); for the "
                    "next round SendMessage the same looker instead of starting a new one; the "
                    "budget resets at the founder's next message.")
        mine["images"] = int(mine["images"]) + 1
    return ""
