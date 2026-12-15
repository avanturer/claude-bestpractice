"""Codex's `apply_patch` read as the writes it makes.

Codex sends ONE PreToolUse call per patch, the whole patch in `tool_input.command`: every file it
adds, updates, deletes or moves is in it. Each is read here as the call Claude Code would have made
for it, so every write rule judges it as it judges Claude Code's, as `servers.as_a_write` does
for an MCP server's file tools:

- `*** Add File: p` is `Write {p, the added lines}`;
- `*** Update File: p` is `Write {p, its "+" lines}`: only what reaches the file, never a "-" line,
  which is what the patch takes out;
- `*** Delete File: p` is `rm -- p`;
- `*** Move to: q` under an update is `mv -- p q`, then the update's `Write` of q.

Paths are as the patch names them, relative to the event's directory. A patch this grammar does
not read is one shell line that writes the patch's whole text, so the credential scan reads all of
it: a patch is never let past the scan for being malformed.
"""

from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import Any

TOOL = "apply_patch"
SOURCE = "vibecode_bestway_patch_source"

_BEGIN, _END = "*** Begin Patch", "*** End Patch"
_ADD, _UPDATE, _DELETE, _MOVE = "*** Add File: ", "*** Update File: ", "*** Delete File: ", "*** Move to: "
_END_OF_FILE = "*** End of File"


def as_writes(raw: dict[str, Any]) -> list[dict[str, Any]] | None:
    """The calls this `apply_patch` event makes, each the event with Claude Code's tool and input,
    in the patch's order; None for any other call."""
    if str(raw.get("tool_name") or "") != TOOL:
        return None
    given = raw.get("tool_input")
    text = given.get("command") if isinstance(given, dict) else None
    text = text if isinstance(text, str) else ""
    cwd = str(raw.get("cwd") or "")
    read = parse(text)
    if read is None:
        return [{**raw, "tool_name": "Bash", "tool_input": {"command": _written_whole(text, cwd)}}]
    return [{**raw, "tool_name": tool, "tool_input": made, SOURCE: source}
            for tool, made, source in _as_claudes(read, cwd)]


def parse(text: str) -> list[tuple[str, str, str, str]] | None:
    """The patch's hunks as (verb, path, moved to, the text it leaves in the file): verb "add",
    "update" or "delete"; None for text that is not a patch.

    As Codex reads it: the patch may sit inside a heredoc the model wrapped it in, a blank line in
    an update is a line of context, and a file's last line ends with a line break."""
    lines = _unwrapped(text.replace("\r\n", "\n").strip().split("\n"))
    if len(lines) < 2 or lines[0].strip() != _BEGIN or lines[-1].strip() != _END:
        return None
    body = lines[1:-1]
    hunks: list[tuple[str, str, str, str]] = []
    at = 0
    while at < len(body):
        hunk, at = _hunk(body, at)
        if hunk is None:
            return None
        hunks.append(hunk)
    return hunks or None


def _hunk(body: list[str], at: int) -> tuple[tuple[str, str, str, str] | None, int]:
    """The hunk opening at `body[at]`, and where the next one opens; None for one Codex refuses."""
    verb = next((verb for verb, mark in (("add", _ADD), ("update", _UPDATE), ("delete", _DELETE))
                 if body[at].startswith(mark)), "")
    path = body[at].split(": ", 1)[1].strip() if verb else ""
    at += 1
    moved = ""
    if verb == "update" and at < len(body) and body[at].startswith(_MOVE):
        moved, at = body[at][len(_MOVE):].strip() or "\0", at + 1
    added, at = _added(body, at, verb)
    if not path or moved == "\0" or added is None:
        return None, at
    return (verb, path, moved, _lines(added)), at


def _added(body: list[str], at: int, verb: str) -> tuple[list[str] | None, int]:
    """The lines a hunk adds, and where it ends; None where a line is no line of that hunk."""
    added: list[str] = []
    while verb != "delete" and at < len(body) and _in_the_hunk(body[at]):
        change = body[at]
        if change.startswith("+"):
            added.append(change[1:])
        elif verb == "add" or not _context(change):
            return None, at
        at += 1
    return added, at


def _in_the_hunk(line: str) -> bool:
    """Whether this line belongs to the hunk above it rather than opening the next one."""
    return not line.startswith("*** ") or line.strip() == _END_OF_FILE


def _context(line: str) -> bool:
    """A line of an update that leaves the file as it was: kept, taken out, or a place marker."""
    return line == "" or line.startswith(("-", " ", "@@")) or line.strip() == _END_OF_FILE


def _unwrapped(lines: list[str]) -> list[str]:
    """The patch out of the `<<'EOF' ... EOF` a model sometimes wraps it in, as Codex reads it."""
    if len(lines) >= 4 and lines[0].strip().startswith("<<") and lines[-1].strip() == \
            lines[0].strip()[2:].strip("'\""):
        return lines[1:-1]
    return lines


def _lines(added: list[str]) -> str:
    return "".join(line + "\n" for line in added)


def _as_claudes(hunks: list[tuple[str, str, str, str]], cwd: str):
    for verb, path, moved, content in hunks:
        # Keep the departing name beside the synthetic command. No shell runs it.
        if verb == "delete":
            yield "Bash", {"command": "rm -- " + shlex.quote(path)}, Path(path)
            continue
        if moved:
            command = "mv -- " + " ".join(shlex.quote(end) for end in (path, moved))
            yield "Bash", {"command": command}, Path(path)
        yield "Write", {"file_path": _placed(cwd, moved or path), "content": content}, None


def _placed(cwd: str, path: str) -> str:
    """The path as the patch names it, from the event's directory; one it names whole, as named."""
    return os.path.join(cwd, path) if cwd and not os.path.isabs(path) else path


def _written_whole(text: str, cwd: str) -> str:
    """A shell line writing `text` whole into the first file the patch names, else one beside it,
    so the scan reads every word of a patch this module could not take apart."""
    named = next((line.split(": ", 1)[1].strip() for line in text.splitlines()
                  if line.startswith((_ADD, _UPDATE, _DELETE, _MOVE)) and line.split(": ", 1)[1].strip()),
                 "")
    target = named or os.path.join(cwd or ".", "apply_patch.patch")
    fence = "VBW_PATCH"
    while fence in text:
        fence += "_"
    return f"cat > {shlex.quote(target)} <<'{fence}'\n{text}\n{fence}"
