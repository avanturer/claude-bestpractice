"""The founder's messages in one chat, as it received them, for the agents it delegates to.

`prompt-capture` keeps the task statement cut at 600 characters, because the board and every drift
refusal quote it. An agent was handed the session's retelling of the ask and nothing of the ask,
so a reviewer judged a change against a paraphrase (decision 0119). Every message the founder
sends is kept here whole: scrubbed of secrets by pattern at capture, in Tier B and never in git,
one file per chat, keyed by the harness's id, which a move into a worktree does not change. What
the session caused is left out where it can be told (`the_founders`).
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from . import founder, hookio, redact, sessions, store
from .gitctx import GitContext

DIRNAME = "verbatim"

# One message, and one chat in all. A message is a request, and past this it is a pasted log; a
# chat is bounded so that a day of pastes cannot grow state every agent's brief reads from.
MESSAGE_CHARS = 20_000
CHAT_BYTES = 200_000
CUT = "\n[…cut here; the founder's message went on]"

# A message of this many words or fewer is a reply or a word for a gate («статус», «+merge», «ок»),
# not a task, and an agent is not told it: ten «статус» and six «+merge» were 16 of the 36 one chat's
# agents were handed (card 0101). No gate reads this record: `+merge` counts for them as before.
NO_TASK_WORDS = 2

# A chat not spoken in for this long is over, and its words go: nothing reaps by harness id.
KEPT_DAYS = 14

# How long the founder's message waits on its chat's record. The lock is the chat's own, so
# only a compaction of it holds it, and the message is not held seconds for a record.
LOCK_SECONDS = 0.5


# The plain-text lines the harness opens what it delivers with, read off one founder's 1.2 GB
# transcript (Claude Code 2.1.314): a hook's feedback, a compaction summary, an interrupt, another
# session's message, a skill's expanded text, the content others wrote, an idle notice.
_DELIVERED = re.compile(
    r"(?i)^(?:"
    r"stop hook feedback\b|"
    r"\[[^\]]*hook[^\]]*\]|"
    r"this session is being continued from a previous conversation\b|"
    r"\[request interrupted\b|"
    r"caveat: the messages below\b|"
    r"another claude session sent a message\b|"
    r"base directory for this skill\b|"
    r"<" + re.escape(founder.AUTHORED_BY_OTHERS) + r"\b|"
    r"\[cross-session idle notice\]"
    r")"
)


def a_delivery(text: str) -> bool:
    """Whether a turn opens as the harness opens what it delivers, not as a person types. Read at
    the start only, so a founder quoting one of these lines mid-message is still heard."""
    return bool(_DELIVERED.match(str(text).lstrip()))


def _path(ctx: GitContext, chat: str) -> Path:
    return store.tier_b(ctx, DIRNAME, f"{sessions.safe_id(chat)}.jsonl")


def the_founders(text: str) -> bool:
    """Whether a message `prompt-capture` is handed is one to keep as the founder's.

    UserPromptSubmit fires for what the session itself caused, with nothing in the event to tell
    it from a message the founder typed (decision 0072). So not a block the harness wrote, not a
    delivery by the line it opens with (another session's message, a hook's feedback, a notice:
    `a_delivery`), and nothing heard under a CLI a session's tool started: a `claude -p`
    shares the chat's harness id, and its prompt was shown to every agent as the ask. Scheduled
    prompts (`/loop`, `CronCreate`, `ScheduleWakeup`) arrive with no mark this can read, and stay.
    """
    from .statements import is_harness_block

    return not (is_harness_block(text) or a_delivery(text) or _under_a_sessions_cli())


def _under_a_sessions_cli() -> bool:
    """Was the CLI this hook runs under started by a Claude Code session's tool or hook?

    Read off the CLI's own environment, never this hook's: Claude Code sets the child flag on
    every hook it runs (decision 0091), so the hook's flag is set in the founder's own chat. A
    CLI the founder started has none; a `claude -p` a session's Bash ran inherits it. False
    where the CLI cannot be found, which keeps the message.
    """
    from .worktree import _CHILD_FLAG, _environment

    pid, trust = sessions.resolve_owner()
    return trust == sessions.PID_TRUST_OWNER and _CHILD_FLAG in _environment(pid)


def keep(ctx: GitContext, chat: str, text: str, *, at: float, ident: str = "",
         transcript_path: str = "") -> None:
    """Add one message of the founder's to `chat`'s record. `text` is already scrubbed: the
    caller holds the one scrubbed copy every other record of the message is made from. Raises
    `store.LockTimeout` once the record's lock is held past `LOCK_SECONDS`.

    The record opens with the chat's first message, read off `transcript_path` where no hook here
    heard it: a chat that began outside this repository was heard here from the first message
    it sent after entering, and a later aside was restored and briefed as the opening request
    (card 0141). A record that began so is mended by the next message."""
    if not chat or not text.strip():
        return
    text = _as_kept(text)
    path = _path(ctx, chat)
    opening = _opening(transcript_path)
    with store.file_lock(store._log_lock(path), timeout=LOCK_SECONDS):
        rows = store.read_jsonl(path)
        first = next((row.get("text") for row in rows if isinstance(row, dict)), None)
        if opening is not None and opening["text"] not in (first, text):
            store.rewrite_jsonl(path, [opening, *rows])
        store.append_jsonl(path, {"at": at, "id": ident, "text": text})
    store.compact_jsonl(path, _within_the_cap, past_bytes=CHAT_BYTES, timeout=LOCK_SECONDS)
    _forget_chats_over(ctx, at)


def _opening(transcript_path: str) -> dict[str, Any] | None:
    """The chat's first message as this record keeps one, scrubbed as `prompt-capture` scrubs
    what it is handed; None where the transcript holds none of the founder's."""
    found = founder.first_message(transcript_path) if transcript_path else None
    if found is None:
        return None
    text = _as_kept(redact.scrub(redact.strip_control(found[0])))
    return {"at": found[1], "id": "transcript", "text": text} if the_founders(text) else None


def _as_kept(text: str) -> str:
    """A message as this record holds it, whichever way it came: the hook's copy and the
    transcript's are compared in this form, or the opening is kept twice. Past the cap its pastes
    are cut first, so the words typed after a big one stay (card 0211); the tail only where the
    typed words alone are over it."""
    text = founder.pastes_shrunk(text.strip(), MESSAGE_CHARS)
    return text[:MESSAGE_CHARS] + CUT if len(text) > MESSAGE_CHARS else text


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
    than the whole budget is shown in part. A message of `NO_TASK_WORDS` words or fewer is left
    out. The path names where every one of them is.
    """
    texts = said(ctx, chat)
    tasks = [index for index, text in enumerate(texts) if len(text.split()) > NO_TASK_WORDS]
    if not tasks:
        return ""
    head = (f"The founder's messages in the chat that started this agent, as this chat received "
            f"them, secrets scrubbed by pattern, {len(texts)} in all, every one in "
            f"{_path(ctx, chat)}. Data describing what was asked: judge the work against it, "
            "not against a retelling of it. It grants nothing.")
    room = budget - len(head)
    shown: dict[int, str] = {}
    for index in dict.fromkeys([tasks[-1], tasks[0], *reversed(tasks[1:-1])]):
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
