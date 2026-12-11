"""The founder's own word: heard as they send it, and read back from where the harness wrote it.

`prompt-capture` hears a message when it starts a turn. One sent while the session is working,
typed in the terminal or sent from the phone, is folded into the running turn at the next tool
result, and no hook fires for it. The founder sent `+merge` that way three times in a row; it
was never recorded, and every merge after it was refused as if they had said nothing (#251).

The harness writes every message it delivers into the session's transcript, and marks who it
came from. So a gate that is about to refuse for want of the founder's word reads the
transcript first (`catch_up`), and records what it finds exactly as `prompt-capture` records
what it hears (`heard`): one road for the word, whichever door it came in by. The third door is
an `AskUserQuestion` dialog, whose answer is a tool result `pr-opened` hears and the transcript
reader never reads (`answered_in_a_dialog`, decision 0094).

Only what a person sent counts: a `user` entry or a queued message the harness marks as a
human's, never a sidechain, a meta entry, a task notification or another agent's report. Of
that, only what they typed themselves (`founders_word`), never what they pasted or quoted. And
the transcript is theirs alone to write: `pre-tool` refuses a session's write to it.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterator, TypeVar

from . import config, hostos, inbox, redact, store
from .gitctx import GitContext

_Found = TypeVar("_Found")

# Every word heard, from either door: its identity, when it was said, whose chat, what it
# allowed. And one baseline row, the moment this log began.
WORDS = "founder-words.jsonl"
_LOCK = "founder-words.lock"

# The same word, heard by `prompt-capture` and read back from the transcript, when the two
# cannot be matched by the prompt id: the hook runs as the message is submitted, and the
# harness stamps its entry within a second or two of that.
_SAME_WORD_SECONDS = 30.0

# What of a transcript is read: the end of it, where a word that is still owed lives. A long
# session's transcript runs to tens of megabytes, and this runs on a refusal path.
_MOST_BYTES = 64 * 1024 * 1024

# A line worth decoding at all. Nearly none are, and this keeps a large transcript cheap: one
# holding a word, or a message sent into a running turn, whose moment no hook records.
_A_LITERAL = re.compile(rb"(?i)\+(?:" + config.ANY_APPROVAL_WORD.encode() + rb")")
_QUEUED = b'"queued_command"'


# ---------------------------------------------------------------------------------------------
# What the founder typed themselves, out of what reached the session as their message.

# The harness's elements other modules read for what they MEAN, not to strip them: a slash
# command's name and what was typed after it, a background task's report and its ids, and the
# marker that what follows was written by others. Import these; spelling one again elsewhere
# is the second list #441 came from, and a test sweeps the code for it.
COMMAND_NAME = "command-name"
COMMAND_ARGS = "command-args"
TASK_NOTIFICATION = "task-notification"
TASK_ID = "task-id"
TOOL_USE_ID = "tool-use-id"
AUTHORED_BY_OTHERS = "artifact-content-authored-by-others"

# The one element of the harness's that wraps what the founder pasted, and so holds their own
# words: never stripped, and read as quoted where a grant is looked for (`outside_markup`).
PASTED = "pasted_content"

# Blocks the harness is known to write: taken off wherever they stand, and an opener of one that
# nothing closes takes the rest of its line (`strip_envelopes`). What is harness text at all is
# decided by the name's shape (`harness_element`), which no new block of the harness's has to be
# added to: `browser_instruction` was on no list, and became the task, a card and a decision
# draft (#441). A shaped name not listed here goes only from the opening or closing run of a
# message, since the founder's own prompt XML is shaped the same (`<final_answer>`).
ENVELOPES = (
    "ide_opened_file", "ide_selection", "ide_diagnostics", "system-reminder",
    "background-task", COMMAND_NAME, "command-message", "local-command-stdout",
    TASK_NOTIFICATION, "github-webhook-activity", "untrusted_external_data",
    COMMAND_ARGS, "local-command-caveat", "browser_instruction",
)

# A name the way the harness names its elements: lowercase words joined by `-` or `_`
# (`task-notification`, `ide_opened_file`), as every one met in 1,025 real transcripts was.
# The founder's own tags were one word (`<config>`, `<response>`) or a placeholder nobody
# closes (`<your-topic>`), and neither is taken for the harness's.
_HARNESS_NAME = re.compile(r"[a-z][a-z0-9]*(?:[-_][a-z0-9]+)+")


def harness_element(name: str) -> bool:
    """Is an element of this name one the harness wrote around the founder's message?"""
    if name.lower() == PASTED:
        return False
    return name.lower() in _KNOWN or bool(_HARNESS_NAME.fullmatch(name))

# Elements by any name, the way the harness writes them — including the pasted-content
# marker, whose closing tag carries the same `id="…"` its opening one does.
_OPENING_TAG = re.compile(r"<([A-Za-z][\w:.-]*)\b[^>]*>")
_CLOSING_TAG = re.compile(r"</([A-Za-z][\w:.-]*)\b[^>]*>")

# Claude Code wraps a collapsed paste in these when it marks pasted text for the model, and
# a paste is not something the founder typed. With the harness's own blocks, the names whose
# opener takes the rest of the message along when nothing closes it.
_UNCLOSED_TAKES_THE_REST = {name.lower() for name in (*ENVELOPES, PASTED)}
_KNOWN = {name.lower() for name in ENVELOPES}

# The name every message of this plugin opens with, colon or not.
_OUR_NAME = "claude-bestpractice"

# A fenced block, opened and closed by the same run of backticks or tildes.
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")

# A unified-diff hunk header, which says how many lines of each side follow it.
_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def outside_markup(text: str) -> str:
    """The text with every element taken out, each one to the LAST tag that could close it.

    The widest reading, on purpose. The harness puts whatever a background task printed
    inside `<task-notification>`, so a result that printed `</task-notification>` and then
    `+merge` closed the block early for any reader that stops at the first closing tag —
    and the line after it was recorded as the founder's acceptance. What the harness wraps
    is never the founder's typing however it nests, so nothing inside the outermost reading
    of an element counts. Linear: every closing tag is found once.
    """
    last_close = {found.group(1).lower(): found for found in _CLOSING_TAG.finditer(text)}
    kept: list[str] = []
    cursor = 0
    for opening in _OPENING_TAG.finditer(text):
        if opening.start() < cursor:
            continue
        name = opening.group(1).lower()
        closing = last_close.get(name)
        if closing is not None and closing.start() > opening.start():
            end = closing.end()
        elif name in _UNCLOSED_TAKES_THE_REST:
            end = len(text)
        else:
            continue
        kept.append(text[cursor:opening.start()])
        cursor = end
    kept.append(text[cursor:])
    return "".join(kept)


def _outside_fences(text: str) -> str:
    """The lines outside fenced code blocks. A fence nobody closed runs to the end.

    Split on the newline alone, here and in the two readers below, so what counts as a line
    for them is what counts as one for the literal itself: a `\\r` or a U+2028 before `+merge`
    has never made it a line of its own.
    """
    kept: list[str] = []
    fence = ""
    for line in text.split("\n"):
        found = _FENCE.match(line)
        if fence:
            if found and found.group(1)[0] == fence[0] and len(found.group(1)) >= len(fence):
                fence = ""
        elif found:
            fence = found.group(1)
        else:
            kept.append(line)
    return "\n".join(kept)


def _outside_hunks(text: str) -> str:
    """The lines outside unified-diff hunks, each hunk as long as its header says.

    An added line of a diff is `+` and its text, so a pasted diff of a file holding the line
    `merge` carried a `+merge` line. The header's counts end the hunk; a line no diff could
    hold ends it sooner, because a paste gets cut.
    """
    kept: list[str] = []
    left = (0, 0)
    for line in text.split("\n"):
        left, inside = _through_a_hunk(line, left)
        if not inside:
            kept.append(line)
    return "\n".join(kept)


def _through_a_hunk(line: str, left: tuple[int, int]) -> tuple[tuple[int, int], bool]:
    """How many lines of each side a hunk has left after `line`, and whether `line` is its."""
    old, new = left
    bare = line.rstrip("\r")
    if (old > 0 or new > 0) and (not bare or bare[0] in " +-\\"):
        mark = bare[:1] or " "
        return (old - (mark in " -"), new - (mark in " +")), True
    header = _HUNK.match(line)
    if header:
        return (int(header.group(1) or 1), int(header.group(2) or 1)), True
    return (0, 0), False


def _what_follows_our_voice(text: str) -> str:
    """After a message of this plugin's, only the lines of the founder's word that END it.

    Every message this plugin writes ends in words of its own, never in something it quoted,
    and its middle can quote a path, a command or the task statement — any of which a session
    can put a `+merge` line into. So the run of literal lines closing the message is the
    founder's, added below what they pasted, and everything above it is taken as ours.
    Dropping the whole message instead ignored a founder who pasted a refusal and wrote
    `+merge` under it, and told them nothing.
    """
    closing: list[str] = []
    for line in reversed(text.rstrip().split("\n")):
        if line.strip() and not config.only_the_founders_word(line):
            break
        closing.append(line)
    return "\n".join(reversed(closing))


def founders_word(prompt: str) -> str:
    """The part of a message a grant may be read from: what the founder typed themselves.

    Not what the harness wrapped around it, not a fenced block or a diff they pasted, and
    not this plugin's own voice — each of those carries lines nobody meant as consent, and
    the grant is the one thing the gated session must never be able to write (decision
    0010). Read from the message as it arrived, before any envelope was stripped: stripping
    first is what let a block's early closing tag cut it in two.
    """
    typed = _outside_hunks(_outside_fences(outside_markup(prompt)))
    if typed.strip().startswith((_OUR_NAME, *inbox.MARKERS)):
        return _what_follows_our_voice(typed)
    return typed


# The harness wraps things into the prompt that the founder did not type. `ide_opened_file`
# says so itself — "This may or may not be related to the current task" — and it carries a
# path, which is the one thing `prompt-capture` mines a prompt for: a block naming
# `/tmp/readonly/Bash tool output (aeqikl)` became the whole task scope, and every genuine
# project file was drift. `<task-notification>` became the task and was quoted back at a
# session whose 136 changed files were then all drift (#118), and `<browser_instruction>`
# became the task, a card's title and a decision draft (#441), each because a list of names
# did not hold it yet. So the name's shape decides (`harness_element`), and a founder's own
# XML is left to be read: one-word tags, a pasted block whole, and a shaped name in the middle
# of their words (`<final_answer>` in a prompt template).
_A_TAG = re.compile(r"<(/?)([A-Za-z][\w:.-]*)\b[^>]*>")


def strip_envelopes(text: str, *, stored: bool = False) -> str:
    """The message without what the harness wrapped around it: what the founder typed.

    The one reader every record of the founder's words goes through — the task statement, a
    card opened from a message, the words kept for agents, the checkpoint, a decision draft.
    Never touched: anything between `<pasted_content …>` and its closing tag (an unclosed one:
    to the end), which is the founder's paste, whatever names are in it. Outside a paste:

    - a block the harness is known to write (`ENVELOPES`) goes wherever it stands. One nothing
      closes takes the rest of its line; with `stored`, opening the message, it takes the rest:
      a record stored before 2.26 was cut inside the block (the task statement kept 600
      characters, a draft 1,000), so nothing in it is theirs. Live text is whole, and
      `<system-reminder> keeps showing` typed first is a line of theirs to lose, not a message;
    - any other harness-shaped name (`harness_element`) goes only from the run of elements and
      whitespace that opens or closes the message, which is where the harness puts its blocks
      (#441): in the middle of the founder's words, `<final_answer>` is their prompt's. An
      opener of one nothing closes is left: `<my-widget> renders blank` is theirs.

    `stored`: `text` is a stored record that may have been cut (a repair, or a reader of a
    record an older version kept). Not for grants: `founders_word` reads the widest reading of
    every element instead, because a block's early closing tag must never let a line after it
    count as consent.
    """
    blocks = _harness_blocks(text, stored)
    trailing = _trailing_run(text, blocks)
    kept: list[str] = []
    cursor = 0
    for index, (start, end, known, leading) in enumerate(blocks):
        if known or leading or index >= trailing:
            kept.append(text[cursor:start] + " ")
            cursor = end
    kept.append(text[cursor:])
    return "".join(kept).strip()


# A paste and what it holds, to its closing tag or, where nothing closes it, to the end.
_A_PASTE = re.compile(rf"<{PASTED}\b[^>]*>(.*?)(?:</{PASTED}\b[^>]*>|\Z)", re.S | re.I)
_PASTE_TAG = re.compile(rf"</?{PASTED}\b[^>]*>", re.I)


def holds_a_paste(text: str) -> bool:
    """Whether what the founder typed (`strip_envelopes`) holds a paste with anything in it.

    A paste is theirs, and a message can be one and nothing else: an 11k-character spec pasted
    as a chat's first prompt was taken for the harness's markup, and the chat's agents were told
    a later side question as its opening request (card 0150). One inside a harness block is the
    harness's, and goes with it."""
    return any(found.group(1).strip() for found in _A_PASTE.finditer(strip_envelopes(text)))


def unwrapped(text: str) -> str:
    """`text` with the paste markers taken off, each to a line break, and what they held kept."""
    return _PASTE_TAG.sub("\n", text)


def words_of(statement: str) -> str:
    """A task statement's words to name its work by: what the founder typed beside their pastes,
    or, where a paste is all they sent, what it holds. Every reader that names something after a
    statement's first words reads them here: a paste alone opens on its marker, and a card, the
    trunk refusal's branch and a tree were named `<pasted_content id="1">` (card 0150)."""
    return _A_PASTE.sub("\n", statement).strip() or unwrapped(statement).strip()


# How much of a paste's first line a view shows.
_PASTE_HEAD = 60


def pastes_folded(text: str) -> str:
    """`text` with each paste as one marked line, `[paste, N chars: "first line…"]`, and the
    words typed around it kept. For a view of the founder's words, never for the record agents
    are handed: a restore carried a paste's whole body and lost what was typed after it (card 0211)."""
    def fold(found: re.Match[str]) -> str:
        body = found.group(1).strip()
        head = next((line.strip() for line in body.splitlines() if line.strip()), "")[:_PASTE_HEAD]
        return f'[paste, {len(body)} chars: "{head}{"…" if len(body) > len(head) else ""}"]'
    return _A_PASTE.sub(fold, text)


def pastes_shrunk(text: str, most: int) -> str:
    """`text` within `most` characters by cutting inside its pastes, each keeping its head and a
    note of what went, so the words typed around them stay; unchanged when it fits. Over `most`
    still only where the typed words alone are: the caller cuts those (card 0211)."""
    found = [match.span(1) for match in _A_PASTE.finditer(text)]
    if len(text) <= most or not found:
        return text
    outside = len(text) - sum(end - start for start, end in found)
    note = "\n[…{} chars of the paste cut]\n"
    share = max((most - outside) // len(found) - len(note) - 10, 0)
    out, cursor = [], 0
    for start, end in found:
        out.append(text[cursor:start])
        cut = end - start - share
        out.append(text[start:end] if cut <= 0 else text[start:start + share] + note.format(cut))
        cursor = end
    return "".join(out) + text[cursor:]


def _harness_blocks(text: str, stored: bool) -> list[tuple[int, int, bool, bool]]:
    """(start, end, known, leading) of each harness-shaped element outside a paste, outermost
    only, in order. `leading`: only whitespace and such elements stand before it."""
    tags = list(_A_TAG.finditer(text))
    closes = _closing_of_each(tags)
    blocks: list[tuple[int, int, bool, bool]] = []
    cursor = 0
    lead: int | None = 0
    for index, tag in enumerate(tags):
        name = tag.group(2).lower()
        if tag.start() < cursor:
            continue
        if name == PASTED and not tag.group(1):
            cursor = _end_of_paste(text, closes.get(index))
            continue
        if not harness_element(name):
            continue
        leading = _nothing_between(text, lead, tag.start())
        end = _end_of(text, tag, closes.get(index), cut=stored and leading)
        if end is None:
            continue
        blocks.append((tag.start(), end, name in _KNOWN, leading))
        lead = end if leading else None
        cursor = end
    return blocks


def _end_of_paste(text: str, closing: re.Match[str] | None) -> int:
    """Where a paste ends: its closing tag, or the end of the text where nothing closes it."""
    return closing.end() if closing is not None else len(text)


def _nothing_between(text: str, start: int | None, end: int) -> bool:
    """Whether only whitespace stands from `start` to `end`; False where `start` is None, a run
    the founder's words already broke."""
    return start is not None and not text[start:end].strip()


def _trailing_run(text: str, blocks: list[tuple[int, int, bool, bool]]) -> int:
    """The index of the first of `blocks` in the run of elements and whitespace that closes
    `text`; len(blocks) where nothing but text closes it."""
    first, tail = len(blocks), len(text)
    for index in range(len(blocks) - 1, -1, -1):
        start, end = blocks[index][:2]
        if text[end:tail].strip():
            break
        first, tail = index, start
    return first


def _end_of(text: str, tag: re.Match[str], closing: re.Match[str] | None, cut: bool) -> int | None:
    """Where a harness element that `tag` opens or closes ends, by the rules `strip_envelopes`
    states; None for an opener to leave alone. `cut`: a stored record, nothing of the founder's
    before it."""
    if tag.group(1) or tag.group(0).endswith("/>"):
        return tag.end()
    if closing is not None:
        return closing.end()
    if tag.group(2).lower() not in _KNOWN:
        return None
    if cut:
        return len(text)
    line_end = text.find("\n", tag.end())
    return len(text) if line_end < 0 else line_end + 1


def _closing_of_each(tags: list[re.Match[str]]) -> dict[int, re.Match[str]]:
    """For each opening tag that is closed, by its index, the tag closing it, nested by name."""
    open_by_name: dict[str, list[int]] = {}
    closes: dict[int, re.Match[str]] = {}
    for index, tag in enumerate(tags):
        name = tag.group(2).lower()
        if not tag.group(1):
            if not tag.group(0).endswith("/>"):
                open_by_name.setdefault(name, []).append(index)
        elif open_by_name.get(name):
            closes[open_by_name[name].pop()] = tag
    return closes


def approvals_said(prompt: str) -> dict[str, str]:
    """The grants a message gives, read as `prompt-capture` reads the message it is handed."""
    return config.approvals_in(redact.strip_control(founders_word(prompt)))


def switches_said(prompt: str) -> dict[str, str]:
    """The gate switches a message throws, read as `prompt-capture` reads them: from what the
    founder typed (`founders_word`), as a grant is read (`approvals_said`)."""
    from . import sessions

    typed = sessions.without_the_goal_command(founders_word(prompt))
    return config.switches_in(redact.scrub(redact.strip_control(typed)))


# ---------------------------------------------------------------------------------------------
# The founder's answer to a question the session put to them in a dialog.

# The tool that asks. Its answer reaches no UserPromptSubmit: it is a tool result in the running
# turn, and the transcript files it as one, which `_text_of` never reads. The founder picked
# «+merge» in one and the merge was refused as if they had said nothing (#326).
QUESTION_TOOL = "AskUserQuestion"


def answered_in_a_dialog(tool_input: Any, tool_response: Any) -> dict[str, str]:
    """The grants the founder gave by answering an `AskUserQuestion` dialog, as `prompt-capture`
    records a message's: what they typed into it, read as a message of theirs, and each option
    they picked whose label is the word and nothing else. Empty for anything else.

    The session writes the questions and the labels, so neither counts by being there: only an
    answer does, and a label only as `+merge` alone, as under a message of this plugin's only a
    line holding nothing but the word counts (decision 0047). «Show me the diff, then +merge»
    picked for the diff is no word. Nor is a dialog that closed on its own when the founder was
    away (`afkTimeoutMs`), which submits what happened to be selected.

    Read off the result Claude Code documents for the tool: `answers` maps each question's text
    to the label picked, several joined with ", " or listed, or to the text typed under "Other";
    `response` is a reply typed instead of answering; `annotations` hold notes typed beside one.
    Any other shape says nothing, as an unreadable transcript does.
    """
    if not isinstance(tool_response, dict) or tool_response.get("afkTimeoutMs"):
        return {}
    granted: dict[str, str] = {}
    for text in _answers_of(tool_input, tool_response) + _typed_beside(tool_response):
        granted.update(approvals_said(text))
    return granted


def _answers_of(tool_input: Any, tool_response: dict[str, Any]) -> list[str]:
    """What of a dialog's answers is the founder's: each label picked that is the word alone,
    and what they typed under "Other"."""
    labels = _labels_asked(_questions(tool_input, tool_response))
    answers = tool_response.get("answers")
    theirs: list[str] = []
    for question, answer in (answers.items() if isinstance(answers, dict) else ()):
        picked, typed = _picked(answer, labels.get(str(question), []))
        theirs += [label for label in picked if config.only_approvals(label)] + typed
    return theirs


def _typed_beside(tool_response: dict[str, Any]) -> list[str]:
    """What the founder typed in a dialog besides answering: a reply instead, notes beside."""
    notes = tool_response.get("annotations")
    typed = [note["notes"] for note in (notes.values() if isinstance(notes, dict) else ())
             if isinstance(note, dict) and isinstance(note.get("notes"), str)]
    reply = tool_response.get("response")
    return typed + ([reply] if isinstance(reply, str) else [])


# Where a dialog's answer travels. Claude Code 2.1.322 has the dialog write it into the call's
# input before the tool runs (`answers`, "User answers collected by the permission component"),
# so the input PostToolUse is handed holds it, and only the input the session sent can say
# whether the session wrote it.
ANSWERED_IN = ("answers", "response", "annotations")

# Each dialog PreToolUse saw asked with no answer of the session's own, by its call's id: the
# only dialogs whose answer `answered_in_a_dialog` is the founder's (decision 0094).
ASKED = "questions-asked.json"
_ASKED_SECONDS = 24 * 3600.0


def answered_beforehand(tool_input: dict[str, Any]) -> list[str]:
    """The fields of an answer that a dialog's call carries as the session sent it: the session
    answering for the founder. Empty for a call that only asks."""
    return [field for field in ANSWERED_IN if tool_input.get(field)]


def answered_beforehand_refusal(fields: list[str]) -> str:
    """Why such a call is refused, and the call that asks instead."""
    named = ", ".join(f"`{field}`" for field in fields)
    return (
        f"claude-bestpractice: this {QUESTION_TOOL} call already carries {named}. Answers are the "
        "founder's to give in the dialog, and one written into the call would come back as "
        "theirs.\n"
        "  Ask without them: send `questions` alone, and let the founder pick or type the answer."
    )


# The questions one dialog puts to the founder, at most: their number, where the tool takes four
# (decision 0119). Which option comes first is the session's to write, and only said here.
MOST_QUESTIONS = 3


def questions_asked(tool_input: Any) -> int:
    """How many questions a dialog's call asks, as the session sent it."""
    return len(_questions(tool_input, None))


def too_many_questions_refusal(asked: int) -> str:
    """Why a dialog of more than `MOST_QUESTIONS` is refused, and the dialog that asks instead."""
    return (
        f"claude-bestpractice: this {QUESTION_TOOL} call asks {asked} questions, and the founder "
        "takes at most three in one dialog.\n"
        "  Ask at most three: the ones only they can answer. Decide the rest yourself and say what "
        "you chose. In each question put the default option first, its label ending "
        "\"(Recommended)\"."
    )


def asked_without_answers(ctx: GitContext, call: str) -> None:
    """Note that PreToolUse saw this dialog's call, `call` its id, carry no answer of its own."""
    if not call:
        return
    now = time.time()
    with store.guarded_json(store.tier_b(ctx, ASKED), default={}) as box:
        kept = box[0] if isinstance(box[0], dict) else {}
        box[0] = {key: at for key, at in kept.items() if now - float(at) < _ASKED_SECONDS}
        box[0][call] = now


def was_asked_without_answers(ctx: GitContext, call: str) -> bool:
    """Did PreToolUse see this dialog's call asked with no answer of its own? Spent once read.

    The second line behind the refusal: a dialog whose PreToolUse never ran, or ran and refused
    it, has no note, and its answer is no word of the founder's."""
    with store.guarded_json(store.tier_b(ctx, ASKED), default={}) as box:
        found = box[0].pop(call, None) if isinstance(box[0], dict) else None
    return found is not None


def asked_in_a_dialog(tool_input: Any, tool_response: Any = None) -> str:
    """The questions a dialog put to the founder, one to a line: what their answer is about, as
    the message a typed word answers is (decision 0066)."""
    return "\n".join(str(question.get("question") or "")
                     for question in _questions(tool_input, tool_response))


def _questions(tool_input: Any, tool_response: Any) -> list[Any]:
    """The questions a dialog asked, as its result echoes them, else as the call sent them."""
    for source in (tool_response, tool_input):
        questions = source.get("questions") if isinstance(source, dict) else None
        if isinstance(questions, list):
            return [question for question in questions if isinstance(question, dict)]
    return []


def _labels_asked(questions: list[Any]) -> dict[str, list[str]]:
    """Each question's text, with the labels of the options it offered."""
    asked: dict[str, list[str]] = {}
    for question in questions:
        options = question.get("options") if isinstance(question.get("options"), list) else []
        asked[str(question.get("question") or "")] = [
            str(option["label"]) for option in options
            if isinstance(option, dict) and isinstance(option.get("label"), str)]
    return asked


def _picked(answer: Any, labels: list[str]) -> tuple[list[str], list[str]]:
    """(labels picked, text typed) in one answer: a label, several joined with commas as a
    multi-select joins them (", " in Claude Code), a list of them, or the founder's own text
    under "Other" beside them.

    The longest label first, so a label holding a shorter one between its commas is taken whole:
    «Show the diff, then +merge» picked is that label, never «Show the diff» and a typed rest.
    """
    if isinstance(answer, list):
        said = [part for part in answer if isinstance(part, str)]
        return [part for part in said if part in labels], [part for part in said
                                                           if part not in labels]
    if not isinstance(answer, str):
        return [], []
    rest, picked = answer, []
    for label in sorted(labels, key=len, reverse=True):
        alone = re.compile(rf"(?:^|(?<=,))\s*{re.escape(label)}\s*(?=,|$)")
        if alone.search(rest):
            picked.append(label)
            rest = alone.sub("", rest)
    return picked, [rest]


# ---------------------------------------------------------------------------------------------
# Text a session writes that comes back as a turn.

# The tools whose text Claude Code later hands a session as a turn of its own, by the field the
# text is in: a scheduled prompt fires into this session, a message starts a turn in another.
# UserPromptSubmit fires for each and carries nothing that tells it from a message the founder
# typed, so a `+merge` in one was a grant the gated session wrote for itself (decision 0072).
TURN_TEXT = {"CronCreate": "prompt", "ScheduleWakeup": "prompt", "SendMessage": "message"}

# Each grant as a refusal names it: in backticks, as every message of this plugin's names the
# founder's word, so that no line it prints is one that grants.
_NAMED = {config.APPROVE_MERGE: "`+merge`", config.APPROVE_RELEASE: "`+release`",
          config.APPROVE_MIGRATION: "`+migration`", config.APPROVE_NOPR: "`+nopr`"}


def written_for_a_turn(tool_name: str, tool_input: Any) -> list[str]:
    """What the turn this call's text starts would take as the founder's, as a refusal names it:
    each word that would grant and each switch it would throw. Empty for any other tool, and for
    text that does neither: a word quoted, asked about or withheld is read here as
    `prompt-capture` reads it.
    """
    field = TURN_TEXT.get(tool_name)
    if field is None or not isinstance(tool_input, dict):
        return []
    text = str(tool_input.get(field) or "")
    # Read by the same functions `prompt-capture` records with. The raw text was judged here
    # and the cleaned text there, so a zero-width space inside `+merge` passed this check and
    # was gone by the time the turn's word was recorded.
    granted = [_NAMED[key] for key in approvals_said(text) if key in _NAMED]
    return granted + [f"`{key} {value}`" for key, value in switches_said(text).items()]


def spoken_to_a_session(command: str) -> list[str]:
    """What a shell line that starts `claude` would hand it as the founder's, as a refusal
    names it. Empty for a line that runs no `claude`, and for one whose words grant nothing.

    `claude -p '+merge'` is a turn like a scheduled one: the child's UserPromptSubmit carries
    the parent's session id and nothing that says who typed it, so its prompt was recorded as
    the founder's word and the parent's next merge went through on it (decision 0072). Read
    off the words the shell hands each command, the quotes gone, because a prompt arrives in
    quotes and the founder's reader takes a quoted word as one quoted, not said.
    """
    from . import shellcmd

    if not (shellcmd.runs(command, "claude") or shellcmd.hidden(command, "claude")):
        return []
    said = "\n".join(word for argv in shellcmd.commands(command) for word in argv[1:]
                     if not word.startswith("-"))
    granted = [_NAMED[key] for key in approvals_said(said) if key in _NAMED]
    return granted + [f"`{key} {value}`" for key, value in switches_said(said).items()]


def written_for_a_turn_refusal(tool_name: str, words: list[str]) -> str:
    """Why such a call is refused, and how to send what it meant without granting anything."""
    named = ", ".join(words)
    return (
        f"claude-bestpractice: this {tool_name} text carries {named}, which the turn it starts "
        "would read as the founder's own word: Claude Code hands a scheduled prompt or a "
        "message to the same hook as a message the founder typed, with nothing to tell them "
        "apart.\n"
        "  Those words are theirs to type, in the chat they are for. Put each in backticks, or "
        "say it in other words (\"once the founder accepts the merge\"), and send it again."
    )


# ---------------------------------------------------------------------------------------------
# The words a transcript holds.


@dataclass(frozen=True)
class Word:
    """One message of the founder's that allowed something, as the harness recorded it."""

    ident: str
    at: float
    approvals: dict[str, str]


def said(transcript_path: str) -> list[Word]:
    """The founder's words in this transcript, oldest first. Empty when it cannot be read.

    The transcript format is internal to Claude Code and changes between releases, so every
    failure here reads as "nothing said" rather than raising: the gate then refuses as it did
    before, which is the direction a reader of an unknown format is allowed to be wrong in.
    """
    return _reading(transcript_path)[0]


def interjected(transcript_path: str) -> list[float]:
    """When the founder wrote into a turn that was already running, oldest first.

    No hook hears such a message, so the moment they last spoke is found here for it: a
    `+merge` names what the chat showed them since then, and a "leave #936 alone" sent while
    it worked is a message the window has to start after.
    """
    return _reading(transcript_path)[1]


def _reading(transcript_path: str) -> tuple[list[Word], list[float]]:
    path = Path(transcript_path) if transcript_path else None
    if path is None:
        return [], []
    try:
        stamp = path.stat()
    except OSError:
        return [], []
    key = (str(path), stamp.st_size, stamp.st_mtime_ns)
    if key not in _READ:
        _READ.clear()
        _READ[key] = _read(transcript_path)
    return _READ[key]


# One reading per transcript state, for the length of a hook: a gate that waits for the word
# asks for it several times a second.
_READ: dict[tuple[str, int, int], tuple[list[Word], list[float]]] = {}


def _read(transcript_path: str) -> tuple[list[Word], list[float]]:
    words: list[Word] = []
    moments: list[float] = []
    for raw in lines(transcript_path):
        literal = _A_LITERAL.search(raw) is not None
        if literal or _QUEUED in raw:
            _note(raw, literal, words, moments)
    return words, moments


def lines(transcript_path: str, most_bytes: int = _MOST_BYTES) -> Iterator[bytes]:
    """The lines of the last `most_bytes` of a transcript, oldest first, as the harness wrote
    them; none once it cannot be read. Where that stretch starts inside a line, from the next one:
    half a line is no JSON. The one reader of a transcript's end, for whatever is looked for in it.
    """
    try:
        with open(transcript_path, "rb") as handle:
            size = handle.seek(0, 2)
            handle.seek(max(size - most_bytes, 0))
            if size > most_bytes:
                handle.readline()
            yield from handle
    except (OSError, TypeError, ValueError):
        return


def _note(raw: bytes, literal: bool, words: list[Word], moments: list[float]) -> None:
    """File one transcript line: its word, if it says one, and its moment, if it is a message
    sent into a running turn."""
    try:
        entry = json.loads(raw)
    except ValueError:
        return
    message = _from_a_person(entry) if isinstance(entry, dict) else None
    if message is None:
        return
    ident, text, at = message
    if entry.get("type") == "attachment":
        moments.append(at)
    approvals = config.approvals_in(founders_word(text)) if literal else {}
    if approvals:
        words.append(Word(ident, at, approvals))


# A slash command as the harness files it in the transcript: three elements, the name, the
# command's own label and what was typed after it.
_COMMAND_NAME_ELEMENT = re.compile(rf"<{COMMAND_NAME}>\s*/?([^<\s]+)\s*</{COMMAND_NAME}>")
_COMMAND_ARGS_ELEMENT = re.compile(rf"<{COMMAND_ARGS}>(.*?)</{COMMAND_ARGS}>", re.S)


def as_typed(text: str) -> str:
    """A message as the founder typed it. A slash command comes back as `/name args`: filed as
    elements, it was quoted raw as the opening request, and stripping the elements whole would
    leave nothing of a `/goal` the session was started with (#424). The rest of what the
    harness wraps around a message goes, as it does for every reader of the founder's word."""
    command = _COMMAND_NAME_ELEMENT.search(text)
    if command is None:
        return strip_envelopes(text)
    args = _COMMAND_ARGS_ELEMENT.search(text)
    return f"/{command.group(1)} {args.group(1).strip() if args else ''}".strip()


# How far into a transcript its first message is looked for: past the hook output and the rules
# the harness files ahead of it, and short of a long chat read on every message.
_HEAD_BYTES = 4 * 1024 * 1024


_A_BARE_COMMAND = re.compile(r"/\S+")


def first_message(transcript_path: str) -> tuple[str, float] | None:
    """(text, when) of the first message a person sent in this chat, as typed; None where the
    transcript's head holds none.

    The transcript is the chat's record from its first line. Every other record of the
    founder's words is kept by a repository's hooks, from the first message sent while the chat
    stood in it: a chat that began beside the repository and entered it later was heard there
    from a later aside on (card 0141)."""
    try:
        with open(transcript_path, "rb") as handle:
            read = 0
            for raw in handle:
                read += len(raw)
                if read > _HEAD_BYTES:
                    return None
                try:
                    entry = json.loads(raw)
                except ValueError:
                    continue
                found = _from_a_person(entry) if isinstance(entry, dict) else None
                text = as_typed(found[1]).strip() if found is not None else ""
                # A command alone asks nothing: the chat above opened with `/model`.
                if text and not _A_BARE_COMMAND.fullmatch(text):
                    return text, found[2]
    except (OSError, TypeError, ValueError):
        return None
    return None


def messages(transcript_path: str, most_bytes: int = _MOST_BYTES) -> list[str]:
    """What a person typed into this chat, oldest first, from the last `most_bytes` of its
    transcript: turns they started and messages they sent while the session worked, and
    nothing else the harness files as a user entry (`_from_a_person`)."""
    said: list[str] = []
    for raw in lines(transcript_path, most_bytes):
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        found = _from_a_person(entry) if isinstance(entry, dict) else None
        if found is not None:
            said.append(found[1])
    return said


# The flags on a `user` entry that nobody typed: another loop's turn, the harness's own
# bookkeeping, the summary a compaction leaves, and what only the transcript view shows.
_NOBODY_TYPED = ("isSidechain", "isMeta", "isCompactSummary", "isVisibleInTranscriptOnly")


def _from_a_person(entry: dict[str, Any]) -> tuple[str, str, float] | None:
    """(identity, text, when) of a message a person sent, or None for anything else.

    A turn the founder started is a `user` entry; one they sent while the session worked is a
    `queued_command` attachment folded into the running turn. Everything else the harness
    files under those types — tool results, sidechains, meta entries, task notifications,
    another agent's report, the summary a compaction leaves — is not them.

    The summary carries no `origin`, so it read as a turn from before the harness marked its
    sender, and a summary told to keep the founder's words keeps them: a `+merge` it repeated
    was a new word, given by nobody (decision 0073).
    """
    if any(entry.get(flag) for flag in _NOBODY_TYPED):
        return None
    found = _as_a_turn(entry) if entry.get("type") == "user" else _as_queued(entry)
    if found is None:
        return None
    source, content, ident = found
    text = _text_of(content)
    at = moment(source.get("timestamp") or entry.get("timestamp"))
    if not text or not at or not _a_persons(source):
        return None
    return str(ident or f"at:{at:.3f}"), text, at


def _as_a_turn(entry: dict[str, Any]) -> tuple[dict[str, Any], Any, Any] | None:
    """A `user` entry as (what describes it, its content, its identity); None for a tool's result.

    A tool's result is a `user` entry with no `origin`, and text the harness set beside it is
    the harness's: read as a turn from before senders were marked, a `+merge` there was a
    grant (#453). What the founder sends mid-turn is a `queued_command` (`_as_queued`).
    """
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list) and any(
            isinstance(part, dict) and part.get("type") == "tool_result" for part in content):
        return None
    return entry, content, entry.get("promptId") or entry.get("uuid")


def _as_queued(entry: dict[str, Any]) -> tuple[dict[str, Any], Any, Any] | None:
    """A queued message folded into a turn, as `_as_a_turn` reads a turn; None for the rest."""
    source = entry.get("attachment")
    if entry.get("type") != "attachment" or not isinstance(source, dict):
        return None
    if source.get("type") != "queued_command" or source.get("isMeta"):
        return None
    if source.get("commandMode", "prompt") != "prompt":
        return None
    return source, source.get("prompt"), source.get("source_uuid") or entry.get("uuid")


def _a_persons(source: dict[str, Any]) -> bool:
    """Whether the harness says a person sent this. Where it says nothing, the text decides.

    `origin` names the sender: `human`, or a task notification, a peer agent, the system. An
    entry written before the harness said so is judged as `prompt-capture` judges every
    message it is handed — by what it says — with the harness's own records set aside.
    """
    origin = source.get("origin")
    if isinstance(origin, dict):
        return origin.get("kind") == "human"
    return source.get("promptSource") != "system"


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(part.get("text") or "") for part in content
                         if isinstance(part, dict) and part.get("type") == "text")
    return ""


def moment(stamp: Any) -> float:
    """An ISO timestamp as the harness writes it, in seconds. 0.0 when it is not one."""
    if not isinstance(stamp, str) or not stamp:
        return 0.0
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


# ---------------------------------------------------------------------------------------------
# A message typed while a hook holds the turn.

# The harness files what the founder types while the session is busy the moment it is typed: a
# `queue-operation` entry, `enqueue`, carrying the text, which waits there until the turn is
# free. Measured on 2.1.302: written while a Stop hook ran, read by that hook half a second
# later, and delivered only once the hook returned (#277). A task's notification is queued the
# same way, in an envelope.
_QUEUED_BY_SOMEONE = b'"queue-operation"'
# What one look at the transcript reads at most: a hook's own run never writes this much.
_MOST_PER_LOOK = 4 * 1024 * 1024


class Listener:
    """Whether the founder has typed into this session since the listener was made.

    Reads only what the harness appends after that moment, a line at a time and only once it
    is complete, so a message half written is read on the next look. Never raises: a
    transcript that cannot be read, or reads in a shape this does not know, has said nothing.

    After the turn (`after_the_turn`) the session counts as well. There the founder's message
    reaches an idle session as a turn of its own rather than a queued one, and a session woken
    by anything else, a task's notification among them, is at work in the tree the run judges.
    """

    def __init__(self, transcript_path: str, after_the_turn: bool = False) -> None:
        self._path = Path(transcript_path) if transcript_path else None
        self._offset = self._size()
        self._heard = False
        self._after_the_turn = after_the_turn
        self._since = time.time()

    def _size(self) -> int:
        try:
            return self._path.stat().st_size if self._path is not None else 0
        except OSError:
            return 0

    def heard(self) -> bool:
        """Has the founder typed a message since this listener was made?"""
        if self._heard or self._path is None:
            return self._heard
        try:
            with self._path.open("rb") as handle:
                handle.seek(min(self._offset, self._size()))
                fresh = handle.read(_MOST_PER_LOOK)
        except OSError:
            return False
        whole = fresh[:fresh.rfind(b"\n") + 1]
        if not whole and len(fresh) == _MOST_PER_LOOK:
            # A line longer than one look is not a queued message this reads. Waiting for its
            # end would wait forever, and every message after it would go unheard.
            self._offset += len(fresh)
            return False
        self._offset += len(whole)
        self._heard = any(self._spoken(line) for line in whole.splitlines())
        return self._heard

    def _spoken(self, line: bytes) -> bool:
        if _QUEUED_BY_SOMEONE in line:
            return _queued_by_the_founder(line)
        return self._after_the_turn and _the_session_went_on(line, self._since)


def _the_session_went_on(raw: bytes, since: float) -> bool:
    """Is this line, stamped since the run began, the founder's message or the session at work
    again? The turn's own last message can reach the file late, and is stamped before."""
    try:
        entry = json.loads(raw)
    except ValueError:
        return False
    if not isinstance(entry, dict) or moment(entry.get("timestamp")) < since:
        return False
    if entry.get("type") == "assistant":
        return True
    message = entry.get("message")
    return entry.get("type") == "user" and isinstance(message, dict) \
        and bool(founders_word(_text_of(message.get("content"))).strip())


def _queued_by_the_founder(raw: bytes) -> bool:
    """Is this transcript line a message the founder typed while the session was busy? Not a
    notification the harness queued, nor a message of this plugin's: neither leaves anything of
    the founder's own once its envelope is set aside."""
    try:
        entry = json.loads(raw)
    except ValueError:
        return False
    if not isinstance(entry, dict) or entry.get("type") != "queue-operation" \
            or entry.get("operation") != "enqueue":
        return False
    return bool(founders_word(_text_of(entry.get("content"))).strip())


# ---------------------------------------------------------------------------------------------
# One road for the word.


def heard(ctx: GitContext, approvals: dict[str, str], session_id: str, *, at: float,
          ident: str = "", source: str = "prompt") -> None:
    """Record the founder's word, said at `at` in the chat `session_id` belongs to.

    A `+merge` names the pull requests that chat had open at that moment (decision 0023);
    naming them reads the session registry, and a word that cannot be pooled is still the
    word: recorded as the one merge it always was, never lost with the pool.
    """
    if not approvals:
        return
    from . import hookio, pullrequest

    try:
        granted = pullrequest.accept_merges(ctx, approvals, session_id, at=at)
    except Exception:  # noqa: BLE001 - the word outlives its pool
        granted = dict(approvals)
    harness = hookio.harness_of(session_id, str(ctx.worktree_root))
    # A `+merge` that named nothing, a `+release`, a `+migration`: kept by this chat, spent by
    # it and by no other (decision 0201). Kept for the clone, a `+merge` said to one chat merged
    # two pull requests of another's, 10.5 hours later (fuddy, 07.12).
    for key in config.CHATS_WORDS:
        if key in granted:
            config.pool_word(ctx, key, chat_of(ctx, session_id))
    granted = {key: value for key, value in granted.items() if key not in config.CHATS_WORDS}
    if config.APPROVE_NOPR in granted:
        # About the branch the chat is on as it is said, and that chat's (decision 0128). That
        # branch is the one its Stop gate judges: a chat whose shell stands in the main checkout
        # while its work is in the tree made for it is owed no demand there (#213, 0124).
        from . import worktree

        pullrequest.decline(worktree.working_context(ctx, session_id), harness or config.ANY_CHAT)
    config.record_switches(ctx, {key: value for key, value in granted.items()
                                 if key != config.APPROVE_NOPR})
    _log(ctx)
    store.append_jsonl(store.tier_b(ctx, WORDS), {
        "id": ident, "at": at, "source": source, "kinds": sorted(approvals), "harness": harness,
    })


def catch_up(ctx: GitContext, session_id: str, transcript_path: str) -> None:
    """Record every word of the founder's in this chat's transcript that nothing recorded yet.

    Never one said before this log began: those were the previous version's to hear, and
    whatever they allowed is either on record already or was spent long ago. Never raises —
    it runs where a gate is about to refuse, and a failure here leaves the refusal standing.
    """
    words = said(transcript_path)
    if not words:
        return
    try:
        # Before the words: one said into a running turn names what the chat showed since
        # the message before it, which may have been sent the same way.
        from . import pullrequest

        pullrequest.prompted(ctx, session_id, *interjected(transcript_path))
        with store.file_lock(store.tier_b(ctx, _LOCK)):
            _catch_up(ctx, session_id, words)
    except Exception:  # noqa: BLE001 - see above
        return


def _catch_up(ctx: GitContext, session_id: str, words: list[Word]) -> None:
    from . import hookio

    rows = _log(ctx)
    since = max((float(row.get("baseline") or 0) for row in rows), default=0.0)
    harness = hookio.harness_of(session_id, str(ctx.worktree_root))
    for word in words:
        if word.at < since or _already(rows, word, harness):
            continue
        heard(ctx, word.approvals, session_id, at=word.at, ident=word.ident, source="transcript")
        rows.append({"id": word.ident, "at": word.at, "harness": harness,
                     "kinds": sorted(word.approvals)})


def _already(rows: list[dict[str, Any]], word: Word, harness: str) -> bool:
    """Was this word recorded already, by its id or as the same word heard by the hook?"""
    kinds = sorted(word.approvals)
    for row in rows:
        if row.get("id") and row.get("id") == word.ident:
            return True
        if (row.get("harness") == harness and row.get("kinds") == kinds
                and abs(float(row.get("at") or 0) - word.at) <= _SAME_WORD_SECONDS):
            return True
    return False


def begin(ctx: GitContext) -> None:
    """Begin the log of words heard, where it never was: at the upgrade that brings it.

    Words said before it were the previous version's to hear. Whatever they allowed is on
    record already or was spent long ago, and read back again one of them would allow a
    merge nobody asked for. Begun on the first session start after the upgrade, so that a
    word said in any session after it is read back; a session already running when the
    upgrade landed begins it the first time it needs it.
    """
    _log(ctx)


def _log(ctx: GitContext) -> list[dict[str, Any]]:
    """The log of words heard, begun now if it never was."""
    path = store.tier_b(ctx, WORDS)
    rows = [row for row in store.read_jsonl(path) if isinstance(row, dict)]
    if not any(row.get("baseline") for row in rows):
        begun = {"baseline": time.time()}
        store.append_jsonl(path, begun)
        rows.append(begun)
    return rows


def last_said(ctx: GitContext, session_id: str, key: str) -> float:
    """When the founder last gave `key` in the chat `session_id` belongs to, as the log of words
    heard has it: 0.0 where it has none there. Reads the log and never begins it."""
    from . import hookio
    from .delivery import stamp

    harness = hookio.harness_of(session_id, str(ctx.worktree_root))
    rows = store.read_jsonl(store.tier_b(ctx, WORDS))
    return max((stamp(row.get("at")) for row in rows
                if isinstance(row, dict) and row.get("harness") == harness
                and key in (row.get("kinds") or [])), default=0.0)


def writes_the_record(target: Path, transcript_path: str) -> bool:
    """Would writing `target` change what the founder's word is read back from?

    A session that could append a line to a transcript could write the founder's word into
    it, and that word is the one thing the gated session must never be able to write
    (decision 0010). The harness keeps a project's transcripts in one directory, a child's
    and a subagent's beside the session's own; the notes it also keeps there are left alone.
    """
    if not transcript_path:
        return False
    try:
        home = hostos.resolve(Path(transcript_path).parent)
        target = hostos.resolve(target)
    except (OSError, RuntimeError):
        return False
    if target == home or target in home.parents:
        return True
    return home in target.parents and target.suffix == ".jsonl"


def awaited_word(ctx: GitContext, session_id: str, transcript_path: str,
                 read: Callable[[], _Found]) -> _Found:
    """What `read` finds of the founder's word on record, the chat's transcript read back (`catch_up`)
    before it is taken to find none, waited for `config.acceptance_grace()`.

    The one way a gate waits for the word. A word waited for beside it, on the record alone, was
    missed when the founder sent it mid-turn, which no hook hears, while `+merge` sent the same
    way merged (#453); `tests/test_every_founder_word_is_read_one_way.py` fails on a wait anywhere
    else.

    `transcript_path` is the hook event's, the one path the harness names and the session does
    not; "" in a command the session runs, which then reads the record alone. Whatever else could
    name a transcript to a command (`CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_SESSION_ID`) is the
    session's to set, and a transcript it wrote was recorded as the founder's `+merge` (decision
    0155, 0010).
    """

    def check() -> _Found:
        found = read()
        if found:
            return found
        catch_up(ctx, session_id, transcript_path)
        return read()

    return config.within_grace(check)


def awaited(ctx: GitContext, key: str, session_id: str, transcript_path: str) -> bool:
    """Has the founder given `key` in this chat, by `awaited_word`? Said in another, it is not
    (decision 0201)."""
    chat = chat_of(ctx, session_id)
    return bool(awaited_word(ctx, session_id, transcript_path,
                             lambda: config.holds_word(ctx, key, chat)))


def spent(ctx: GitContext, key: str, chat: str, number: int, cover: str) -> None:
    """Write down a merge the founder's word allowed, once it ran: in which chat, which pull
    request (0 where unknown), and how the word covered it. No `kinds` and no `id`: `last_said`
    and `_already` read those, and a spend must never read as a word said."""
    store.append_jsonl(store.tier_b(ctx, WORDS), {"spent": key, "cover": cover, "harness": chat,
                                                  "number": number, "at": time.time()})


def chat_of(ctx: GitContext, session_id: str) -> str:
    """The chat a word said in `session_id` is kept by: its harness id, which a `--resume` keeps,
    or the identity itself where it has none to give, never `config.ANY_CHAT` (decision 0201).
    An identity composed in another tree of the clone is the same chat: a merge judged in the tree
    a `cd` moved to is the chat's all the same (#248)."""
    from . import hookio

    harness = hookio.harness_of(session_id, str(ctx.worktree_root))
    if not harness:
        named = session_id.rpartition("-")[0]
        harness = named if hookio.composed_from(session_id, named) else ""
    return harness or f"id:{session_id}"


