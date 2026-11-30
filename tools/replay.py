#!/usr/bin/env python3
"""Ask this tree's gates, and the trunk's, about every call this machine's sessions really made.

    python3 tools/replay.py [--days N] [--against REF] [--all]

A gate's rules are written against the cases somebody thought of. The founder's sessions make
thousands of calls nobody thought of, in every project on the machine, and every wrong refusal
filed so far was one of those, met by a session in the middle of real work: a brace in a
`python3 -c` read as a pattern naming the plugin's state from a linked tree (#417), an empty
`LLM_API_KEY=` in an `.env.example` that took the next line for its value (#421), the NAME of an
environment variable read as the secret it names (#422). The suite holds the inputs filed so
far (`tests/test_ordinary_calls_are_not_refused.py`); this holds the ones not filed yet.

It reads the transcripts under `~/.claude/projects` (every project's), takes each Bash line in
the directory its session stood in and each Write and Edit body, and asks the parsers the gates
refuse by:
  - a shell line naming the plugin's own state outside a plain read (`guarded_state_named`);
  - a write carrying what reads as a credential (`redact.find`).
Asked twice, of this tree and of `--against` (the trunk, `origin/main`, by default), each in a
process of its own, and it fails when this tree refuses a call the other let through: a release
may not start refusing work it used to allow without saying so. A refusal that is meant is
accepted by its id in `tools/replay-accepted.json`, with the reason. `--all` lists every call
this tree refuses, for finding the wrong refusals both trees share.

Nothing is run: lines are only parsed, by the functions the gate uses. Nothing leaves the
machine, and what is printed is scrubbed. With no transcripts, as in CI, there is nothing to
ask and it passes; with no `--against` to read, it lists and does not compare.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.machinery
import importlib.util
import inspect
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACCEPTED = ROOT / "tools" / "replay-accepted.json"
SHOWN = 30


def transcripts(days: float) -> list[Path]:
    """Every session transcript on this machine written to in the last `days` days."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    cut = time.time() - days * 86400
    found = []
    for path in (home / "projects").rglob("*.jsonl"):
        try:
            if path.stat().st_mtime >= cut:
                found.append(path)
        except OSError:
            continue
    return found


def harvest(files: list[Path]) -> list[dict]:
    """The calls a gate judges by its parsers, once each: a Bash line with the directory it ran
    in, a Write's content, an Edit's replacement."""
    calls: dict[str, dict] = {}
    for path in files:
        for call in _calls_in(path):
            calls.setdefault(call["id"], call)
    return list(calls.values())


def _calls_in(path: Path):
    """Each call one transcript records, as `_call` reads it."""
    try:
        lines = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return
    with lines:
        for line in lines:
            record = _tool_use_record(line)
            content = (record.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                call = _call(block, str(record.get("cwd") or ""))
                if call is not None:
                    yield call


def _tool_use_record(line: str) -> dict:
    if '"tool_use"' not in line:
        return {}
    try:
        record = json.loads(line)
    except ValueError:
        return {}
    return record if isinstance(record, dict) else {}


def _call(block, cwd: str) -> dict | None:
    if not isinstance(block, dict) or block.get("type") != "tool_use":
        return None
    given = block.get("input")
    if not isinstance(given, dict):
        return None
    kind, text = _what_it_asks(str(block.get("name") or ""), given)
    if not kind:
        return None
    cwd = cwd if kind == "bash" else ""
    digest = hashlib.sha256(f"{kind}\0{cwd}\0{text}".encode("utf-8", "surrogatepass")).hexdigest()
    # The file a write lands in, whose grammar `redact.find` reads it by; kept out of the id, so
    # a call accepted before it was recorded keeps its id.
    path = str(given.get("file_path") or "") if kind == "write" else ""
    return {"id": digest[:16], "kind": kind, "cwd": cwd, "text": text, "path": path}


def _what_it_asks(tool: str, given: dict) -> tuple[str, str]:
    """The parser a call is asked of and its text; ("", "") for none. A write outside every
    repository is no gate's business, so none is asked of it here."""
    if tool == "Bash" and given.get("command"):
        return "bash", str(given["command"])
    body = given.get("content") or given.get("new_string")
    if tool in ("Write", "Edit") and body and _in_a_tree(Path(str(given.get("file_path") or "/"))):
        return "write", str(body)
    return "", ""


def _in_a_tree(path: Path) -> bool:
    return any((parent / ".git").exists() for parent in path.parents)


def judge(root: Path, calls_file: Path) -> dict[str, str]:
    """What the gates of the tree at `root` refuse among the calls in `calls_file`: call id to
    the detector that would refuse it. Run in a process of its own per tree."""
    sys.path.insert(0, str(root / "plugin" / "lib"))
    from claude_bestpractice import redact  # noqa: PLC0415 - the tree's own copy, by design

    loader = importlib.machinery.SourceFileLoader("pre_tool", str(root / "plugin" / "bin" / "pre-tool"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    gate = importlib.util.module_from_spec(spec)
    loader.exec_module(gate)
    refused: dict[str, str] = {}
    for call in json.loads(calls_file.read_text(encoding="utf-8")):
        try:
            if call["kind"] == "bash":
                here = Path(call["cwd"]) if call["cwd"] else Path.home()
                if gate.guarded_state_named(call["text"], here, _tier_b(here)):
                    refused[call["id"]] = "names the plugin's state"
            else:
                found = _found(redact, call)
                if found:
                    refused[call["id"]] = "credential: " + ", ".join(found)
        except Exception as failed:  # noqa: BLE001 - a line a parser dies on is a finding
            refused[call["id"]] = f"parser failed: {type(failed).__name__}"
    return refused


def _found(redact, call: dict) -> list[str]:
    """What `redact.find` refuses in a write, read by the file's grammar where the tree asked
    reads one: a trunk from before it did takes no path."""
    if "path" in inspect.signature(redact.find).parameters:
        return redact.find(call["text"], call.get("path") or None)
    return redact.find(call["text"])


def _tier_b(here: Path) -> Path:
    """Where Tier B is for the tree holding `here`, read off its `.git` as git reads it."""
    for parent in (here, *here.parents):
        dot_git = parent / ".git"
        if dot_git.is_dir():
            return dot_git / "claude-bestpractice"
        if dot_git.is_file():
            try:
                own = Path(dot_git.read_text(encoding="utf-8").split(":", 1)[1].strip())
                common = (own / "commondir").read_text(encoding="utf-8").strip()
                return (own / common).resolve() / "claude-bestpractice"
            except (OSError, IndexError):
                break
    return Path("/nonexistent/claude-bestpractice")


def tree_of(ref: str, into: Path) -> Path | None:
    """`plugin/` as `ref` has it, unpacked under `into`; None where git cannot give it."""
    done = subprocess.run(["git", "archive", "--format=tar", ref, "plugin"], cwd=str(ROOT),
                          capture_output=True, timeout=120)
    if done.returncode != 0:
        return None
    with tarfile.open(fileobj=io.BytesIO(done.stdout)) as archive:
        members = [member for member in archive.getmembers() if member.isfile() or member.isdir()]
        if hasattr(tarfile, "data_filter"):
            archive.extractall(into, members=members, filter="data")
        else:
            archive.extractall(into, members=members)
    return into


def asked(root: Path, calls_file: Path) -> dict[str, str]:
    done = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--judge",
                           str(root), str(calls_file)], capture_output=True, text=True,
                          timeout=1800, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    if done.returncode != 0:
        raise SystemExit(f"replay: the gates of {root} could not be asked:\n{done.stderr[-2000:]}")
    return json.loads(done.stdout)


def shown(call: dict, why: str) -> str:
    sys.path.insert(0, str(ROOT / "plugin" / "lib"))
    from claude_bestpractice import redact  # noqa: PLC0415

    where = f" (in {call['cwd']})" if call["cwd"] else ""
    return f"  {call['id']}  {why}{where}\n      {redact.scrub(' '.join(call['text'].split()))[:220]}"


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--days", type=float, default=14, help="days of transcripts to read")
    parser.add_argument("--against", default="origin/main", help="the tree to compare with")
    parser.add_argument("--all", action="store_true", help="list every call this tree refuses")
    parser.add_argument("--judge", nargs=2, metavar=("ROOT", "CALLS"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.judge:
        print(json.dumps(judge(Path(args.judge[0]), Path(args.judge[1]))))
        return 0
    calls = harvest(transcripts(args.days))
    if not calls:
        print(f"replay: no calls in the last {args.days:g} day(s) of transcripts here; nothing to ask")
        return 0
    with tempfile.TemporaryDirectory(prefix="bp-replay-") as scratch:
        calls_file = Path(scratch) / "calls.json"
        calls_file.write_text(json.dumps(calls), encoding="utf-8")
        mine = asked(ROOT, calls_file)
        base_root = tree_of(args.against, Path(scratch) / "base")
        theirs = asked(base_root, calls_file) if base_root else None
    by_id = {call["id"]: call for call in calls}
    told(mine, theirs, by_id, args)
    if theirs is None:
        print(f"replay: {args.against} could not be read, so nothing was compared")
        return 0
    return compared(mine, theirs, by_id, args.against)


def told(mine: dict[str, str], theirs: dict[str, str] | None, by_id: dict[str, dict], args) -> None:
    """The counts, and with `--all` every call this tree refuses."""
    print(f"replay: {len(by_id)} distinct calls over {args.days:g} day(s); this tree refuses "
          f"{len(mine)}" + ("" if theirs is None else f", {args.against} refuses {len(theirs)}"))
    if args.all:
        for call_id, why in sorted(mine.items(), key=lambda item: item[1]):
            print(shown(by_id[call_id], why))


def compared(mine: dict[str, str], theirs: dict[str, str], by_id: dict[str, dict], against: str) -> int:
    """Say what this tree refuses that `against` let through, and fail for any not accepted."""
    accepted = json.loads(ACCEPTED.read_text(encoding="utf-8")) if ACCEPTED.is_file() else {}
    new = {call_id: why for call_id, why in mine.items()
           if call_id not in theirs and call_id not in accepted}
    print(f"replay: {sum(1 for call_id in theirs if call_id not in mine)} call(s) {against} "
          "refuses are let through here")
    if not new:
        print("replay: no call is refused here that was let through before")
        return 0
    print(f"replay: {len(new)} call(s) this machine's sessions made are refused here and were not "
          f"by {against}. Each is a wrong refusal to fix, or one that is meant, accepted by its id "
          f"in {ACCEPTED.relative_to(ROOT)} with the reason:")
    for call_id, why in list(new.items())[:SHOWN]:
        print(shown(by_id[call_id], why))
    return 1

if __name__ == "__main__":
    raise SystemExit(main())
