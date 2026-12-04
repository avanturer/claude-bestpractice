"""What a session here starts with, read off its transcript, and what no session here used.

`claude-bp rules` counted the instruction files alone, ~24.8k tokens on the founder's product
repository, while `claude-bp spend` put the median first request there at 85k (#392). The rest sits
in the rows Claude Code writes before a session's first request: each SessionStart hook's
output, the skill listing, every MCP server's instructions, the agent listing, the names of the
deferred tools, the system prompt. Their shape is Claude Code's and undocumented (decision 0113
refused it for a gate for that reason), so this only measures: a part it finds no row for is
said to be unread, never counted as nothing.
"""

from __future__ import annotations

import calendar
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import claude_process, hostos, knowledge, rulescope, spend, store
from .gitctx import GitContext

# The rows before a session's first answer are a few dozen; one further in is not a start.
_HEAD_ROWS = 400
# A start is looked for in this many of the newest transcripts: the newest is usually the
# session asking, which has no answer yet.
_NEWEST = 6
# MCP calls are counted over this window, the one `claude-bp rules` names.
USED_WITHIN_DAYS = 30

_TOOL = re.compile(r"mcp__([A-Za-z0-9_-]+?)__")


@dataclass
class Startup:
    """One session's first request, by part. Sizes are bytes of the text the model was sent."""

    session: str
    at: str
    total_tokens: int
    instructions: list[tuple[str, int]] = field(default_factory=list)
    hooks: list[tuple[str, int]] = field(default_factory=list)
    skills: list[tuple[str, int]] = field(default_factory=list)
    servers: list[tuple[str, int]] = field(default_factory=list)
    agents: tuple[int, int] = (0, 0)
    deferred: tuple[int, int] = (0, 0)
    system_prompt: int = 0
    unread: list[str] = field(default_factory=list)

    def measured_bytes(self) -> int:
        return (sum(size for _n, size in self.instructions) + sum(size for _n, size in self.hooks)
                + sum(size for _n, size in self.skills) + sum(size for _n, size in self.servers)
                + self.agents[1] + self.deferred[1] + self.system_prompt)


def _size(text: object) -> int:
    return len(text.encode("utf-8")) if isinstance(text, str) else 0


def _hook_context(stdout: str) -> str:
    """What a SessionStart hook added to the conversation: its JSON's `additionalContext`, or its
    plain stdout, which Claude Code adds as it is."""
    try:
        decoded = json.loads(stdout)
    except (json.JSONDecodeError, TypeError):
        return stdout
    if not isinstance(decoded, dict):
        return stdout
    said = (decoded.get("hookSpecificOutput") or {}).get("additionalContext")
    return said if isinstance(said, str) else ""


def _listing(content: str, names: list[str]) -> list[tuple[str, int]]:
    """Each listed skill with the bytes of its line in the listing, `- <name>: <description>`, or
    `- <name> (<alias>): …` for one a plugin also answers to by another name.
    The names say where a namespaced one (`growth:aso`) ends; without them, each line's first
    colon does."""
    lines = [line for line in content.splitlines() if line.startswith("- ")]
    if not names:
        return [(line[2:].split(":", 1)[0], _size(line) + 1) for line in lines if ":" in line]
    return [(name, next((_size(line) + 1 for line in lines
                         if line.startswith((f"- {name}:", f"- {name} ("))), 0))
            for name in names]


def read(path: Path) -> Startup | None:
    """The first request of the session in `path`, or None where the file is not a session's
    start as this reads one: no skill listing before its first answer, or no answer yet."""
    rows = _head(path)
    if rows is None:
        return None
    found = Startup(session=path.stem, at="", total_tokens=0)
    listed = False
    for row in rows:
        found.at = found.at or str(row.get("timestamp") or "")
        attachment = row.get("attachment")
        if isinstance(attachment, dict):
            listed = _take(found, attachment) or listed
    found.total_tokens = _request_total(rows[-1])
    if not listed or not found.total_tokens:
        return None
    found.unread = _unread_parts(found)
    return found


def _request_total(answer: dict) -> int:
    """What the request the answer replied to carried: fresh input, cache written, cache read."""
    usage = (answer.get("message") or {}).get("usage") or {}
    return sum(int(usage.get(key) or 0) for key in (
        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))


def _unread_parts(found: Startup) -> list[str]:
    """The parts no row carried: a format moved, or a session that had none."""
    return [part for part, empty in (
        ("SessionStart hooks", not found.hooks), ("MCP instructions", not found.servers),
        ("instruction files", not found.instructions), ("system prompt", not found.system_prompt),
    ) if empty]


def _head(path: Path) -> list[dict] | None:
    """The main conversation's rows up to and including its first answer, or None where the
    file cannot be read or has no answer in its first `_HEAD_ROWS` rows."""
    rows: list[dict] = []
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for count, line in enumerate(handle):
                if count >= _HEAD_ROWS:
                    return None
                row = _decoded(line)
                if row is None or row.get("isSidechain"):
                    continue
                rows.append(row)
                if row.get("type") == "assistant":
                    return rows
    except OSError:
        return None
    return None


def _decoded(line: str) -> dict | None:
    try:
        row = json.loads(line)
    except json.JSONDecodeError:
        return None
    return row if isinstance(row, dict) else None


def _take(found: Startup, attachment: dict) -> bool:
    """Add one attachment to `found`; True for the first skill listing, which marks a start."""
    kind = str(attachment.get("type") or "")
    taker = _TAKERS.get(kind)
    if taker is not None:
        taker(found, attachment)
    return kind == "skill_listing" and bool(attachment.get("isInitial", True))


def _take_hook(found: Startup, attachment: dict) -> None:
    if str(attachment.get("hookEvent") or "").startswith("SessionStart"):
        added = _size(_hook_context(str(attachment.get("stdout") or "")))
        if added:
            found.hooks.append((str(attachment.get("command") or "?"), added))


def _take_skills(found: Startup, attachment: dict) -> None:
    if attachment.get("isInitial", True):
        names = [str(name) for name in attachment.get("names") or []]
        found.skills = _listing(str(attachment.get("content") or ""), names)


def _take_servers(found: Startup, attachment: dict) -> None:
    names = attachment.get("addedNames") or []
    blocks = attachment.get("addedBlocks") or []
    found.servers += [(str(name), _size(block)) for name, block in zip(names, blocks)]


def _take_instructions(found: Startup, attachment: dict) -> None:
    found.instructions += [(str(item.get("path") or "?"), _size(item.get("content")))
                           for item in attachment.get("files") or [] if isinstance(item, dict)]


def _added(was: tuple[int, int], attachment: dict) -> tuple[int, int]:
    lines = attachment.get("addedLines") or []
    return was[0] + len(lines), was[1] + sum(map(_size, lines))


def _take_agents(found: Startup, attachment: dict) -> None:
    found.agents = _added(found.agents, attachment)


def _take_deferred(found: Startup, attachment: dict) -> None:
    found.deferred = _added(found.deferred, attachment)


def _take_prompt(found: Startup, attachment: dict) -> None:
    found.system_prompt = sum(map(_size, attachment.get("systemPrompt") or []))


# Each attachment Claude Code writes before a session's first answer, by its `type`.
_TAKERS = {"hook_success": _take_hook, "skill_listing": _take_skills,
           "mcp_instructions_delta": _take_servers, "instructions": _take_instructions,
           "agent_listing_delta": _take_agents, "deferred_tools_delta": _take_deferred,
           "prompt_snapshot": _take_prompt}


def _sessions(ctx: GitContext, home: Path | None = None) -> list[Path]:
    """This repository's main-conversation transcripts, newest first. A subagent's are filed a
    directory down and are not a session's start."""
    return sorted((path for path in spend.transcripts(ctx, home=home)
                   if "subagents" not in (path.parent.name, path.parent.parent.name)),
                  key=_mtime, reverse=True)


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def latest(ctx: GitContext, home: Path | None = None) -> Startup | None:
    """The newest session start among this repository's transcripts, or None."""
    for path in _sessions(ctx, home)[:_NEWEST]:
        found = read(path)
        if found:
            return found
    return None


def server_key(name: str) -> str:
    """A server's name as its tools carry it: `claude.ai Consensus` is `mcp__claude_ai_Consensus__…`."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def called_servers(ctx: GitContext, days: float = USED_WITHIN_DAYS, home: Path | None = None) -> set[str]:
    """The servers this repository's sessions called a tool of within `days`, as `server_key`s.

    Read off each answer's tool calls: a call by name, and a name inside a call's input, which
    is how a Code Mode script or `ToolSearch` reaches one. The listing of deferred tools names
    every server's tools in every session and is not a call, so rows other than answers are
    passed by.
    """
    paths = spend.transcripts(ctx, days=days, home=home)
    calls = store.tier_b(ctx, CALLS_FILE)
    # Read with the lock free: re-reading every changed transcript took seconds, and a second
    # `claude-bp rules` waiting that long for the lock died on `LockTimeout`. Taken only to
    # merge and write, keeping whichever read of a transcript is the later.
    known = store.read_json(calls, default={})
    before = known if isinstance(known, dict) else {}
    read = {str(path): _calls_of(path, before.get(str(path))) for path in paths}
    with store.guarded_json(calls, default={}) as box:
        now = box[0] if isinstance(box[0], dict) else {}
        after = {key: _later(entry, now.get(key)) for key, entry in read.items()}
        box[0] = after
    return {key for entry in after.values() for key in entry[2]}


def _later(ours: list, theirs: object) -> list:
    """Of two `_calls_of` reads of one transcript, the one taken after it last changed:
    `theirs`, written by a caller running beside this one, when it saw a newer file."""
    if (isinstance(theirs, list) and len(theirs) == 3 and isinstance(theirs[2], list)
            and isinstance(theirs[1], (int, float)) and theirs[1] > ours[1]):
        return theirs
    return ours


# What each transcript's answers called, by path, with the size and time it was read at: a
# transcript is read again only once it has changed, and one past the window drops out. Read
# whole, 5.1 GB of a founder's transcripts took `claude-bp rules` ten seconds (decision 0115).
CALLS_FILE = "mcp-calls.json"


def _calls_of(path: Path, known: object) -> list:
    """`[size, mtime, keys]` for `path`: `known` where the file has not changed since."""
    try:
        stat = path.stat()
    except OSError:
        return [0, 0.0, []]
    if isinstance(known, list) and len(known) == 3 and known[:2] == [stat.st_size, stat.st_mtime]:
        return known
    return [stat.st_size, stat.st_mtime, sorted(_called_in(path))]


def _called_in(path: Path) -> set[str]:
    """The servers one transcript's answers called a tool of, as `server_key`s."""
    called: set[str] = set()
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                row = _decoded(line) if "mcp__" in line and '"tool_use"' in line else None
                content = (row.get("message") or {}).get("content") if row else None
                for block in content if isinstance(content, list) else ():
                    called |= _named_in(block)
    except OSError:
        return called
    return called


def _named_in(block: object) -> set[str]:
    if not isinstance(block, dict) or block.get("type") != "tool_use":
        return set()
    said = f"{block.get('name') or ''} {json.dumps(block.get('input'))}"
    return {key.lower() for key in _TOOL.findall(said)}


def was_called(name: str, called: set[str]) -> bool:
    """Whether a server named as its instructions name it is among `called`. A plugin's server's tools
    carry the plugin's name before the server's, so the end of a key counts too."""
    key = server_key(name)
    return any(found == key or found.endswith(f"_{key}") for found in called)


def tokens(size: int) -> int:
    return rulescope.tokens(size)


def day(stamp: str) -> str:
    """`2026-11-28 21:04` from a transcript's ISO timestamp, in this machine's time."""
    try:
        moment = calendar.timegm(time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return stamp[:16]
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(moment))


# --- what `claude-bp rules` prints --------------------------------------------------------------

def report(ctx: GitContext, home: Path | None = None) -> list[tuple[str, list[str]]]:
    """`claude-bp rules`' sections about a session's start: the first request by part, and the
    MCP servers nobody here called. Counted, never acted on
    (decision 0080): each names the switch that is the founder's."""
    found = latest(ctx, home)
    if found is None:
        return [("A SESSION'S FIRST REQUEST HERE", [
            "no transcript of this repository's sessions holds a start this reads (a skill "
            "listing before the first answer): Claude Code may write one differently now"])]
    out = [(f"A SESSION'S FIRST REQUEST HERE: ~{found.total_tokens:,} tokens "
            f"({found.session[:8]}, {day(found.at)})", _parts(found))]
    out += _uncalled_servers(ctx, found, home)
    return out


def _parts(found: Startup) -> list[str]:
    rows = [
        (sum(size for _name, size in found.instructions),
         f"instruction files, {len(found.instructions)} (LOADED INTO EVERY TURN, below)"),
        (sum(size for _name, size in found.hooks), "SessionStart hook output: " + ", ".join(
            f"{_short(command)} ~{tokens(size):,}" for command, size in
            sorted(found.hooks, key=lambda hook: -hook[1]))),
        (sum(size for _name, size in found.skills), f"skill listing, {len(found.skills)} skills"),
        (sum(size for _name, size in found.servers),
         f"MCP server instructions, {len(found.servers)} servers"),
        (found.agents[1], f"agent listing, {found.agents[0]} agents"),
        (found.deferred[1], f"names of deferred tools, {found.deferred[0]}"),
        (found.system_prompt, "Claude Code's system prompt"),
    ]
    lines = [f"~{tokens(size):>7,}  {label}" for size, label in rows if size]
    rest = found.total_tokens - tokens(found.measured_bytes())
    lines.append(f"~{max(rest, 0):>7,}  the rest: tool definitions and the first message, which "
                 "the transcript does not hold")
    if found.unread:
        lines.append(f"no row for: {', '.join(found.unread)}, so not counted above")
    return lines


def _short(command: str) -> str:
    """A hook as the founder knows it: its script's name, or the label a plugin's hook carries."""
    script = re.search(r"([\w.-]+\.(?:sh|py|js|ts|ps1|cmd))\b", command)
    return script.group(1) if script else command[:48]


def _bytes(named: list[tuple[str, int]]) -> int:
    """The summed size of named parts: hooks, servers."""
    return sum(size for _name, size in named)


def _uncalled_servers(ctx: GitContext, found: Startup, home: Path | None) -> list[tuple[str, list[str]]]:
    if not found.servers or not spend.transcripts(ctx, days=USED_WITHIN_DAYS, home=home):
        return []
    called = called_servers(ctx, home=home)
    idle = [(name, size) for name, size in found.servers if not was_called(name, called)]
    if not idle:
        return []
    lines = [f"~{tokens(size):>6,}  {name}" for name, size in sorted(idle, key=lambda s: -s[1])]
    lines.append('`{"serverName": "<name>"}` in `deniedMcpServers` of ~/.claude/settings.json turns '
                 "one off in every project; Claude Code has no switch for one project alone, so "
                 "a server another project calls stays.")
    return [(f"MCP SERVERS NO SESSION HERE CALLED IN {USED_WITHIN_DAYS} DAYS: {len(idle)}, "
             f"~{tokens(_bytes(idle)):,} tokens of instructions in every request", lines)]


def status_line(ctx: GitContext, home: Path | None = None) -> str:
    """`claude-bp status`' one line about a session's start, or "" where no transcript has one."""
    found = latest(ctx, home)
    if found is None:
        return ""
    hooks = _bytes(found.hooks)
    return (f"a session's first request here: ~{found.total_tokens:,} tokens, ~{tokens(hooks):,} "
            "of them SessionStart hook output; `claude-bp rules` says what each part costs")


# --- what a session here loads ------------------------------------------------------------------

# Claude Code's built-in plugin that loads AGENTS.md, its option, and the option's default: AGENTS.md
# "loaded where the project has no CLAUDE.md". The older `projectInstructions` is honoured while
# `instructionFiles` is at that default (2.1.336's own mapping of its values below).
AGENTS_MD_PLUGIN = "cc-plugin-agents-md@builtin"
AGENTS_MD_FALLBACK = "claude-md-or-agents-md"
_INSTRUCTION_FILES = ("claude-md", AGENTS_MD_FALLBACK, "claude-md-and-agents-md", "managed-only")
_PROJECT_INSTRUCTIONS = {"none": "managed-only", "claude": "claude-md",
                         "agents-fallback": AGENTS_MD_FALLBACK, "both": "claude-md-and-agents-md"}
# The names whose presence makes Claude Code take a project as having a CLAUDE.md.
_CLAUDE_MDS = ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md")


def agents_md_mode(ctx: GitContext) -> str:
    """`instructionFiles` as Claude Code reads it here: the founder's settings, then the project's,
    then the local ones, a later file's option over an earlier one's."""
    chosen: dict = {}
    root = ctx.worktree_root
    for settings in (claude_process.config_dir() / "settings.json", root / ".claude" / "settings.json",
                     root / ".claude" / "settings.local.json"):
        data = store.read_json(settings, default={})
        configs = data.get("pluginConfigs") if isinstance(data, dict) else None
        plugin = configs.get(AGENTS_MD_PLUGIN) if isinstance(configs, dict) else None
        given = plugin.get("options") if isinstance(plugin, dict) else None
        chosen.update(given if isinstance(given, dict) else {})
    mode = next((m for m in _INSTRUCTION_FILES if m == chosen.get("instructionFiles")), AGENTS_MD_FALLBACK)
    older = chosen.get("projectInstructions")
    if mode == AGENTS_MD_FALLBACK and older is not None:
        return _PROJECT_INSTRUCTIONS.get(older, "claude-md") if isinstance(older, str) else "claude-md"
    return mode


def agents_md_line(ctx: GitContext) -> str:
    """One line at a session's start while the root's AGENTS.md reaches no session: a CLAUDE.md is
    there, it does not import AGENTS.md, and nobody set `instructionFiles`. The exact edit, for the
    session to ship; the file is the founder's and never rewritten here (card 0149). "" otherwise."""
    root = ctx.worktree_root
    agents = root / "AGENTS.md"
    claude = [root / name for name in _CLAUDE_MDS if hostos.is_file(root / name)]
    if not hostos.is_file(agents) or not claude or agents_md_mode(ctx) != AGENTS_MD_FALLBACK:
        return ""
    if hostos.realpath(agents) in {hostos.realpath(found) for path in claude for found in knowledge.imports(path)}:
        return ""
    return (f"\nAGENTS.md here ({agents.stat().st_size:,} bytes of rules) reaches no session: Claude Code "
            "loads it only where there is no CLAUDE.md, and no CLAUDE.md imports it. In your own worktree, "
            "add the line `@AGENTS.md` to CLAUDE.md and commit it in your next pull request; tell the "
            f"founder, who can say it stays out with `instructionFiles` \"claude-md\" under "
            f"`pluginConfigs.{AGENTS_MD_PLUGIN}.options` in .claude/settings.json.")
