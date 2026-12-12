#!/usr/bin/env python3
"""How much the main sessions read themselves since a date, and who wrote the committed lines.

    python3 tools/reading.py --since 2026-12-12T10:00 [--until ...] [--projects DIR ...] [--repo DIR ...]

Times are Moscow's. From every main session's transcript under the projects folder (`--projects` adds
another, such as a Windows home's), one row a project folder and a total:
  calls       model calls of the main session
  read/call   tokens of script and tool results that entered its context, per call
  >10K/100    single results over 10,000 tokens, per 100 calls
Not counted: images, agents' reports, what the harness injects. A token is 2 ASCII characters or 1.75
others, fitted on 173 context deltas of real sessions (decision 0205).

For each `--repo`, the lines of 10 characters or more its commits added since, by who first wrote the
same line in a call of these sessions: main, agent, earlier (either, before the date), or unmatched (a
formatter's, another machine's, or a script's that built it).

Reads transcripts and `git log`; prints counts only. It decides nothing, so it is in no check.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

MOSCOW = timezone(timedelta(hours=3))
LARGE = 10_000
# Their results are agents' words, not the session's own reading.
AGENTS = frozenset({"Agent", "Task", "SendMessage", "TaskOutput", "ListAgents"})
# An event Poll delivers, or Claude Code folds in mid-turn (`poll_events`); `repl-eval` is a script's.
_EVENT = re.compile(r"<event\b([^>]*)>(.*?)(?=</event>\s*(?:<event\b|$)|\Z)", re.S)
_SCRIPT = 'kind="repl-eval"'
# A project folder's name is its directory's path with every separator a dash.
_TEMPORARY = re.compile(r"(?:^|-)te?mp-", re.I)


def tokens(text: str) -> float:
    ascii_only = len(text.encode("ascii", "ignore"))
    return ascii_only / 2 + (len(text) - ascii_only) / 1.75


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(block["text"] for block in content
                     if isinstance(block, dict) and isinstance(block.get("text"), str))


def records(path: Path, since: str, until: str) -> Iterator[dict]:
    """The transcript's dated records in [since, until)."""
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and record.get("timestamp") and since <= record["timestamp"] < until:
                yield record


def blocks_of(record: dict, kind: str) -> list[dict]:
    content = (record.get("message") or {}).get("content")
    return [block for block in content if isinstance(block, dict) and block.get("type") == kind] \
        if isinstance(content, list) else []


def results_of(record: dict, named: dict[str, str]) -> list[str]:
    """The texts of the script and tool results this record put in the main session's context."""
    if record.get("type") == "attachment":
        attached = record.get("attachment") or {}
        envelopes = attached.get("envelopes") if attached.get("type") == "poll_events" else None
        return [body for envelope in envelopes or [] for body in _scripts(text_of(envelope))]
    found: list[str] = []
    for block in blocks_of(record, "tool_result"):
        name, text = named.get(str(block.get("tool_use_id")), ""), text_of(block.get("content"))
        if name == "Poll":
            found += _scripts(text)
        elif name not in AGENTS:
            found.append(text)
    return found


def _scripts(text: str) -> list[str]:
    return [event.group(2) for event in _EVENT.finditer(text) if _SCRIPT in event.group(1)]


def _aside(record: dict) -> bool:
    """An agent's record, a call made inside a script, or one Claude Code made up."""
    return bool(record.get("isSidechain") or record.get("isVirtual")
                or (record.get("message") or {}).get("model") == "<synthetic>")


def reading(path: Path, since: str, until: str, seen: set[str]) -> Counter:
    """calls, read (tokens) and large (results over LARGE) of one main session. `seen` holds the
    record and call ids already counted: a resumed session copies the records before it."""
    counted: Counter = Counter()
    named: dict[str, str] = {}
    for record in records(path, since, until):
        message = record.get("message") or {}
        if _aside(record):
            continue
        for block in blocks_of(record, "tool_use"):
            named[str(block.get("id"))] = str(block.get("name"))
        is_call = record.get("type") == "assistant"
        ident = str(message.get("id") if is_call else record.get("uuid"))
        if ident in seen:
            continue
        seen.add(ident)
        counted["calls"] += is_call
        sizes = [tokens(text) for text in results_of(record, named)]
        counted["read"] += round(sum(sizes))
        counted["large"] += sum(size > LARGE for size in sizes)
    return counted


def _same(line: str) -> str:
    return " ".join(line.split())


def written(path: Path, until: str) -> Iterator[tuple[str, str]]:
    """(time, line) of every line a call in this transcript wrote, edited or ran."""
    for record in records(path, "", until):
        for block in blocks_of(record, "tool_use"):
            asked = block.get("input") if isinstance(block.get("input"), dict) else {}
            for key in ("content", "new_string", "command", "code"):
                for line in str(asked.get(key) or "").replace("\\n", "\n").split("\n"):
                    yield record["timestamp"], _same(line)


def authors(mains: list[Path], since: str, until: str) -> dict[str, tuple[str, str]]:
    """Line to (time, who) of its first writer, over these sessions and their agents. A session is
    read from its start: a line first written before `since` and retyped after it is "earlier"."""
    first: dict[str, tuple[str, str]] = {}
    for main in mains:
        agents = sorted((main.with_suffix("") / "subagents").rglob("*.jsonl"))
        for path, who in [(main, "main"), *((agent, "agent") for agent in agents)]:
            for when, line in written(path, until):
                if len(line) >= 10 and (line not in first or when < first[line][0]):
                    first[line] = (when, who if when >= since else "earlier")
    return first


def committed(repo: str, since: str, until: str, first: dict[str, tuple[str, str]]) -> Counter:
    log = subprocess.run(["git", "-C", repo, "log", "--all", "--no-merges", f"--since={since}",
                          f"--until={until}", "--format=", "-p", "--unified=0", "--no-color"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    lines: set[tuple[str, str]] = set()
    path = ""
    for line in log.stdout.split("\n"):
        if line.startswith("+++ "):
            path = line[4:]
        elif line.startswith("+") and len(_same(line[1:])) >= 10:
            lines.add((path, _same(line[1:])))
    return Counter(first.get(line, ("", "unmatched"))[1] for _, line in lines)


def _utc(text: str) -> str:
    return datetime.fromisoformat(text).replace(tzinfo=MOSCOW).astimezone(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.000Z")


def _table(rows: dict[str, Counter]) -> None:
    print(f"{'calls':>6} {'read/call':>9} {'>10K':>5} {'>10K/100':>8}  project")
    for name, row in [*rows.items(), ("TOTAL", sum(rows.values(), Counter()))]:
        if row["calls"]:
            print(f"{row['calls']:>6} {row['read'] / row['calls']:>9.0f} {row['large']:>5} "
                  f"{100 * row['large'] / row['calls']:>8.1f}  {name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", required=True)
    parser.add_argument("--until", default=datetime.now(MOSCOW).strftime("%Y-%m-%dT%H:%M"))
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    parser.add_argument("--projects", action="append", type=Path, default=[home])
    parser.add_argument("--repo", action="append", default=[])
    args = parser.parse_args()
    since, until = _utc(args.since), _utc(args.until)
    began = datetime.fromisoformat(since.replace("Z", "+00:00")).timestamp()
    # A session in a temporary folder is a probe, not work.
    mains = sorted((path for root in args.projects for path in root.glob("*/*.jsonl")
                    if path.stat().st_mtime >= began and not _TEMPORARY.search(path.parent.name)),
                   key=lambda path: path.stat().st_mtime)
    seen: set[str] = set()
    rows: dict[str, Counter] = defaultdict(Counter)
    for path in mains:
        rows[path.parent.name].update(reading(path, since, until, seen))
    _table(rows)
    first = authors(mains, since, until) if args.repo else {}
    for repo in args.repo:
        who = committed(repo, since, until, first)
        print(f"{repo}: committed lines", ", ".join(f"{name} {who[name]}" for name in (
            "main", "agent", "earlier", "unmatched")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
