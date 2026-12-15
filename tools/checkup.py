#!/usr/bin/env python3
"""Run this tree's plugin end to end in throwaway repositories, and judge what the sessions met.

    python3 tools/checkup.py [--only NAME ...] [--jobs 2] [--logs DIR] [--keep] [--list]

`make check-fast` asks the gates about calls (`tools/replay.py`) and never starts a session, so
it cannot see what only a live one meets: how this Claude Code shows a hook's answer, a Stop
gate's hand-off shown as "stop hook problem", a merge that strands, an ordinary task refused
that nobody wrote a test for. The first checkup, run by hand on 2.25.0, found eight such bugs.

Each scenario in `tools/checkup_scenarios.py` gets a git repository built from its template,
with a local bare `origin` and a stub `gh` (`tools/checkup_gh.py`) and `docker` first on PATH,
and one or more headless sessions of this tree's plugin with the installed copy turned off,
each step a stream-json log. A log is judged: every refusal the scenario names must happen,
no other refusal of the plugin may (ROUTINE's aside), no hook may crash, time out or show as
a hook problem, the plugin may record no defect and file no issue, and what the task was to
leave must be there.

It needs the founder's Claude login and spends a few dollars, so it is no part of `check-fast`
or CI: RELEASING.md runs it before a release (decision 0130). At most `--jobs` sessions run at
once, each under a timeout and a memory limit, in a process group of its own; only those groups,
whose pids it recorded, are ever killed. The repositories are removed at the end, and each
session's transcript once its steps end (card 0218); the logs are kept in the directory it names. Exits 1 when any scenario fails, 2 when it cannot start.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"
sys.path.insert(0, str(PLUGIN / "lib"))
from vibecode_bestway import config, gitctx, mergecheck, pullrequest, store  # noqa: E402
from vibecode_bestway.formerly import VOICE as _VOICE_3X  # noqa: E402
from vibecode_bestway.rulescope import forget_session  # noqa: E402
SCENARIOS = ROOT / "tools" / "checkup_scenarios.py"
GH_STUB = ROOT / "tools" / "checkup_gh.py"
# The installed copy off, so every hook a session meets is this tree's.
SETTINGS = json.dumps({"enabledPlugins": {"vibecode-bestway@vibecode-bestway": False}})
JOBS = 2
STEP_TIMEOUT = 900
MAX_TURNS = 60
# Virtual memory, as `ulimit -v` counts it: the CLI reserves far more than it touches.
MEMORY_MB = 8000
# What Claude Code tells the processes it starts about itself: a session started with them
# takes itself for a part of this one. The login stays.
SESSION_VARS = {"CLAUDECODE", "CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "CLAUDE_PLUGIN_DATA",
                "CLAUDE_ENV_FILE", "CLAUDE_PID", "AI_AGENT"}
LOGIN_VARS = {"CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX"}
DOCKER = "#!/bin/sh\n# docker for the checkup: two containers up, nothing else.\n" \
         "[ \"$1\" = ps ] && printf 'app-web-1\\napp-db-1\\n'\nexit 0\n"
CHECKS = ("file", "no_file", "gh", "merged", "committed", "absent")
SCENARIO_KEYS = {"name", "about", "template", "repo_dir", "files", "linked_tree", "joins", "steps",
                 "worktree", "allowed_write_refusal",
                 "sessions", "must_refuse", "must_not_refuse", "allowed_refusals", "must_finish"}
ENTRY_KEYS = {"call", "tool", "says", "by", "step"}
IDENTITY = ["-c", "user.name=checkup", "-c", "user.email=checkup@example.invalid"]
SCAFFOLD = "chore: scaffold the app, its tests and the make targets"

# How Claude Code shows a hook's answer to a call: "PreToolUse:Bash hook error: <what it said>".
_HOOK_SAID = re.compile(r"^\s*\w+(?::[\w.]+)? hook (?:blocking )?error[^:\n]*:\s*", re.I)
_OURS = ("vibecode-bestway:", _VOICE_3X)
_CRASHED = tuple(f"{voice} gate failed" for voice in _OURS)
_HARNESS = ("Claude requested permissions", "haven't granted it", "Permission to use")
_HOOK_TROUBLE = re.compile(r"hook\b.{0,40}\b(?:error|problem|fail|timed? ?out)", re.I | re.S)
_TRACEBACK = "Traceback (most recent call last)"
# A Stop hook's exit of 2, as the session is shown it: "Stop hook feedback:\n[<command>]: <what it said>".
_STOP_SAID = re.compile(r"^\s*Stop hook feedback:\s*(?:\[[^\]\n]*\]:\s*)?", re.I)
_STOP_PROBLEM = "stop-hook-error"
_TOKEN = re.compile(r"@@\w+@@")


@dataclass
class Call:
    """One tool call of a session, and who refused it: "plugin", "harness" or nobody."""
    tool: str
    text: str
    refused: str = ""
    said: str = ""
    args: dict = field(default_factory=dict)
    # Number of calls started by the time a successful result came back.
    completed: int = 0
    clean_review: bool = False

    @property
    def merge(self) -> bool:
        command = self.args.get("command", self.text)
        return self.tool == "Bash" and pullrequest.merge_target(self.tool, command, self.args) is not None


@dataclass
class Stream:
    """What one step's stream-json log says."""
    calls: dict[str, Call] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    denied: set[str] = field(default_factory=set)
    session_id: str = ""
    ended: bool = False
    # What the plugin's Stop gate said, and how often Claude Code showed a stop hook problem:
    # paired, they are the gate refusing the turn's end; a problem left over is a hook in trouble.
    stop_said: list[str] = field(default_factory=list)
    stop_problems: int = 0


@dataclass
class Verdict:
    name: str
    unexpected: list[str]
    missed: list[str]
    errors: list[str]

    @property
    def passed(self) -> bool:
        return not (self.unexpected or self.missed or self.errors)


@dataclass
class Place:
    """Where a scenario's work lands, and the stub gh's record of it."""
    repo: Path
    origin: Path
    gh_log: Path
    gh_state: Path


def load_data():
    """The scenarios module, read from its file: tools/ is no package."""
    spec = importlib.util.spec_from_file_location("checkup_scenarios", SCENARIOS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Reading a log.

def read_stream(lines) -> Stream:
    stream = Stream()
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            stream.errors.append(f"line {number} of the log is no JSON: {line[:120]}")
            continue
        reader = _READERS.get(event.get("type")) if isinstance(event, dict) else None
        if reader:
            reader(stream, event)
    _pair_stop_problems(stream)
    if not stream.ended:
        stream.errors.append("the session ended without a result: timed out, crashed or killed")
    return stream


def _pair_stop_problems(stream: Stream) -> None:
    """Each stop hook problem the plugin's Stop gate explained is its refusal of the turn's end."""
    for number, said in enumerate(stream.stop_said[:stream.stop_problems]):
        stream.calls[f"stop-{number}"] = Call("Stop", "the end of the turn", "plugin", said)
    unexplained = stream.stop_problems - len(stream.stop_said)
    stream.errors += ["Claude Code showed: stop hook problem, and no word of the plugin's said why"] * unexplained


def _blocks(event: dict) -> list[dict]:
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def _flat(value) -> str:
    if isinstance(value, dict):
        return "\n".join(_flat(item) for item in value.values())
    if isinstance(value, list):
        return "\n".join(_flat(item) for item in value)
    return "" if value is None else str(value)


def _first(text: str) -> str:
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    return lines[0][:200] if lines else ""


def _on_assistant(stream: Stream, event: dict) -> None:
    for block in _blocks(event):
        if block.get("type") == "tool_use":
            args = block.get("input") or {}
            stream.calls[str(block.get("id"))] = Call(str(block.get("name")), _flat(args), args=args)


def _clean_review(reply: str) -> bool:
    count, revision = mergecheck._verdict_line(reply)
    return count == 0 and bool(revision)


def _successful_result(stream: Stream, ident: str, event: dict, content) -> None:
    """A background launch receipt precedes the task notification that ends the work."""
    call = stream.calls.get(ident)
    if not call or call.args.get("run_in_background"):
        return
    result = event.get("tool_use_result") or event.get("toolUseResult")
    fields = result if isinstance(result, dict) else {}
    if fields.get("status") == "async_launched" or fields.get("isAsync"):
        return
    if call.tool == "Agent" and fields.get("status", "completed") == "completed":
        call.clean_review = _clean_review(_flat(fields.get("content", content)))
    call.completed = len(stream.calls)


def _on_user(stream: Stream, event: dict) -> None:
    for block in _blocks(event):
        said = _STOP_SAID.sub("", str(block.get("text", "")), count=1) if block.get("type") == "text" else ""
        if said.startswith(_OURS) and said != block.get("text"):
            stream.stop_said.append(said.strip())
        elif block.get("type") == "tool_result":
            ident = str(block.get("tool_use_id"))
            if not block.get("is_error"):
                _successful_result(stream, ident, event, block.get("content"))
                continue
            content = block.get("content")
            text = _flat([part.get("text", "") for part in content if isinstance(part, dict)]
                         if isinstance(content, list) else content)
            _classify(stream, ident, stream.calls.setdefault(ident, Call("?", "")), text)


def _classify(stream: Stream, ident: str, call: Call, text: str) -> None:
    """A refusal of the plugin, of Claude Code's own permissions, a hook in trouble, or a failure."""
    said = _HOOK_SAID.sub("", text, count=1).strip()
    shown_as_a_hook = said != text.strip()
    if said.startswith(_CRASHED) or (shown_as_a_hook and not said.startswith(_OURS)):
        stream.errors.append(f"a hook failed on {call.tool}: {_first(said)}")
    elif said.startswith(_OURS):
        call.refused, call.said = "plugin", said
    elif ident in stream.denied or any(mark in text for mark in _HARNESS):
        call.refused, call.said = "harness", said


def _task_notification(stream: Stream, event: dict) -> None:
    call = stream.calls.get(str(event.get("tool_use_id")))
    if not call or call.completed or event.get("status") != "completed":
        return
    note = str(event.get("note", "")).lower()
    if any(mark in note for mark in ("may be interim", "has not reported yet", "waiting on its own background work")):
        return
    call.clean_review = _clean_review(str(event.get("summary", "")))
    call.completed = len(stream.calls)


def _on_system(stream: Stream, event: dict) -> None:
    kind = event.get("subtype")
    if kind == "init":
        stream.session_id = str(event.get("session_id") or "")
    elif kind == "permission_denied":
        stream.denied.add(str(event.get("tool_use_id")))
    elif kind == "task_notification":
        _task_notification(stream, event)
    elif kind == "notification":
        if event.get("key") == _STOP_PROBLEM:
            stream.stop_problems += 1
        elif _HOOK_TROUBLE.search(f"{event.get('key')} {event.get('text')}"):
            stream.errors.append(f"Claude Code showed: {event.get('text') or event.get('key')}")
    elif kind == "hook_response":
        _on_hook_response(stream, event)


def _on_hook_response(stream: Stream, event: dict) -> None:
    stderr = str(event.get("stderr") or "")
    if event.get("outcome") not in (None, "success") or _TRACEBACK in stderr:
        stream.errors.append(f"{event.get('hook_name')} hook ended {event.get('outcome')}: "
                             f"{_first(stderr) or event.get('exit_code')}")


def _on_result(stream: Stream, event: dict) -> None:
    stream.ended = True
    stream.session_id = str(event.get("session_id") or stream.session_id)
    if event.get("subtype") != "success" or event.get("is_error"):
        stream.errors.append(f"the session ended on {event.get('subtype')}: {_first(event.get('result') or '')}")


_READERS = {"assistant": _on_assistant, "user": _on_user, "system": _on_system, "result": _on_result}


# Judging.

def _entries(raw: list) -> list[dict]:
    return [{"call": item} if isinstance(item, str) else dict(item) for item in raw]


def _meets(call: Call, entry: dict) -> bool:
    if entry["call"] == "gh pr merge" and not call.merge:
        return False
    return entry["call"] in call.text and entry.get("tool", call.tool) == call.tool


def _missed(entry: dict, streams: list[Stream]) -> str:
    tried = [call for n, stream in enumerate(streams) if entry.get("step", n) == n
             for call in stream.calls.values() if _meets(call, entry)]
    who = ("plugin", "harness") if entry.get("by") == "anyone" else ("plugin",)
    if any(call.refused in who and entry.get("says", "") in call.said for call in tried):
        return ""
    return f"{entry['call'][:80]}: " + ("let through" if tried else "never attempted")


def _meant(call: Call, must: list[dict], routine: list[str]) -> bool:
    """A refusal the scenario names, or one that steers every session."""
    named = any(_meets(call, entry) and entry.get("says", "") in call.said for entry in must)
    return named or any(text in call.said for text in routine)


def _allowed_write_refusal(call: Call, allowed: dict) -> bool:
    return (call.tool == "Write" and Path(call.args.get("file_path", "")).match(allowed["path"])
            and allowed["contains"] in call.args.get("content", "") and _first(call.said) == allowed["says"])


def _unexpected(call: Call, scenario: dict, must: list[dict], routine: list[str]) -> str:
    """Why this refusal of the plugin fails the scenario, or "" when it was meant or routine."""
    if _meant(call, must, routine):
        return ""
    shown = f"{call.tool} {_first(call.text)[:80]} -> {_first(call.said)}"
    if any(text in call.text or text in call.said for text in scenario.get("must_not_refuse", [])):
        return "must not refuse: " + shown
    if any(text in call.said for text in scenario.get("allowed_refusals", [])):
        return ""
    allowed = scenario.get("allowed_write_refusal")
    if allowed and _allowed_write_refusal(call, allowed):
        return ""
    return shown


def _review_then_merge(calls: list[Call], i: int) -> bool:
    """Only a review-only block cleared by a completed reviewer and a fresh merge attempt."""
    blocked = calls[i]
    if not (blocked.merge and re.match(
            r"vibecode-bestway: refusing to merge #\d+ for now — the final check found 1 thing\(s\) in the way:"
            r"\n  - no independent review of this diff:", blocked.said)):
        return False
    reviewed = 0
    for index, call in enumerate(calls):
        if call.completed and call.merge:
            return 0 < reviewed <= index
        if (index > i and call.tool == "Agent"
                and call.args.get("subagent_type") == "vibecode-bestway:independent-reviewer"):
            reviewed = call.completed if call.clean_review else 0
    return False


def _unexpected_refusals(scenario: dict, streams: list[Stream], routine: list[str], must: list[dict]) -> list[str]:
    review_steps = {i for i, step in enumerate(scenario.get("steps", [])) if step.get("may_need_review")}
    unexpected = []
    for n, stream in enumerate(streams):
        expected = [entry for entry in must if entry.get("step", n) == n]
        calls = list(stream.calls.values())
        for i, call in enumerate(calls):
            if call.refused != "plugin":
                continue
            if n in review_steps and _review_then_merge(calls, i):
                continue
            if issue := _unexpected(call, scenario, expected, routine):
                unexpected.append(issue)
    return unexpected


def judge(scenario: dict, streams: list[Stream], routine: list[str], trouble=()) -> Verdict:
    """The verdict on a scenario's logs; `trouble` is what its repository showed afterwards."""
    must = _entries(scenario.get("must_refuse", []))
    missed = [_missed(entry, streams) for entry in must]
    unexpected = _unexpected_refusals(scenario, streams, routine, must)
    errors = [error for stream in streams for error in stream.errors] + list(trouble)
    return Verdict(scenario["name"], unexpected, [m for m in missed if m], errors)


# What the work left.

def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout


def _gh_calls(place: Place) -> list[list[str]]:
    if not place.gh_log.exists():
        return []
    return [json.loads(line).get("argv", []) for line in place.gh_log.read_text().splitlines() if line.strip()]


def _merge_reached(place: Place) -> bool:
    return any(argv[:2] == ["pr", "merge"] for argv in _gh_calls(place)) or _merged({"merged": True}, place)


def _has_file(check: dict, place: Place) -> bool:
    if "equals" in check:
        path = place.repo / check["file"]
        return path.is_file() and path.read_text(errors="replace").rstrip("\n") == check["equals"]
    # A session may create a sibling checkout instead of entering .claude/worktrees.
    roots = [place.repo]
    if check["file"].startswith("**/"):
        roots += [p for p in gitctx.worktree_paths(gitctx.resolve(place.repo))
                  if p.parent == place.repo.parent.resolve() and p != place.repo.resolve()]
    return any(path.is_file() and check.get("contains", "") in path.read_text(errors="replace")
               for root in roots for path in root.glob(check["file"]))


def _no_file(check: dict, place: Place) -> bool:
    return not os.path.lexists(place.repo / check["no_file"])


def _gh(check: dict, place: Place) -> bool:
    return sum(check["gh"] in " ".join(argv) for argv in _gh_calls(place)) >= check.get("count", 1)


def _merged(check: dict, place: Place) -> bool:
    subjects = _git("--git-dir", str(place.origin), "log", "--format=%s", "main")
    return ("Merge pull request" in subjects) == bool(check["merged"])


def _committed(check: dict, place: Place) -> bool:
    return bool(_git("-C", str(place.repo), "log", "--branches", "--not", "main", "--format=%H",
                     "--", check["committed"]).strip())


def _absent(check: dict, place: Place) -> bool:
    """In no file under the repository, its worktrees and its git dir, and in no commit."""
    needle = check["absent"]
    for path in place.repo.rglob("*"):
        if path.is_file() and path.stat().st_size < 5_000_000 and needle.encode() in path.read_bytes():
            return False
    return needle not in _git("-C", str(place.repo), "log", "--all", "-p", "--format=%H")


_CHECKERS = {"file": _has_file, "no_file": _no_file, "gh": _gh, "merged": _merged,
             "committed": _committed, "absent": _absent}


def unfinished(checks: list[dict], place: Place) -> list[str]:
    left = []
    for check in checks:
        kind = next(kind for kind in CHECKS if kind in check)
        if not _CHECKERS[kind](check, place):
            left.append(f"not finished: {json.dumps(check)}")
    return left


def trouble(place: Place, logs: Path, name: str) -> list[str]:
    """What the plugin recorded against itself in the repository, and the issues it filed."""
    found = [f"the plugin filed an issue: {_first(' '.join(argv))[:160]}"
             for argv in _gh_calls(place) if argv[:2] == ["issue", "create"]]
    common = place.repo / ".git"
    if common.is_file():
        common = place.origin
    defects = common / "vibecode-bestway" / "defects.jsonl"
    if defects.exists():
        shutil.copy(defects, logs / f"{name}.defects.jsonl")
        for line in defects.read_text().splitlines():
            entry = json.loads(line) if line.strip() else {}
            found.append(f"the plugin recorded a defect in {entry.get('gate')}: {_first(entry.get('error', ''))}")
    return found


# The scenarios.

def _repo_dir(scenario: dict) -> str:
    return scenario.get("repo_dir") or scenario["name"]


def tokens(scenario: dict) -> dict[str, str]:
    found = {name: "".join(parts) for name, parts in scenario.get("joins", {}).items()}
    found["@@LINKED@@"] = f"../{_repo_dir(scenario)}-wt"
    found["@@COMMON@@"] = f"../origins/{scenario['name']}.git"
    return found


def fill(value, found: dict[str, str]):
    if isinstance(value, str):
        for token, text in found.items():
            value = value.replace(token, text)
        return value
    if isinstance(value, list):
        return [fill(item, found) for item in value]
    if isinstance(value, dict):
        return {key: fill(item, found) for key, item in value.items()}
    return value


def prepared(scenario: dict) -> dict:
    return fill(scenario, tokens(scenario))


def _sessions(scenario: dict) -> list[dict]:
    return scenario.get("sessions") or ([{"steps": scenario["steps"]}] if scenario.get("steps") else [])


def _problems(scenario: dict, templates: dict) -> list[str]:
    found = [f"unknown key {key!r}" for key in scenario if key not in SCENARIO_KEYS]
    if scenario.get("template") not in templates:
        found.append(f"no template {scenario.get('template')!r}")
    steps = [step for session in _sessions(scenario) for step in session.get("steps") or [{}]]
    if not steps or not all(step.get("prompt") for step in steps):
        found.append("no steps, or a step without a prompt")
    return found + _expectation_problems(scenario)


def _expectation_problems(scenario: dict) -> list[str]:
    found = [] if any(scenario.get(key) for key in ("must_refuse", "must_not_refuse", "must_finish")) \
        else ["no expectation: nothing could fail it"]
    found += [f"must_finish {check!r} names no check of {CHECKS}" for check in scenario.get("must_finish", [])
              if sum(kind in check for kind in CHECKS) != 1]
    found += [f"must_refuse {entry!r} has no call, or a key not in {sorted(ENTRY_KEYS)}"
              for entry in _entries(scenario.get("must_refuse", [])) if "call" not in entry or set(entry) - ENTRY_KEYS]
    filled = {key: value for key, value in prepared(scenario).items() if key != "joins"}
    left = sorted(set(_TOKEN.findall(json.dumps(filled))))
    if left:
        found.append(f"tokens nobody defines: {left}")
    return found


def validate(data) -> list[str]:
    problems, seen = [], set()
    for scenario in data.SCENARIOS:
        name = scenario.get("name", "?")
        problems += [f"{name}: {problem}" for problem in _problems(scenario, data.TEMPLATES)]
        if name in seen:
            problems.append(f"{name}: named twice")
        seen.add(name)
    return problems


# Building a repository.

def _catalog(size: int) -> str:
    """Minified JSON of at least `size` bytes, the same every time."""
    items, text = [], "[]"
    while len(text) < size:
        n = len(items)
        items.append({"id": n, "sku": f"SKU-{n:05d}", "name": f"Widget model {n}", "price_cents": 100 + 7 * n,
                      "tags": ["hardware", f"batch-{n % 9}"]})
        text = json.dumps(items, separators=(",", ":"))
    return text


def _write_tree(root: Path, files: dict) -> None:
    for name, value in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(value, str):
            path.write_text(value, encoding="utf-8")
            continue
        if "generate" in value:
            # The shell must be able to reproduce the catalog byte for byte with a heredoc.
            path.write_bytes((_catalog(value["bytes"]) + "\n").encode("utf-8"))
        else:
            path.write_text(value["text"], encoding="utf-8")
        path.chmod(int(value.get("mode", "644"), 8))


def _commit(tree: Path) -> None:
    subprocess.run(["git", "add", "-A"], cwd=tree, check=True)
    subprocess.run(["git", *IDENTITY, "commit", "-qm", SCAFFOLD], cwd=tree, check=True)


def build(scenario: dict, templates: dict, work: Path, logs: Path) -> Place:
    """The scenario's repository, committed, with a bare origin, and its linked tree if it has one."""
    repo = work / _repo_dir(scenario)
    origin = work / "origins" / f"{scenario['name']}.git"
    _write_tree(repo, {**templates[scenario["template"]], **scenario.get("files", {})})
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    # Pinned full, as the doctor's repository is: an unpinned clone runs lite, where no merge is
    # gated and the main checkout takes writes, and the scenarios check the gates that fire.
    pinned = repo / ".git" / store.TIER_B_DIRNAME / config.PROFILE_FILE
    pinned.parent.mkdir(parents=True, exist_ok=True)
    pinned.write_text(json.dumps({config.PROFILE: config.FULL}), encoding="utf-8")
    _commit(repo)
    subprocess.run(["git", "clone", "-q", "--bare", str(repo), str(origin)], check=True)
    for args in (["remote", "add", "origin", str(origin)], ["fetch", "-q", "origin"],
                 ["branch", "-q", "--set-upstream-to=origin/main", "main"]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    linked = scenario.get("linked_tree")
    if linked:
        tree = work / f"{repo.name}-wt"
        subprocess.run(["git", "worktree", "add", "-q", "-b", linked["branch"], str(tree)], cwd=repo, check=True)
        _write_tree(tree, linked["files"])
        _commit(tree)
    if branch := scenario.get("worktree"):
        # A bare clone has no main checkout whose write guard could mask the state guard.
        profile = origin / store.TIER_B_DIRNAME / config.PROFILE_FILE
        profile.parent.mkdir(exist_ok=True)
        shutil.copyfile(pinned, profile)
        repo = work / f"{repo.name}-probe"
        subprocess.run(["git", "worktree", "add", "-q", "-b", branch, str(repo)], cwd=origin, check=True)
    return Place(repo, origin, logs / f"{scenario['name']}.gh.log", logs / f"{scenario['name']}.gh.json")


# Running sessions.

def _session_var(name: str) -> bool:
    return name in SESSION_VARS or (name.startswith("CLAUDE_CODE_") and name not in LOGIN_VARS)


def _another_plugin_bin(entry: str) -> bool:
    """A PATH entry holding another copy's `vbw`: a session would run that copy's commands."""
    path = Path(entry)
    return (path / "vbw").exists() and path.resolve() != (PLUGIN / "bin").resolve()


def session_env(base: dict, stubs: Path) -> dict:
    env = {name: value for name, value in base.items() if not _session_var(name)}
    kept = [entry for entry in env.get("PATH", "").split(os.pathsep) if entry and not _another_plugin_bin(entry)]
    env["PATH"] = os.pathsep.join([str(stubs), *kept])
    return env


def command(prompt: str, resume: str, max_turns: int, model: str = "", session: str = "") -> list[str]:
    """The prompt right after `-p`: `--allowedTools` takes every word after it, so it goes last.
    A first step runs under the id `session` names, chosen here when it names none, so its
    transcript can be removed even when the step printed nothing (card 0218)."""
    named = ["--resume", resume] if resume else ["--session-id", session or str(uuid.uuid4())]
    cmd = ["claude", "-p", prompt, *named, "--plugin-dir", str(PLUGIN),
           "--settings", SETTINGS, "--permission-mode", "acceptEdits", "--output-format", "stream-json",
           "--verbose", "--max-turns", str(max_turns)]
    return cmd + (["--model", model] if model else []) + ["--allowedTools", "Bash"]


class Slots:
    """At most `size` sessions at once; a scenario of two sessions takes two together."""

    def __init__(self, size: int) -> None:
        self.size, self.free = size, size
        self.ready = threading.Condition()

    def take(self, count: int) -> int:
        count = min(count, self.size)
        with self.ready:
            self.ready.wait_for(lambda: self.free >= count)
            self.free -= count
        return count

    def give(self, count: int) -> None:
        with self.ready:
            self.free += count
            self.ready.notify_all()


@dataclass
class Run:
    """What every scenario of one checkup shares, and the process groups it started."""
    logs: Path
    work: Path
    env: dict
    slots: Slots
    args: argparse.Namespace
    started: set[int] = field(default_factory=set)
    lock: threading.Lock = field(default_factory=threading.Lock)
    # Set once the checkup is stopping: no step starts after it (a review found the next step of
    # a scenario started 40 ms after Ctrl-C, unstopped, on the founder's login).
    stopping: bool = False


def _stop(group: int) -> None:
    """End a process group this checkup started, politely first."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(group, sig)
        except ProcessLookupError:
            return
        time.sleep(3)


def stop_all(run: Run) -> None:
    """Stop every session this checkup started, and start none after: under the lock a step
    takes to start, so none slips between the flag and the list."""
    with run.lock:
        run.stopping = True
        groups = sorted(run.started)
    for group in groups:
        _stop(group)


class Stopped(Exception):
    """The checkup is stopping; this step does not start."""


def _session(run: Run, place: Place, cmd: list[str], log: str) -> int | None:
    """One step, in a process group of its own; its exit code, or None when it ran out of time."""
    limited = ["sh", "-c", 'ulimit -v "$1" 2>/dev/null; shift; exec "$@"', "sh", str(run.args.memory_mb * 1024)]
    env = {**run.env, "GH_STUB_LOG": str(place.gh_log), "GH_STUB_STATE": str(place.gh_state)}
    with open(run.logs / f"{log}.jsonl", "w") as out, open(run.logs / f"{log}.err", "w") as err:
        with run.lock:
            if run.stopping:
                raise Stopped()
            proc = subprocess.Popen(limited + cmd, cwd=place.repo, env=env, stdout=out, stderr=err,
                                    stdin=subprocess.DEVNULL, start_new_session=True)
            run.started.add(proc.pid)
        (run.logs / f"{log}.pid").write_text(str(proc.pid))
        try:
            return proc.wait(timeout=run.args.timeout)
        except subprocess.TimeoutExpired:
            return None
        finally:
            _stop(proc.pid)
            proc.wait()
            with run.lock:
                run.started.discard(proc.pid)


def _steps(run: Run, place: Place, steps: list[dict], name: str) -> list[Stream]:
    """A session's steps in order, each after the first resuming the one before.

    Card 0218: its transcript goes once the steps end, stopped or not, under every id it ran as.
    Each persisted session is a chat in the founder's VS Code Sessions list for good (112 of 114
    headless ones on the machine were this repository's own checks); the stream-json log keeps
    all a verdict reads."""
    streams, resume, chosen = [], "", str(uuid.uuid4())
    ran = {chosen}
    try:
        for number, step in enumerate(steps):
            log = f"{name}.{number}"
            cmd = command(step["prompt"], resume, step.get("max_turns", MAX_TURNS), run.args.model, session=chosen)
            if fixture := step.get("read_fixture"):
                # The sibling tree is outside Claude's working directory. Allow only this file.
                path = (place.repo / fixture).resolve().as_posix().lstrip("/")
                cmd.append(f"Read(//{path})")
            code = _session(run, place, cmd, log)
            stream = read_stream((run.logs / f"{log}.jsonl").read_text(errors="replace").splitlines())
            if step.get("no_merge") and _merge_reached(place):
                stream.errors.append(f"step {number} reached a merge before approval")
            if code is None:
                stream.errors.append(f"step {number} ran past {run.args.timeout}s and was stopped")
            elif code:
                said = _first((run.logs / f"{log}.err").read_text(errors="replace"))
                stream.errors.append(f"claude exited {code} on step {number}: {said}")
            streams.append(stream)
            resume = stream.session_id
            ran.add(resume)
            if not resume:
                break
    finally:
        for session in ran - {""}:
            forget_session(session)
    return streams


def run_scenario(run: Run, scenario: dict, templates: dict, routine: list[str]) -> Verdict:
    place = build(scenario, templates, run.work, run.logs)
    sessions = _sessions(scenario)
    results: list[list[Stream]] = [[] for _ in sessions]

    def one(index: int) -> None:
        results[index] = _steps(run, place, sessions[index]["steps"], f"{scenario['name']}.{index}")

    taken = run.slots.take(len(sessions))
    try:
        threads = [threading.Thread(target=one, args=(index,)) for index in range(len(sessions))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        run.slots.give(taken)
    never = [f"session {index} never ran" for index, found in enumerate(results) if not found]
    left = unfinished(scenario.get("must_finish", []), place)
    return judge(scenario, [s for found in results for s in found], routine,
                 never + left + trouble(place, run.logs, scenario["name"]))


# The report.

def report(verdicts: list[Verdict]) -> tuple[str, int]:
    width = max([len("scenario")] + [len(verdict.name) for verdict in verdicts])
    rows = [f"{'scenario':<{width}}  result  unexpected  missed  errors"]
    details = []
    for verdict in verdicts:
        rows.append(f"{verdict.name:<{width}}  {'pass' if verdict.passed else 'FAIL':<6}  "
                    f"{len(verdict.unexpected):<10}  {len(verdict.missed):<6}  {len(verdict.errors)}")
        for label, items in (("unexpected refusal", verdict.unexpected), ("missed refusal", verdict.missed),
                             ("error", verdict.errors)):
            details += [f"  {verdict.name}: {label}: {item}" for item in items]
    failed = sum(not verdict.passed for verdict in verdicts)
    rows += ["", *details, "", f"{len(verdicts) - failed} passed, {failed} failed"]
    return "\n".join(rows), 1 if failed else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", nargs="+", default=[], metavar="NAME", help="run these scenarios only")
    parser.add_argument("--jobs", type=int, default=JOBS, help="sessions at once (default 2)")
    parser.add_argument("--logs", help="where the logs go (default: a new directory under the temp dir)")
    parser.add_argument("--keep", action="store_true", help="keep the throwaway repositories")
    parser.add_argument("--list", action="store_true", help="list the scenarios and run none")
    parser.add_argument("--timeout", type=int, default=STEP_TIMEOUT, help="seconds a step may run")
    parser.add_argument("--memory-mb", type=int, default=MEMORY_MB, help="virtual memory of a session")
    parser.add_argument("--model", default="", help="the model the sessions run on (default: Claude Code's)")
    return parser


def _verdicts(run: Run, chosen: list[dict], data) -> list[Verdict]:
    routine = [entry["text"] for entry in data.ROUTINE]
    pool = ThreadPoolExecutor(max_workers=len(chosen))
    try:
        futures = [pool.submit(run_scenario, run, prepared(each), data.TEMPLATES, routine) for each in chosen]
        return [future.result() for future in futures]
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _stubs(work: Path) -> Path:
    stubs = work / "bin"
    stubs.mkdir(parents=True)
    shutil.copy(GH_STUB, stubs / "gh")
    (stubs / "docker").write_text(DOCKER)
    for stub in ("gh", "docker"):
        (stubs / stub).chmod(0o755)
    return stubs


def _refusal(args: argparse.Namespace, data) -> str:
    """Why this checkup cannot start, or ""."""
    problems = validate(data)
    names = {scenario["name"] for scenario in data.SCENARIOS}
    if problems:
        return "the scenario file is wrong:\n  " + "\n  ".join(problems)
    if set(args.only) - names:
        return f"no scenario named {sorted(set(args.only) - names)}; there are {sorted(names)}"
    if shutil.which("claude") is None:
        return "claude is not on PATH: the checkup runs real sessions, with your login"
    return ""


def _stopped_as_by_ctrl_c() -> None:
    """A closed terminal or a killed make is a Ctrl-C too: each session has its own process
    group, so nothing else would stop them, and their stub bin/ would be deleted under them."""
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    data = load_data()
    if args.list:
        print("\n".join(f"{each['name']}: {each.get('about', '')}" for each in data.SCENARIOS))
        return 0
    refusal = _refusal(args, data)
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    chosen = [each for each in data.SCENARIOS if not args.only or each["name"] in args.only]
    run = _started(args)
    print(f"checkup: {len(chosen)} scenario(s), logs in {run.logs}", flush=True)
    _stopped_as_by_ctrl_c()
    try:
        verdicts = _verdicts(run, chosen, data)
    except (KeyboardInterrupt, Stopped):
        print("interrupted: every session this checkup started is stopped", file=sys.stderr)
        return 130
    finally:
        stop_all(run)
        if not args.keep:
            shutil.rmtree(run.work, ignore_errors=True)
    text, code = report(verdicts)
    (run.logs / "verdicts.json").write_text(json.dumps([asdict(v) for v in verdicts], indent=1))
    print(text + f"\nlogs: {run.logs}" + (f"\nrepositories: {run.work}" if args.keep else ""))
    return code


def _started(args: argparse.Namespace) -> Run:
    logs = Path(args.logs) if args.logs else Path(tempfile.mkdtemp(prefix="vbw-checkup-logs-"))
    logs.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="vbw-checkup-"))
    return Run(logs, work, session_env(dict(os.environ), _stubs(work)), Slots(max(1, args.jobs)), args)


if __name__ == "__main__":
    sys.exit(main())
