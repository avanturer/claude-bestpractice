"""What a subagent is, read off its definition, and how each spawn of a chat stands.

Which model a spawn runs on and how many a turn starts are Claude Code's to decide: the call's
`model`, the agent's definition, `CLAUDE_CODE_SUBAGENT_MODEL` and the founder's global
defaults (decision 0117), in that order. No generic fan-out limit (decision 0145). The plugin reads
what an agent is (a fork, a searcher, one that reads no tree) for the brief it is given, and
what each spawn came back with for the Stop gate and the merge.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import NamedTuple

from . import founder, hostos, redact, search, store
from .gitctx import GitContext

# Both spellings the harness has used for the spawn. The tool is `Agent` in current
# Claude Code tool events; `Task` is what it was called, and a matcher that lost the old
# name on an older install would be a gate that silently stops running.
SPAWN_TOOLS = ("Agent", "Task")

# The spawn that copies this session instead of starting an agent. Claude Code runs it on the
# parent's model and ignores `model` on the call, because the fork reads the parent's prompt
# cache and another model would throw that cache away. So nobody defaulted into anything, and
# the tier refusal asked a fork for a field the harness discards: one more round trip on every
# fork, which 2.1.302 turned on by default in VS Code, the desktop app and `claude -p`.
FORK = "fork"


def is_a_fork(subagent_type: str) -> bool:
    """Is this spawn a fork of the session, which runs on its model whatever the call names?"""
    return (subagent_type or "").strip().lower() == FORK


# The built-in agents that cannot write a file, by what each is sent for. Every other built-in has
# every tool. A searcher is sent to find something, not to make or judge the change, so it is not
# told the founder's words (`subagent-brief`); the planner judges, and is.
SEARCHES, PLANS = "searches", "plans"
READ_ONLY_BUILTINS = {"explore": SEARCHES, "claude-code-guide": SEARCHES, "plan": PLANS}


def _builtin(subagent_type: str) -> str:
    """The built-in agent `subagent_type` may name, lowered, or "": a built-in has no plugin, so
    `someplugin:explore` is that plugin's agent and no built-in at all."""
    kind = (subagent_type or "").strip().lower()
    return "" if ":" in kind else kind


def searches(subagent_type: str) -> bool:
    """Is this a built-in agent sent only to find something?"""
    return READ_ONLY_BUILTINS.get(_builtin(subagent_type)) == SEARCHES


def plans(subagent_type: str) -> bool:
    """Is this the built-in Plan agent?"""
    return READ_ONLY_BUILTINS.get(_builtin(subagent_type)) == PLANS


def _definitions(ctx: GitContext, subagent_type: str, home: Path | None = None) -> list[str]:
    """The text of each file that can define `subagent_type`, nearest first."""
    plugin, _, name = (subagent_type or "").strip().rpartition(":")
    if not name or "/" in name or "\\" in name or name.startswith("."):
        return []
    found = []
    for directory in _agent_dirs(ctx, plugin, home):
        try:
            found.append((directory / f"{name}.md").read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    return found


def _frontmatter(text: str) -> str:
    return text.split("---", 2)[1] if text.startswith("---") and text.count("---") >= 2 else text


# The tools an agent reads the world with and not this tree: the harness's web search and page
# fetch, and the search servers' tools `search.judged` names (Parallel's, Exa's, a connector's).
WEB_ONLY = frozenset({"WebSearch", "WebFetch"})
_TOOLS_LINE = re.compile(r"^tools\s*:(?P<inline>[^\n]*)\n?(?P<listed>(?:[ \t]+-[^\n]*\n?)*)", re.M)


def tools_of(ctx: GitContext, subagent_type: str, home: Path | None = None) -> list[str] | None:
    """The tools the nearest definition of `subagent_type` gives it, or None where none says:
    a built-in agent, or a definition with no `tools:`, which Claude Code reads as every tool."""
    for text in _definitions(ctx, subagent_type, home)[:1]:
        match = _TOOLS_LINE.search(_frontmatter(text))
        if not match:
            return None
        raw = match["inline"].strip().strip("[]") + "," + ",".join(
            line.strip().lstrip("-") for line in match["listed"].splitlines())
        return [name.strip().strip("\"'") for name in raw.split(",") if name.strip().strip("\"'")]
    return None


def reads_no_tree(ctx: GitContext, subagent_type: str, home: Path | None = None) -> bool:
    """Whether an agent of `subagent_type` can read nothing of the repository: its definition
    names its tools, and each is a web search or page fetch. Such an agent pays for no context
    of the tree and cannot bring back a copy of another's answer about it (#378)."""
    tools = tools_of(ctx, subagent_type, home)
    return bool(tools) and all(tool in WEB_ONLY or search.judged(tool) for tool in tools)


def _agent_dirs(ctx: GitContext, plugin: str, home: Path | None = None) -> list[Path]:
    """Where an agent definition can live, nearest first: this repository's and the founder's own
    for a bare name; for `plugin:agent`, that plugin's `agents/` and the ones its manifest names.

    The plugin is found where Claude Code keeps it: the one these hooks run from by its own
    manifest's name, any other through `installed_plugins.json`. Read by its last segment in
    the project's own agents, `someplugin:reviewer` was the project's `reviewer`, whose model and
    tools were then held against a call to somebody else's agent.
    """
    if not plugin:
        return [ctx.worktree_root / ".claude" / "agents", (home or Path.home()) / ".claude" / "agents"]
    running = os.environ.get("CLAUDE_PLUGIN_ROOT")
    roots = [Path(running)] if running and _manifest(Path(running)).get("name") == plugin else []
    roots += _installed(ctx, plugin, home)
    return [directory for root in roots for directory in _agents_of(root)]


_SCOPES = ("local", "project", "user")


def _installed(ctx: GitContext, plugin: str, home: Path | None) -> list[Path]:
    """Where `plugin` is installed for this repository, the nearest scope first: one installed for
    a project counts only in that project."""
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or (home or Path.home()) / ".claude")
    listing = store.read_json(config / "plugins" / "installed_plugins.json", default={})
    plugins = listing.get("plugins") if isinstance(listing, dict) else None
    entries = [entry for key, found in (plugins.items() if isinstance(plugins, dict) else ())
               if key.split("@")[0] == plugin and isinstance(found, list) for entry in found]
    here = {str(ctx.worktree_root), str(hostos.resolve(ctx.worktree_root))}
    return [Path(str(entry["installPath"]))
            for entry in sorted((entry for entry in entries if _installed_here(entry, here)),
                                key=_nearest_scope_first)]


def _installed_here(entry, here: set[str]) -> bool:
    return isinstance(entry, dict) and bool(entry.get("installPath")) and (
        entry.get("scope") == "user" or entry.get("projectPath") in here)


def _nearest_scope_first(entry: dict) -> int:
    scope = entry.get("scope")
    return _SCOPES.index(scope) if scope in _SCOPES else len(_SCOPES)


def _manifest(root: Path) -> dict:
    found = store.read_json(root / ".claude-plugin" / "plugin.json", default={})
    return found if isinstance(found, dict) else {}


def _agents_of(root: Path) -> list[Path]:
    """A plugin's `agents/`, then each directory its manifest's `agents` names, which add to it."""
    named = _manifest(root).get("agents")
    paths = [named] if isinstance(named, str) else named if isinstance(named, list) else []
    extra = [(root / path).parent if path.endswith(".md") else root / path
             for path in paths if isinstance(path, str)]
    return list(dict.fromkeys([root / "agents", *extra]))


# ---------------------------------------------------------------------------------------------
# Codex's roles. Codex names an agent by its role alone (`implementer`), defined by the
# TOMLs `tools/codex_agents.py` writes off this plugin's own definitions, plus the built-in explorer
# it overrides read-only. Codex holds no agent to a TOML's `sandbox_mode` (measured, 0.177.4), so
# `pre-tool` holds these roles to what their definitions say, read here.

PLUGIN_AGENTS = Path(__file__).resolve().parents[2] / "agents"
# The built-ins `tools/codex_agents.py` overrides with a read-only role of the plugin's.
CODEX_READ_ONLY_BUILTINS = frozenset({"explorer"})
# What `tools/codex_agents.py` reads a role that writes files by, as it does.
FILE_WRITING_TOOLS = frozenset({"Write", "Edit", "NotebookEdit"})
_ISOLATED = re.compile(r"^isolation\s*:\s*[\"']?worktree[\"']?\s*$", re.M)


def _plugins_role(kind: str) -> str:
    """The frontmatter of the plugin's own definition of the Codex role `kind`, or "" for none."""
    name = (kind or "").strip().rsplit(":", 1)[-1]
    if not name or "/" in name or "\\" in name or name.startswith("."):
        return ""
    try:
        return _frontmatter((PLUGIN_AGENTS / f"{name}.md").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""


def a_plugin_role(kind: str) -> bool:
    """Whether the Codex role `kind` is one of the plugin's: a definition of its own, or the
    explorer it overrides."""
    return (kind or "").strip().rsplit(":", 1)[-1] in CODEX_READ_ONLY_BUILTINS or bool(_plugins_role(kind))


def works_in_a_tree(kind: str) -> bool:
    """Whether the plugin's role `kind` works in a tree of its own: its definition says
    `isolation: worktree`, which Claude Code acts on and Codex cannot."""
    return bool(_ISOLATED.search(_plugins_role(kind)))


def writes_nothing(kind: str) -> bool:
    """Whether the Codex role `kind` is one of the plugin's read-only roles: the explorer it
    overrides, or a definition naming its tools and none that writes a file."""
    if (kind or "").strip().rsplit(":", 1)[-1] in CODEX_READ_ONLY_BUILTINS:
        return True
    match = _TOOLS_LINE.search(_plugins_role(kind))
    if not match:
        return False
    named = {name.strip().strip("\"'[]-") for name in
             (match["inline"] + "," + ",".join(match["listed"].splitlines())).split(",")}
    return not named & FILE_WRITING_TOOLS


# ---------------------------------------------------------------------------------------------
# How each spawn stands, read off the chat's transcript.

# Measured on Claude Code 2.1.322. A spawn is an assistant `tool_use` of `Agent`; its result is
# a `tool_result` under the call's id, written as the call returns. A spawn of an agent type
# nobody defined passed PreToolUse, failed inside the tool (PostToolUseFailure fired) and came
# back `is_error`: no agent ran. One sent to the background came back at once, its
# `toolUseResult` saying `async_launched` with the agent's id, and the agent reports back as a
# `queue-operation` `enqueue` of a `<task-notification>` naming the call's `<tool-use-id>`, the
# moment it ends, whether the turn is running or not.
#
# Not every notification is that end. Measured on a 97 MB transcript (December 2026): an agent that
# stops while background work of its own still runs is notified `completed` too, with a `<note>`
# that it "stopped with background work of its own still running" and that "the result below may
# be interim"; 13 of 40 agents got one, and each was counted back while it still ran, which let a
# merge settle a card under it (the failure of #318). So only a final `<status>` the harness wrote
# outside the agent's own `<result>`, with no word of an interim result beside it, ends an agent;
# a status that cannot be read leaves it at work.
AT_WORK = "at work"
NEVER_STARTED = "never started"
BACK = "back"

_A_SPAWN = re.compile(rb'"name":"(?:Agent|Task)"')
_REPORTED = re.compile(rf"<{founder.TOOL_USE_ID}>([^<\s]+)</{founder.TOOL_USE_ID}>")
_NOTIFICATION = f"<{founder.TASK_NOTIFICATION}>"
_A_REPORT = f"<{founder.TOOL_USE_ID}>".encode()
_FINAL = frozenset({"completed", "failed", "killed", "stopped"})
_STATUS = re.compile(r"<status>\s*([^<\s]*)\s*</status>")
# The agent's own words, which may say anything; the harness's elements are the rest.
_ITS_RESULT = re.compile(r"<result>.*</result>", re.S)
_INTERIM = ("may be interim", "has not reported yet", "waiting on its own background work")


def _final(notification: str) -> bool:
    """Does this `<task-notification>` say its agent has ended, and not only paused for work of
    its own? Read off the harness's elements alone, never the agent's `<result>`."""
    harness = _ITS_RESULT.sub("", notification)
    status = _STATUS.search(harness)
    if status is None or status.group(1).strip().lower() not in _FINAL:
        return False
    lowered = harness.lower()
    return not any(marker in lowered for marker in _INTERIM)


class Stop(NamedTuple):
    """What a Stop's `background_tasks` said still ran for the chat, and when: the ids of the
    work under way and what each was sent to do (`note_the_stop`)."""
    at: float
    running: frozenset[str]
    said: frozenset[str]


def standing(transcript_path: str, since: float = 0.0,
             stop: Stop | None = None, *, scopes: dict | None = None, reserved: dict | None = None,
             common: Path | None = None) -> dict[str, tuple[str, str, str]]:
    """Each spawn the chat's transcript holds from `since` on, by its call's id: how it stands
    (`AT_WORK`, `NEVER_STARTED`, `BACK`), what it was sent to do, and the agent's id once it went
    to the background. Empty where the transcript cannot be read: its format is Claude Code's to
    change, and a spawn nothing here can read stands as it did before this was asked.

    `stop` is the chat's last Stop (`last_stop`): an agent sent off before it that it did not
    list as running had ended, whether or not its notification ever reached the transcript.

    Only the last 64 MiB of the transcript are read (`founder.lines`): a spawn further back is
    not seen at all, neither at work nor back, and a notification there ends nothing. In a chat
    that long, an agent sent off before that stretch and still running is not counted; a Stop
    since then that listed nothing running has settled it anyway (`since`)."""
    calls: dict[str, dict] = {key: dict(row) for key, row in (reserved or {}).items()}
    # Whether each call's latest notification was final: an interim one after a final one is an
    # agent at work again, and one whose latest is interim no Stop's list releases.
    latest: dict[str, bool] = {}
    for raw in founder.lines(transcript_path):
        _read_activity(raw, calls, latest, scopes, common)
    return {call: (BACK if _released(row, stop, latest.get(call)) else
                   _how(row, latest.get(call) is True), row["said"], row["agent"])
            for call, row in calls.items() if row["at"] >= since}


def _read_activity(raw: bytes, calls: dict, latest: dict,
                   scopes: dict | None, common: Path | None) -> None:
    if b'"tool_use"' in raw and (scopes is None or b"Own:" in raw) and _A_SPAWN.search(raw):
        _note_spawns(_decoded(raw), calls, scopes, common)
    elif calls and b'"tool_result"' in raw:
        entry = _decoded(raw)
        _note_results(entry, calls)
        _resume(entry, calls, latest)
    elif b'"queue-operation"' in raw and _A_REPORT in raw:
        latest.update(_notifications(_decoded(raw), calls))


def _released(row: dict, stop: Stop | None, final: bool | None = None) -> bool:
    """Has the chat's last Stop said this spawn's agent no longer runs? Only of one sent before
    it, and known there by its id; one it cannot be told apart from runs on while anything does.
    Never of one whose latest notification was interim: its own task may be listed as ended while
    work it started runs on, and only a final notification after it ends it."""
    if stop is None or final is False or row["result"] == NEVER_STARTED or row["at"] > stop.at:
        return False
    if row["agent"]:
        return row["agent"] not in stop.running and row["said"] not in stop.said
    return not stop.running


def _decoded(raw: bytes) -> dict:
    try:
        entry = json.loads(raw)
    except ValueError:
        return {}
    return entry if isinstance(entry, dict) else {}


def _blocks(entry: dict) -> list[dict]:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def _one_line(text: str) -> str:
    """What an agent was sent to do, as it is named and compared: one line, scrubbed, bounded."""
    return redact.scrub(" ".join(redact.strip_control(text).split()))[:DESCRIPTION_CHARS]


def _note_spawns(entry: dict, calls: dict[str, dict],
                 scopes: dict | None = None, common: Path | None = None) -> None:
    other = bool(common and _another_clone(entry, common))
    at = founder.moment(entry.get("timestamp"))
    if entry.get("type") != "assistant":
        return
    for block in _blocks(entry):
        if block.get("type") == "tool_use" and block.get("name") in SPAWN_TOOLS and block.get("id"):
            sent = block.get("input") if isinstance(block.get("input"), dict) else {}
            _add_spawn(str(block["id"]), sent, at, calls, scopes, other)


def _another_clone(entry: dict, common: Path) -> bool:
    from . import hookio

    cwd = entry.get("cwd")
    return bool(cwd and hookio.common_dir_of(str(cwd)) not in (None, common))


def _add_spawn(key: str, sent: dict, at: float, calls: dict, scopes: dict | None, other: bool) -> None:
    if scopes is not None:
        if sent.get("subagent_type") != IMPLEMENTER:
            return
        scopes.setdefault(key, _visible_scope(assignment(sent), other))
    said = _one_line(str(sent.get("description") or sent.get("subagent_type") or "an agent"))
    calls.setdefault(key, {"said": said, "result": "", "agent": "", "at": at})


IMPLEMENTER = "vibecode-bestway:implementer"


def _scope_key(name: str) -> str:
    name = name.strip().replace("\\", "/")
    if not name or not name.isprintable() or re.search(r"^/|[:*?]|\.\.(?:/|$)", name):
        return ""
    return os.path.normcase(Path(name).as_posix()).replace("\\", "/")


def assignment(sent: dict) -> set[str]:
    """Only an explicit list in a Bestway brief declares paths or exclusive @resources."""
    lines = re.findall(r"^Own:[ \t]*(.*)$", str(sent.get("prompt") or ""), re.M)
    if len(lines) != 1:
        return set()
    try:
        names = json.loads(lines[0])
    except ValueError:
        return set()
    if not isinstance(names, list) or not all(isinstance(s, str) for s in names):
        return set()
    keys = {_scope_key(s) for s in names}
    return set() if "" in keys else keys


def _overlap(a: str, b: str) -> bool:
    if a.startswith("@") or b.startswith("@"):
        return a == b
    return a == "." or b == "." or a == b or a.startswith(b + "/") or b.startswith(a + "/")


def _visible_scope(paths: set[str], other: bool) -> set[str]:
    return {p for p in paths if p.startswith("@")} if other else paths


def _owners_dir() -> Path:
    from . import selfupdate

    return selfupdate.data_dir() / "assignments"


def _registry(chat: str, transcript_path: str) -> Path:
    from . import quick

    return Path(quick.assignment_file(chat, transcript_path))


def _share_stop(ctx: GitContext, session_id: str, transcript_path: str, **update) -> None:
    """Share only task IDs and timestamps for chats with reservations. Keep text in its clone."""
    chat = founder.chat_of(ctx, session_id)
    file = _registry(chat, transcript_path)
    if hostos.is_file(file):
        _update_stop(file.with_suffix(".stop.json"), **update)


def _update_stop(file: Path, **update) -> None:
    """Merge each snapshot and settlement in observation order, even when gates finish out of order."""
    key = "settled" if "settled" in update else "at"
    with store.guarded_json(file, default={}) as box:
        kept = box[0] if isinstance(box[0], dict) else {}
        prior = kept.get(key)
        if not isinstance(prior, (int, float)) or update[key] >= prior:
            box[0] = {**kept, **update}


def _owner_activity(ctx: GitContext, event, file: Path) -> tuple[float, Stop | None]:
    since = settled_at(ctx, event.session_id, event.transcript_path)
    stop = last_stop(ctx, event.session_id, event.transcript_path)
    shared = store.read_json(file.with_suffix(".stop.json"), default={})
    if shared.get("at", 0) > (stop.at if stop else 0):
        stop = Stop(shared["at"], _strings(shared.get("running")), frozenset())
    # The asynchronous gate can finish after the next turn has launched an owner.
    # A running-tasks snapshot speaks only for the instant it was taken.
    if stop is not None and stop.at >= shared.get("settled", 0):
        return 0.0, stop
    return shared.get("settled", since), None


def _reserved(rows: dict) -> dict:
    # A worker may be revived after a settled turn. Apply the cutoff to its latest activity.
    cutoff = time.time() - KEPT_DAYS * 86_400
    return {key: row for key, row in rows.items()
            if isinstance(row, dict) and row.get("at", 0) >= cutoff and row.get("paths")}


def _overlaps(calls: dict, scopes: dict, event, requested: set[str], launching: bool) -> bool:
    for call, (state, _, agent) in calls.items():
        if launching and call == event.raw.get("tool_use_id"):
            break
        # A foreground worker can write before its launch has a result naming it.
        if state != AT_WORK or (event.agent_id and agent in ("", event.agent_id)):
            continue
        if any(_overlap(a, b) for a in requested for b in scopes[call]):
            return True
    return False


def assigned_elsewhere(ctx: GitContext, event, requested: set[str], launching: bool) -> bool:
    """Reserve before launch under one lock, even when Code Mode omits the Agent call."""
    file = _registry(event.harness_id, event.transcript_path)
    clone = transcript_tag(os.path.normcase(str(ctx.common_dir)))
    key = str(event.raw.get("tool_use_id") or "")
    since, stop = _owner_activity(ctx, event, file)
    lock = store.file_lock(file.with_suffix(".lock")) if launching else contextlib.nullcontext()
    with lock:
        held = _reserved(store.read_json(file, default={}))
        scopes = {k: _visible_scope(set(row["paths"]), row.get("clone") != clone) for k, row in held.items()}
        calls = standing(event.transcript_path, since, stop, scopes=scopes, reserved=held, common=ctx.common_dir)
        if _overlaps(calls, scopes, event, requested, launching):
            return True
        if launching and key:
            held[key] = {"at": time.time(), "result": "", "said": "", "agent": "",
                         "clone": clone, "paths": sorted(requested)}
            store.write_json(file, held)
    return False


def contacted(event) -> None:
    """A message can revive a finished worker. Check the next Stop even if no new Agent ran."""
    file = _registry(event.harness_id, event.transcript_path)
    if not hostos.is_file(file):
        return
    with store.file_lock(file.with_suffix(".lock")):
        held = store.read_json(file, default={})
        for row in held.values():
            if row.get("agent") and row["agent"] == event.tool_input.get("to"):
                row["contact"] = time.time()
                store.write_json(file, held)
                break


def launch_result(event) -> None:
    """Link a reservation to its async writer. Errors and inline replies end the reservation."""
    file = _registry(event.harness_id, event.transcript_path)
    key = str(event.raw.get("tool_use_id") or "")
    reply = event.raw.get("tool_response")
    if not key or not hostos.is_file(file):
        return
    with store.file_lock(file.with_suffix(".lock")):
        held = store.read_json(file, default={})
        if key not in held:
            return
        if isinstance(reply, dict) and reply.get("status") == "async_launched":
            held[key].update(result=AT_WORK, agent=str(reply.get("agentId") or ""))
        else:
            del held[key]
        store.write_json(file, held)


def _resume(entry: dict, calls: dict, latest: dict) -> None:
    result = entry.get("toolUseResult")
    if not isinstance(result, dict):
        return
    agent = result.get("resumedAgentId") or result.get("revivedAgentId")
    if not agent:
        return
    for key, row in calls.items():
        if row["agent"] == agent:
            row.update(result=AT_WORK, at=founder.moment(entry.get("timestamp")))
            latest.pop(key, None)


def _note_results(entry: dict, calls: dict[str, dict]) -> None:
    returned = entry.get("toolUseResult") if isinstance(entry.get("toolUseResult"), dict) else {}
    for block in _blocks(entry):
        row = calls.get(str(block.get("tool_use_id") or ""))
        if row is None or block.get("type") != "tool_result":
            continue
        if block.get("is_error") is True:
            row["result"] = NEVER_STARTED
        elif returned.get("status") == "async_launched":
            row["result"], row["agent"] = AT_WORK, str(returned.get("agentId") or "")
        else:
            row["result"] = BACK


def _final_notification(entry: dict) -> str:
    """The `<task-notification>` this queue entry files, if it is one that ends its agent
    (`_final`), or "": never one whose result may be interim, nor the queue taking one off."""
    said = str(entry.get("content") or "")
    if entry.get("operation") != "enqueue" or not said.lstrip().startswith(_NOTIFICATION):
        return ""
    return said if _final(said) else ""


def _notifications(entry: dict, calls: dict) -> dict[str, bool]:
    """The calls a queued task notification names, each with whether it says its agent ended
    (`_final`) or only paused, interim or with a status that cannot be read."""
    said = str(entry.get("content") or "")
    if entry.get("operation") != "enqueue" or not said.lstrip().startswith(_NOTIFICATION):
        return {}
    final = _final(said)
    harness = _ITS_RESULT.sub("", said)
    named = set(_REPORTED.findall(harness))
    # SendMessage's own call id replaces the launch id, while the task stays the same.
    agent = _NOTIFIED_AGENT.search(harness)
    if agent:
        named.update(key for key, row in calls.items() if row["agent"] == agent.group(1))
    return dict.fromkeys(named, final)


def _how(row: dict, reported: bool) -> str:
    """No result yet is an agent still running beside the turn; launched, it is at work until it
    reports. A notification can be filed before the result that launched it."""
    if row["result"] == NEVER_STARTED:
        return NEVER_STARTED
    return BACK if reported or row["result"] == BACK else AT_WORK


def at_work(transcript_path: str, since: float = 0.0, but: str = "",
            stop: Stop | None = None) -> list[str]:
    """What each agent the chat sent off from `since` on and that has not reported back was sent
    to do: the question the Stop gate asks of `background_tasks`, asked where no event carries
    them (#318). `but` is the agent asking, which is not waiting on itself; `stop` the chat's
    last Stop, whose list of what still runs releases what it leaves out (`standing`)."""
    return [said for how, said, agent in standing(transcript_path, since, stop).values()
            if how == AT_WORK and not (but and agent == but)]


def chat_at_work(ctx: GitContext, session_id: str, transcript_path: str, but: str = "") -> list[str]:
    """`at_work` for this chat: from the last turn that ended with none at work, and with what
    its last Stop said still ran."""
    from . import sessions

    return at_work(transcript_path, settled_at(ctx, session_id, transcript_path), but,
                   last_stop(ctx, session_id, transcript_path))


def chat_agents(ctx: GitContext, session_id: str,
                transcript_path: str) -> tuple[list[str], list[str]] | None:
    """What this chat's agents still at work and those that ended since the last turn that ended
    with none at work were sent to do, or None where the transcript cannot be read: a compaction
    then asks the summary to keep them instead (`checkpoint`)."""
    from . import sessions

    if not transcript_path or not hostos.is_file(transcript_path):
        return None
    found = standing(transcript_path, settled_at(ctx, session_id, transcript_path),
                     last_stop(ctx, session_id, transcript_path))
    return ([said for how, said, _ in found.values() if how == AT_WORK],
            [said for how, said, _ in found.values() if how == BACK])


# ---------------------------------------------------------------------------------------------
# What each Stop said still ran: Claude Code's own list, kept for the readers no Stop reaches.

STOPS_DIR = "agents-at-stop"
# How long a chat's kept Stop and its roster of stopped agents outlive their last write, as the
# founder's words do (`verbatim.KEPT_DAYS`): one file per chat, and chats never end otherwise.
KEPT_DAYS = 14


def _stop_file(ctx: GitContext, session_id: str, transcript_path: str) -> Path:
    """One file per (session id, transcript): a `claude -p` child inherits the chat's session id
    and keeps its own transcript, and its Stop lists none of the chat's agents."""
    return _tagged_file(ctx, session_id, transcript_tag(transcript_path))


def _tagged_file(ctx: GitContext, session_id: str, tag: str) -> Path:
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", session_id)[:120]
    return store.tier_b(ctx, STOPS_DIR, f"{name}-{tag}.json")


def transcript_tag(transcript: str) -> str:
    """What a transcript's kept Stop is filed under: a digest of its path, never a path to read
    (`sessions.TRANSCRIPT` keeps it on a record). "" for no transcript."""
    return hashlib.sha256(transcript.encode("utf-8", "replace")).hexdigest()[:12] if transcript else ""


def note_the_stop(ctx: GitContext, session_id: str, tasks: object, at: float | None = None,
                  transcript_path: str = "") -> None:
    """Keep what a Stop's `background_tasks` lists as under way for this chat, and when. Nothing
    where the Stop carries no list or no transcript: an older Claude Code's says nothing either
    way, and a Stop is read only by the transcript it was written for. Tier B, so it holds under
    lite, which writes no session record at a Stop (card 0222)."""
    moment = time.time() if at is None else at
    _forget_over(ctx, moment)
    if not session_id or not transcript_path or not isinstance(tasks, list):
        return
    under_way = [task for task in tasks if _is_under_way(task)]
    running = _named_by(under_way, lambda task: str(task.get("id") or "").strip())
    said = _named_by(under_way, lambda task: _one_line(str(task.get("description") or "")))
    _update_stop(_stop_file(ctx, session_id, transcript_path), at=moment, transcript=transcript_path,
                 running=running, said=said)
    _share_stop(ctx, session_id, transcript_path, at=moment, running=running)


def _forget_over(ctx: GitContext, now: float) -> None:
    """Drop the kept Stops and rosters nothing wrote for `KEPT_DAYS`."""
    for directory in (store.tier_b(ctx, STOPS_DIR), store.tier_b(ctx, ROSTER_DIR), _owners_dir()):
        for path in directory.glob("*.json"):
            with contextlib.suppress(OSError):
                if now - path.stat().st_mtime > KEPT_DAYS * 86_400:
                    path.unlink()


def _is_under_way(task: object) -> bool:
    return isinstance(task, dict) and str(task.get("status") or "").strip().lower() in UNDER_WAY


def _named_by(tasks: list[dict], name) -> list[str]:
    return sorted({name(task) for task in tasks} - {""})


def last_stop(ctx: GitContext, session_id: str, transcript_path: str) -> Stop | None:
    """The latest Stop this chat noted for this transcript under any id it has had, or None."""
    from . import sessions

    noted = [stop for stop in (_read_stop(ctx, identity, transcript_path) for identity in
                                sessions.identities(ctx, session_id) | {session_id}) if stop]
    return max(noted, key=lambda stop: stop.at) if noted else None


def note_settled(ctx: GitContext, session_id: str, transcript_path: str, at: float, *,
                 observed_at: float | None = None) -> None:
    """Keep, beside this transcript's Stop, that the Stop gate let its turn end with none of its
    agents at work (`sessions.SETTLED_AT`): a `claude -p` child inherits the chat's session id,
    and its settle on the session record made a merge take the chat's agents for back (#318)."""
    if session_id and transcript_path:
        cutoff = observed_at if observed_at is not None else _kept(ctx, session_id, transcript_path).get("at", at)
        _update_stop(_stop_file(ctx, session_id, transcript_path), transcript=transcript_path, settled=cutoff)
        _share_stop(ctx, session_id, transcript_path, settled=cutoff)


def settled_at(ctx: GitContext, session_id: str, transcript_path: str) -> float:
    """When a turn of this transcript last settled (`note_settled`), under any id the chat has
    had; 0.0 where none has."""
    return settled_under(ctx, session_id, transcript_tag(transcript_path))


def settled_under(ctx: GitContext, session_id: str, tag: str) -> float:
    """`settled_at` for the transcript whose `transcript_tag` is `tag`; 0.0 for no tag."""
    from . import sessions

    found = [store.read_json(_tagged_file(ctx, identity, tag), default={}) if tag else {}
             for identity in sessions.identities(ctx, session_id) | {session_id}]
    kept = [body.get("settled") for body in found if isinstance(body, dict)
            and transcript_tag(str(body.get("transcript") or "")) == tag]
    return max([float(at) for at in kept if isinstance(at, (int, float))], default=0.0)


def _kept(ctx: GitContext, session_id: str, transcript_path: str) -> dict:
    """What is kept for this (session id, transcript), {} where nothing is."""
    found = (store.read_json(_stop_file(ctx, session_id, transcript_path), default={})
             if session_id and transcript_path else {})
    return found if isinstance(found, dict) and found.get("transcript") == transcript_path else {}


def _read_stop(ctx: GitContext, session_id: str, transcript_path: str) -> Stop | None:
    found = _kept(ctx, session_id, transcript_path)
    if not isinstance(found.get("at"), (int, float)):
        return None
    return Stop(float(found["at"]), _strings(found.get("running")), _strings(found.get("said")))


def _strings(listed: object) -> frozenset[str]:
    return frozenset(str(item) for item in listed if item) if isinstance(listed, list) else frozenset()


# ---------------------------------------------------------------------------------------------
# What a spawn said when it came back.

_NOTIFIED_AGENT = re.compile(rf"<{founder.TASK_ID}>([^<\s]+)</{founder.TASK_ID}>")
_NOTIFIED_RESULT = re.compile(r"<result>(.*)</result>", re.S)


def said(response: object) -> str:
    """What an agent's reply said, off the result of its `Agent` call: the text blocks of its
    `content` (Claude Code 2.1.331), the text itself where a result is one. "" for a spawn sent
    to the background, whose result carries the prompt it was sent and no reply."""
    if isinstance(response, str):
        return response
    content = response.get("content") if isinstance(response, dict) else response
    if isinstance(content, str):
        return content
    blocks = content if isinstance(content, list) else []
    return "\n".join(str(block.get("text") or "") for block in blocks
                     if isinstance(block, dict) and block.get("type") == "text")


def came_back(transcript_path: str, kind: str,
              agents: frozenset[str] = frozenset()) -> list[tuple[str, str, float]]:
    """Each reply a spawn of agent type `kind` (`vibecode-bestway:` or not) came back with in the
    chat's transcript, oldest first: the agent's id (its call's where none is given), what it
    said, and when. A foreground spawn replies in its call's `tool_result`. A background one
    replies in a queued `<task-notification>` or hands back its report separately.

    A notification counts by its call's id or by its `<task-id>`, the agent's. A handback has
    its own tool call id, so only the sender counts. `agents` are ids SubagentStart recorded
    for `kind`, including agents spawned from a script with no `tool_use` here."""
    calls: set[str] = set()
    back: list[tuple[str, str, float]] = []
    for raw in founder.lines(transcript_path):
        if b'"tool_use"' in raw and _A_SPAWN.search(raw):
            calls |= _spawns_of(_decoded(raw), kind)
        elif calls and b'"tool_result"' in raw:
            entry = _decoded(raw)
            back += _replies(entry, calls)
        elif b'"queue-operation"' in raw and _NOTIFICATION.encode() in raw:
            back += _notified(_decoded(raw), calls, agents)
        elif agents and b'"handbackReportText"' in raw:
            back += _handback(_decoded(raw), agents)
    return back


def _handback(entry: dict, agents: frozenset[str]) -> list[tuple[str, str, float]]:
    """Claude Code 2.1.346 puts the report in the peer message's origin. Anyone can quote
    the rendered message. An undated report would count as new each time it was read."""
    match entry:
        case {"type": "user", "isMeta": True, "promptSource": "system", "turnOrigin": "peer",
              "timestamp": stamp, "origin": {"kind": "peer", "handback": True, "from": source,
                                             "senderTaskId": str(sender),
                                             "handbackReportText": str(report)}}:
            at = founder.moment(stamp)
            if sender == source and sender in agents and report and at > 0:
                return [(sender, report, at)]
    return []


def _spawns_of(entry: dict, kind: str) -> set[str]:
    """The ids of this entry's calls that spawn an agent of type `kind`."""
    if entry.get("type") != "assistant":
        return set()
    return {str(block["id"]) for block in _blocks(entry)
            if block.get("type") == "tool_use" and block.get("name") in SPAWN_TOOLS
            and block.get("id") and isinstance(block.get("input"), dict)
            and str(block["input"].get("subagent_type") or "").rsplit(":", 1)[-1] == kind}


def _replies(entry: dict, calls: set[str]) -> list[tuple[str, str, float]]:
    """The replies of `calls` this `tool_result` entry holds; none for a launch or an error."""
    returned = entry.get("toolUseResult") if isinstance(entry.get("toolUseResult"), dict) else {}
    if returned.get("status") == "async_launched":
        return []
    return [(str(returned.get("agentId") or block["tool_use_id"]),
             said(returned) or said(block.get("content")), founder.moment(entry.get("timestamp")))
            for block in _blocks(entry)
            if block.get("type") == "tool_result" and block.get("tool_use_id") in calls
            and block.get("is_error") is not True]


def _notified(entry: dict, calls: set[str],
              agents: set[str] | frozenset[str] = frozenset()) -> list[tuple[str, str, float]]:
    """The reply a background agent of `calls`, or one of `agents` by its id, ended with, as its
    notification carries it."""
    text = _final_notification(entry)
    if not text:
        return []
    called = [call for call in _REPORTED.findall(text) if call in calls]
    agent, reply = _NOTIFIED_AGENT.search(text), _NOTIFIED_RESULT.search(text)
    if not (called or (agent and agent.group(1) in agents)) or reply is None:
        return []
    return [(agent.group(1) if agent else called[0], reply.group(1),
             founder.moment(entry.get("timestamp")))]

# What Stop's `background_tasks` says of work still under way. A missing or unknown status is no
# work at all: a record the harness never ends must not stand for work being done.
UNDER_WAY = frozenset({"running", "pending", "in_progress", "starting", "queued"})


# ---------------------------------------------------------------------------------------------
# The agents a chat stopped, kept for the card it pauses (decision 0082).

# The kinds a SendMessage to the id resumes with its own context: a subagent, as Stop's
# `background_tasks` labels one and as TaskStop's result names it (`local_agent`, measured on
# Claude Code 2.1.319). A workflow has a pause of its own, in `/workflows`, and a teammate is a
# session of its own, whose idle entry the harness keeps `running` (anthropics/claude-code#85955).
RESUMABLE = frozenset({"subagent", "local_agent"})
STOP_TOOL = "TaskStop"
ROSTER_DIR = "stopped-agents"
ROSTER_LIMIT = 40
DESCRIPTION_CHARS = 120


def running(tasks: object) -> list[dict]:
    """The agents a Stop's `background_tasks` lists as still at work, of a kind that resumes."""
    out: list[dict] = []
    for task in tasks if isinstance(tasks, list) else []:
        if not isinstance(task, dict) or not str(task.get("id") or "").strip():
            continue
        kind = str(task.get("type") or "").strip().lower()
        if kind in RESUMABLE and str(task.get("status") or "").strip().lower() in UNDER_WAY:
            out.append(task)
    return out


def _roster(ctx: GitContext, chat: str) -> Path:
    return store.tier_b(ctx, ROSTER_DIR, re.sub(r"[^A-Za-z0-9_.-]", "_", chat)[:120] + ".json")


def _when(row: object) -> float:
    """When a kept agent was stopped, 0.0 where the row cannot say."""
    try:
        return float(row.get("stopped") or 0) if isinstance(row, dict) else 0.0
    except (TypeError, ValueError):
        return 0.0


def stopped(ctx: GitContext, chat: str, response: object) -> str:
    """Keep the agent one of the chat's `TaskStop` calls stopped, by what it was sent to do. The
    id kept, or "" for a stop of anything a message does not resume, a shell or a monitor.

    Read off the call's result, which names the task and its kind, `{"task_id": …, "task_type":
    "local_agent", "command": <its description>}` on Claude Code 2.1.319: the input names an id
    alone, and a shell's id looks like an agent's.
    """
    found = response if isinstance(response, dict) else {}
    ident = str(found.get("task_id") or "").strip()
    if not chat or not ident or str(found.get("task_type") or "").strip().lower() not in RESUMABLE:
        return ""
    said = redact.scrub(" ".join(redact.strip_control(str(found.get("command") or "")).split()))
    with store.guarded_json(_roster(ctx, chat), default={}) as box:
        roster = box[0] if isinstance(box[0], dict) else {}
        roster[ident] = {"description": said[:DESCRIPTION_CHARS], "stopped": time.time()}
        box[0] = dict(sorted(roster.items(), key=lambda item: -_when(item[1]))[:ROSTER_LIMIT])
    return ident


def stopped_since(ctx: GitContext, chat: str, since: float) -> list[tuple[str, str]]:
    """(id, what it was sent to do) of each agent the chat stopped after `since`, in order."""
    roster = store.read_json(_roster(ctx, chat), default={}) if chat else {}
    if not isinstance(roster, dict):
        return []
    rows = sorted(((ident, row) for ident, row in roster.items() if _when(row) > since),
                  key=lambda item: _when(item[1]))
    return [(ident, str(row.get("description") or "")) for ident, row in rows]
