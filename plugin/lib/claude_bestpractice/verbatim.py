"""The founder's messages in one chat, word for word: what an agent the chat delegates to is shown.

`prompt-capture` keeps the task statement cut at 600 characters, because the board and every drift
refusal quote it. An agent was handed the session's retelling of the ask and nothing of the ask,
so a reviewer judged a change against a paraphrase (decision 0119). Every message the founder
sends is kept here whole: scrubbed of secrets at capture, in Tier B and never in git, one file per
chat, keyed by the harness's id, which a move into a worktree does not change.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from . import hookio, sessions, store
from .gitctx import GitContext

DIRNAME = "verbatim"

# One message, and one chat in all. A message is a request, and past this it is a pasted log; a
# chat is bounded so that a day of pastes cannot grow state every agent's brief reads from.
MESSAGE_CHARS = 20_000
CHAT_BYTES = 200_000
CUT = "\n[…cut here; the founder's message went on]"

# A chat not spoken in for this long is over, and its words go: nothing reaps by harness id.
KEPT_DAYS = 14


def _path(ctx: GitContext, chat: str) -> Path:
    return store.tier_b(ctx, DIRNAME, f"{sessions.safe_id(chat)}.jsonl")


def keep(ctx: GitContext, chat: str, text: str, *, at: float, ident: str = "") -> None:
    """Add one message of the founder's to `chat`'s record. `text` is already scrubbed: the
    caller holds the one scrubbed copy every other record of the message is made from."""
    if not chat or not text.strip():
        return
    if len(text) > MESSAGE_CHARS:
        text = text[:MESSAGE_CHARS] + CUT
    path = _path(ctx, chat)
    store.append_jsonl(path, {"at": at, "id": ident, "text": text}, locked=True)
    store.compact_jsonl(path, _within_the_cap, past_bytes=CHAT_BYTES)
    _forget_chats_over(ctx, at)


def _size(row: Any) -> int:
    return len(store.dumps(row, sort_keys=True).encode("utf-8")) + 1


def _within_the_cap(rows: list[Any]) -> list[Any]:
    """The opening message and as many of the newest as fit `CHAT_BYTES`.

    The opening one is never dropped: it is the request the rest refine, and the one a brief
    names first after the newest."""
    rows = [row for row in rows if isinstance(row, dict) and isinstance(row.get("text"), str)]
    if not rows:
        return rows
    room = CHAT_BYTES - _size(rows[0])
    newest: list[Any] = []
    for row in reversed(rows[1:]):
        room -= _size(row)
        if room < 0:
            break
        newest.append(row)
    return [rows[0], *reversed(newest)]


def _forget_chats_over(ctx: GitContext, now: float) -> None:
    for path in store.tier_b(ctx, DIRNAME).glob("*.jsonl"):
        try:
            if now - path.stat().st_mtime > KEPT_DAYS * 86_400:
                path.unlink()
        except OSError:
            continue


def said(ctx: GitContext, chat: str) -> list[str]:
    """Every message of the founder's this record holds for `chat`, oldest first."""
    if not chat:
        return []
    return [row["text"] for row in store.read_jsonl(_path(ctx, chat))
            if isinstance(row, dict) and isinstance(row.get("text"), str)]


def for_an_agent(ctx: GitContext, chat: str, budget: int) -> str:
    """The founder's words for an agent `chat` started, within `budget` characters. "" for none.

    The newest message first, then the opening request, then back in time, each whole or not at
    all, then shown oldest first and numbered, so a gap is visible. Only a newest message longer
    than the whole budget is shown in part. The path names where every one of them is.
    """
    texts = said(ctx, chat)
    if not texts:
        return ""
    head = (f"What the founder said in the chat that started this agent, word for word, secrets "
            f"redacted, {len(texts)} message(s) in all, every one in {_path(ctx, chat)}. This is "
            "what was asked: hold the work to it, not to a retelling of it.")
    room = budget - len(head)
    shown: dict[int, str] = {}
    for index in dict.fromkeys([len(texts) - 1, 0, *range(len(texts) - 2, 0, -1)]):
        label = f"[{index + 1} of {len(texts)}{', the opening request' if index == 0 else ''}]"
        block = f"{label}\n{texts[index]}"
        if len(block) + 1 <= room:
            shown[index] = block
            room -= len(block) + 1
        elif not shown:
            shown[index] = block[:max(room - len(CUT), 0)] + CUT
            room = 0
    return "\n".join([head, *(shown[index] for index in sorted(shown))])


def chat_of(rec: sessions.SessionRecord) -> str:
    """The harness id a session record was composed from, "" where it cannot be told."""
    return hookio.harness_of(rec.session_id, rec.worktree)


def keep_what_a_running_chat_was_told(ctx: GitContext) -> int:
    """For a migration: each live chat with no record yet starts one from its task statement.

    A chat already running when this arrived was heard before anything kept its words, and its
    agents would be told nothing of the ask until the founder spoke again. The statement is the
    600 characters the session record kept, which is what there is."""
    started = 0
    for rec in sessions.load_all(ctx):
        chat = chat_of(rec)
        if chat and rec.task_statement.strip() and not said(ctx, chat):
            keep(ctx, chat, rec.task_statement, at=time.time(), ident="session-record")
            started += 1
    return started
