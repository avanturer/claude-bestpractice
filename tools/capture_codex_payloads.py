#!/usr/bin/env python3
r"""Rewrite `tests/fixtures/codex` from a directory of hook payloads captured on a real Codex.

The capture is one JSON file per hook call: the spike's probe (`capture.py`, put on every event of a
Codex hooks file) writes a record whose `stdin_json` is the payload, and a bare payload is read as
it is. One fixture is kept per event and, for a tool call, per tool, the earliest captured: `<Event>.json`,
`<Event>.<tool>.json`, and `<Event>.subagent.<tool>.json` for a subagent's call. Run it after a Codex
upgrade: `tests/test_codex_*.py` and the doctor's `CODEX_EVENTS` are held to these shapes, so a field
Codex renamed fails a test instead of a gate in a founder's session.

The fixtures are committed: every user name a path carries (`C:\Users\<name>`, `/home/<name>`,
`/Users/<name>`) becomes `founder` wherever it appears, and every account or user id, email
address and the like becomes `redacted`, in the payload's fields and in text that quotes JSON.
A fixture the capture has no payload for is left as it was. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "codex"
FOUNDER = "founder"
REDACTED = "redacted"
# The home directory of a Windows, Linux or macOS user, in either separator.
_HOME = re.compile(r"(?i)(?:\b[A-Z]:[\\/]+Users[\\/]+|/home/|/Users/)([^\\/\s\"':;]+)")
# Names a home directory has that are nobody's.
_NOBODY = {FOUNDER, "public", "default", "all users", "default user"}
_ID_KEY = re.compile(r"(?i)(?:^|_)(?:account|user|org|organization)_?id$|^e-?mail$")
# The same key quoted inside text, as a tool's output quotes JSON, escaped or not.
_ID_IN_TEXT = re.compile(r'(\\?"[A-Za-z_]*(?:account|user|org|organization)_?id\\?"\s*:\s*\\?")'
                         r'[^"\\]*', re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# The events whose fixture is one per tool; a PermissionRequest names its tool too, and keeps one.
_TOOL_CALLS = ("PreToolUse", "PostToolUse")


def payload_of(record: object) -> dict | None:
    """The hook payload in a captured file: the probe's `stdin_json`, or the file itself."""
    if isinstance(record, dict) and "stdin_json" in record:
        record = record["stdin_json"]
    if isinstance(record, dict) and isinstance(record.get("hook_event_name"), str):
        return record
    return None


def fixture_name(payload: dict) -> str:
    event = payload["hook_event_name"]
    tool = payload.get("tool_name")
    if event not in _TOOL_CALLS or not isinstance(tool, str) or not tool:
        return f"{event}.json"
    return ".".join([event, *(["subagent"] if payload.get("agent_id") else []), tool, "json"])


def user_names(value: object) -> set[str]:
    """Every user name a home directory in `value` carries."""
    names: set[str] = set()
    if isinstance(value, dict):
        for item in value.values():
            names |= user_names(item)
    elif isinstance(value, list):
        for item in value:
            names |= user_names(item)
    elif isinstance(value, str):
        names |= {name for name in _HOME.findall(value) if name.lower() not in _NOBODY}
    return names


def scrub(value: object, names: set[str], key: str = "") -> object:
    """`value` with every name in `names` made `founder` and every id an account carries redacted."""
    if isinstance(value, dict):
        return {k: scrub(item, names, k) for k, item in value.items()}
    if isinstance(value, list):
        return [scrub(item, names) for item in value]
    if not isinstance(value, str):
        return value
    if _ID_KEY.search(key):
        return REDACTED
    for name in sorted(names, key=len, reverse=True):
        value = re.sub(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", FOUNDER, value, flags=re.I)
    value = _ID_IN_TEXT.sub(lambda match: match.group(1) + REDACTED, value)
    return _EMAIL.sub(f"{FOUNDER}@example.com", value)


def _capture_order(path: Path) -> tuple:
    """Earliest first: the probe's timestamp, else the call number in the file's name."""
    try:
        stamp = json.loads(path.read_text(encoding="utf-8")).get("ts")
    except (ValueError, AttributeError, OSError):
        stamp = None
    numbers = [int(n) for n in re.findall(r"\d+", path.stem)]
    return (stamp if isinstance(stamp, (int, float)) else float("inf"), numbers, path.name)


def recapture(captured: Path, out: Path) -> dict[str, str]:
    """Write one fixture per event and tool from `captured` into `out`; the files written, by the
    capture each came from."""
    kept: dict[str, dict] = {}
    source: dict[str, str] = {}
    for path in sorted(captured.glob("*.json"), key=_capture_order):
        try:
            payload = payload_of(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, OSError):
            payload = None
        if payload is None:
            continue
        name = fixture_name(payload)
        if name not in kept:
            kept[name], source[name] = payload, path.name
    out.mkdir(parents=True, exist_ok=True)
    names = user_names(list(kept.values()))
    for name, payload in kept.items():
        text = json.dumps(scrub(payload, names), indent=1, ensure_ascii=False) + "\n"
        (out / name).write_text(text, encoding="utf-8")
    return source


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("captured", type=Path, help="the directory of captured payloads, one JSON per hook call")
    parser.add_argument("--out", type=Path, default=FIXTURES, help="where the fixtures go (default: %(default)s)")
    args = parser.parse_args(argv)
    if not args.captured.is_dir():
        parser.error(f"{args.captured} is not a directory")
    source = recapture(args.captured, args.out)
    if not source:
        print(f"no hook payload in {args.captured}", file=sys.stderr)
        return 1
    for name, came_from in sorted(source.items()):
        print(f"  {name}  <- {came_from}")
    untouched = sorted(p.name for p in args.out.glob("*.json") if p.name not in source)
    if untouched:
        print("not in this capture, left as they were: " + ", ".join(untouched))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
