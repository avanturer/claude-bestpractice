#!/usr/bin/env python3
"""How often each gate refused, and how often it was likely wrong, over this machine's sessions.

    python3 tools/refusals.py [--days N]      (make refusals)

The founder's measure of a stable plugin is the number of wrong refusals per gate, and the defect
reports undercount them: `loop_detect` refused 355 calls wrongly in two weeks and was the subject of
no issue. A refusal's rule is the first words of its reason, with paths, quoted text and numbers
taken out. Two signs of a wrong one are counted for each rule:
  - same next: the session's next call is the refused call again, as written;
  - founder next: the founder spoke before the session's next call.

A refusal is a failed result that starts with the hook's words, or a Stop message that does; the
same words anywhere else are a quote. In Code Mode each call a script makes is recorded on its own,
so each refusal inside one script is counted, and compared with the next call the script makes.

It reads the transcripts `tools/replay.py` reads (`replay.transcripts`) and prints one table.
Nothing is run and nothing leaves the machine. Not part of `check-fast`: it decides nothing.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "plugin" / "lib"))
from replay import transcripts  # noqa: E402
from vibecode_bestway import formerly  # noqa: E402

# The plugin's voice, and the one it spoke in before 4.0.0: a transcript keeps both.
MARKS = ("vibecode-bestway: ", f"{formerly.VOICE} ")
_A_MARK = re.compile("|".join(map(re.escape, MARKS)))
# The event a refusal came from, as Claude Code words it at the START of the failed result the
# session reads. Anywhere else it is a quote: a Read of a transcript, a grep, a REPL script's output.
_TOOL_REFUSAL = re.compile(r"(?:Permission denied for \w+: )?"
                           r"(PreToolUse|PostToolUse|PermissionRequest):\w+ hook error: (?:"
                           + _A_MARK.pattern + ")")
# A Stop refusal is a user message of its own, plain or (since 2.1.3xx) as a task notification.
_STOP_REFUSAL = re.compile(r"(?:<task-notification>\s*<summary>)?Stop hook feedback")
# Code Mode's tools: the calls a script makes are recorded on their own (`isVirtual`), and each
# of those is the call a refusal and a retry are about, not the script that holds it.
_HOLDERS = frozenset({"REPL", "Poll"})
_NOISE = re.compile(r"`[^`]*`|'[^'\n]*'|\"[^\"\n]*\"|\S*[/\\@=<>]\S*|#?\d[\w.:-]*|[`\"]|\s—\s")
WORDS = 6


def rule(reason: str) -> str:
    """The first words of a refusal's reason, with what varies between two refusals taken out."""
    words = [word.strip(",.:;()[]") for word in _NOISE.sub(" ", reason[:4000]).split()]
    return " ".join([word for word in words if word][:WORDS]).lower() or "(cut off in the transcript)"


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(_text(block.get("content") if block.get("type") == "tool_result"
                               else block.get("text")) for block in content if isinstance(block, dict))
    return ""


def _human(record: dict) -> bool:
    origin = record.get("origin")
    return record.get("type") == "user" and isinstance(origin, dict) and origin.get("kind") == "human"


def events(path: Path):
    """Each record of a transcript that matters here, in order: ("call", id, call), ("refused",
    id, gate, reason), ("founder",)."""
    try:
        lines = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return
    with lines:
        for line in lines:
            if not _A_MARK.search(line) and '"tool_use"' not in line and '"human"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            yield from _read(record) if isinstance(record, dict) else ()


def _read(record: dict):
    content = (record.get("message") or {}).get("content") if record.get("type") in (
        "user", "assistant") else None
    if _human(record):
        yield ("founder",)
        return
    blocks = [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []
    yield from filter(None, map(_of_block, blocks))
    if record.get("type") == "user" and isinstance(content, str) and \
            _STOP_REFUSAL.match(content) and _A_MARK.search(content):
        yield ("refused", record.get("uuid"), "Stop", _A_MARK.split(content, 1)[1])


def _of_block(block: dict) -> tuple | None:
    """A call, or a refusal of one, or None for any other block."""
    if block.get("type") == "tool_use":
        return None if block.get("name") in _HOLDERS else (
            "call", block.get("id"), json.dumps([block.get("name"), block.get("input")], sort_keys=True))
    failed = block.get("type") == "tool_result" and block.get("is_error") is True
    found = _TOOL_REFUSAL.match(_text(block.get("content"))) if failed else None
    return ("refused", block.get("tool_use_id"), found.group(1), found.string[found.end():]) if found else None


def tally(files: list[Path]) -> dict[tuple[str, str], list[int]]:
    """(gate, rule) to [refusals, same next, founder next], each refusal counted once however many
    transcripts carry it."""
    table: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])
    seen: set = set()
    for path in files:
        calls: dict = {}
        waiting: list = []
        for event in events(path):
            if event[0] == "call":
                calls[event[1]] = event[2]
                for key, refused in waiting:
                    table[key][1] += refused is not None and refused == event[2]
                waiting = []
            elif event[0] == "founder":
                for key, _refused in waiting:
                    table[key][2] += 1
                waiting = []
            elif event[1] not in seen:
                seen.add(event[1])
                key = (event[2], rule(event[3]))
                table[key][0] += 1
                waiting.append((key, calls.get(event[1])))
    return table


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--days", type=float, default=14)
    parser.add_argument("--min", type=int, default=2, help="leave out rules refused fewer times")
    args = parser.parse_args()
    table = tally(transcripts(args.days))
    rows = sorted(((n, same, founder, gate, said) for (gate, said), (n, same, founder)
                   in table.items() if n >= args.min), reverse=True)
    total = sum(row[0] for row in table.values())
    print(f"refusals: {total} over {args.days:g} day(s), {len(table)} rule(s)")
    print(f"{'refused':>7} {'same next':>9} {'founder':>7}  hook         rule")
    for n, same, founder, gate, said in rows:
        print(f"{n:>7} {same / n:>9.0%} {founder / n:>7.0%}  {gate:<12} {said}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
