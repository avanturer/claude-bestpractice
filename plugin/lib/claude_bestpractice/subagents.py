"""Who a subagent runs as, and how many of them a turn is allowed to start.

A spawn is the one tool call whose cost is decided entirely by a field nobody has to
fill in. Claude Code resolves the model in this order — the call's own `model`, the
agent definition's frontmatter, `CLAUDE_CODE_SUBAGENT_MODEL`, and then the session's
model — so a call that names nothing runs on whatever the parent is running on, which
in this founder's sessions is the most expensive model available. Three Explore agents
grepping for a filename then cost three times what the turn is worth, and nothing
anywhere records that a choice was made, because none was.

Two things are asked here, and only the two that a gate can actually decide.

THE TIER IS NAMED. Either in the call or pinned in the agent's own definition, which is
the founder's file and their choice to make once. `inherit` counts from a definition and
not from a call: in a file it is a decision somebody wrote down, in a call it is the
default spelled out. A fork names nothing and is not asked to: it runs on the session's
own model whatever the call says (`FORK`).

THE COUNT IS BOUNDED. Parallel agents are the cheapest-looking way to go faster and the
most expensive way to be wrong: each one pays for its own context, and four searching
the same repository produce four copies of the same answer. `subagent_fanout` is the
founder's number, and past it the spawn is refused with what it costs. An agent whose own
definition gives it no tool that reads the tree, only the web's (`reads_no_tree`), searches
no repository and copies no answer: it is counted apart, against `research_fanout`. Six
web researchers of one turn, each on its own subject, were refused three of six as agents
"searching the same tree" (#378).

What is deliberately NOT asked: a written justification. No gate can tell a true reason
from a plausible one, and demanding a sentence would buy a sentence. The tier guide goes
in the refusal and in the skill, where a reason belongs.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from . import founder, redact, search, spend, store
from .gitctx import GitContext

# Both spellings the harness has used for the spawn. The tool is `Agent` in current
# Claude Code tool events; `Task` is what it was called, and a matcher that lost the old
# name on an older install would be a gate that silently stops running.
SPAWN_TOOLS = ("Agent", "Task")

# The aliases Claude Code accepts, in the order they cost. Verified against the model
# configuration documentation rather than remembered: a tier list this plugin invented
# would refuse a spelling the harness accepts, which is a gate that blocks correct work.
TIERS = ("haiku", "sonnet", "opus", "fable")
INHERIT = "inherit"

# The spawn that copies this session instead of starting an agent. Claude Code runs it on the
# parent's model and ignores `model` on the call, because the fork reads the parent's prompt
# cache and another model would throw that cache away. So nobody defaulted into anything, and
# the tier refusal asked a fork for a field the harness discards: one more round trip on every
# fork, which 2.1.302 turned on by default in VS Code, the desktop app and `claude -p`.
FORK = "fork"


def is_a_fork(subagent_type: str) -> bool:
    """Is this spawn a fork of the session, which runs on its model whatever the call names?"""
    return (subagent_type or "").strip().lower() == FORK

# A pinned full model id is a named tier too — `claude-sonnet-5`, `claude-opus-5`. The
# point is that somebody chose, not that they chose from a list of four.
_MODEL_ID = re.compile(r"^claude-[a-z0-9.\-]+$", re.I)

_FRONTMATTER_MODEL = re.compile(r"^model\s*:\s*(?P<model>[^\s#]+)", re.M)
_FRONTMATTER_EFFORT = re.compile(r"^effort\s*:\s*(?P<effort>[^\s#]+)", re.M)

# The tools an agent writes files with. One with none of them only reads, whatever its Bash does.
WRITING_TOOLS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})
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
# The tiers too small to write unreviewed code: on impossible tasks Sonnet 5.5 special-cases the
# tests 21.7% of the time and Opus 5.5 2.8% (Truthgate, 2026).
BELOW_A_WRITER = frozenset({"haiku", "sonnet"})

WHAT_EACH_TIER_IS_FOR = (
    "    haiku   runs as `subagent_min_model` when that is higher, sonnet unless the founder "
    "lowered it\n"
    "    sonnet  an agent that only reads: exploring, research\n"
    "    opus    anything that writes code, a review, a judgement the parent cannot make — "
    "or a role (`bestpractice:planner`, `implementer`, `independent-reviewer`), which pins its own\n"
    "    fable   a long autonomous run that has to investigate before it acts\n"
)


def names_a_tier(value: str) -> bool:
    """Is this a model the caller actually chose, rather than one they defaulted into?"""
    named = (value or "").strip().lower()
    return named in TIERS or bool(_MODEL_ID.match(named))


def pinned_tier(ctx: GitContext, subagent_type: str, home: Path | None = None) -> str:
    """The model an agent's own definition pins, or "" when it pins none.

    Where a definition can be (`_definitions`): this repository and the founder's home
    directory for a bare name, the named plugin's own agents for a `plugin:agent` one.

    The built-in agents — Explore, Plan, general-purpose — have no file anywhere, so they
    pin nothing and every call that uses one has to say what it runs as. That is not an
    oversight in this rule, it is the case it exists for: those three are what a session
    reaches for without thinking.
    """
    for text in _definitions(ctx, subagent_type, home):
        match = _FRONTMATTER_MODEL.search(_frontmatter(text))
        if match:
            return match.group("model").strip().strip("\"'").lower()
    return ""


def pinned_effort(ctx: GitContext, subagent_type: str, home: Path | None = None) -> str:
    """The effort an agent's own definition pins, or "". A definition that pins one is a role."""
    for text in _definitions(ctx, subagent_type, home)[:1]:
        match = _FRONTMATTER_EFFORT.search(_frontmatter(text))
        if match:
            return match.group("effort").strip().strip("\"'").lower()
    return ""


def writes(ctx: GitContext, subagent_type: str, home: Path | None = None) -> bool:
    """Whether an agent of `subagent_type` can write a file: a definition listing a writing tool
    or listing none, or a built-in other than the read-only ones."""
    if not _definitions(ctx, subagent_type, home):
        return _builtin(subagent_type) not in READ_ONLY_BUILTINS
    tools = tools_of(ctx, subagent_type, home)
    return tools is None or any(tool in WRITING_TOOLS for tool in tools)


def role_refusal(ctx: GitContext, subagent_type: str, model: str, effort: str,
                 home: Path | None = None) -> str:
    """Why this spawn runs other than its role says, or "" (decision 0118).

    A role's model and effort are its definition's, and a call cannot move them. An agent that
    can write runs on Opus or above when the call names its model: a definition that pins a
    smaller one is somebody's decision (0051) and stands. Nothing that only reads runs at
    `max`, which costs about five times `xhigh` for answers measured no better. While the fuse
    stands on a rung (decision 0123), the planner runs at `high`: named, or its own effort
    spelled out; a call naming none is sent back for it.
    """
    named, asked = (model or "").strip().lower(), (effort or "").strip().lower()
    return (_moved_a_role(ctx, subagent_type, named, asked, home)
            or _max_for_a_reader(ctx, subagent_type, asked, home)
            or _small_for_a_writer(ctx, subagent_type, named, home))


# The role the fuse moves from its first rung on, and the effort it runs at there (decision 0123).
FUSED_ROLE, FUSED_EFFORT = "planner", "high"


def _fused(ctx: GitContext, kind: str) -> int:
    """The fuse's rung where this is the planner, else 0."""
    from . import fuse

    return fuse.rung(ctx) if (kind or "").strip().split(":")[-1].lower() == FUSED_ROLE else 0


def _moved_a_role(ctx: GitContext, kind: str, named: str, asked: str, home: Path | None) -> str:
    pinned_model, pinned = pinned_tier(ctx, kind, home), pinned_effort(ctx, kind, home)
    if not pinned:
        return ""
    same_model = _same_model(named, pinned_model)
    rung = _fused(ctx, kind) if same_model else 0
    if rung and not asked:
        return (f"claude-bestpractice: the fuse stands on rung {rung} (`claude-bp spend --fuse`): "
                f"the cards cost past their baseline, and `{kind}` runs at {FUSED_EFFORT}.\n"
                f"  Send it again with `effort: \"{FUSED_EFFORT}\"`; `effort: \"{pinned}\"` keeps its "
                "own effort for a card that needs it.")
    allowed = ("", pinned, FUSED_EFFORT) if rung else ("", pinned)
    if same_model and asked in allowed:
        return ""
    return (f"claude-bestpractice: `{kind}` is a role: its definition runs it on {pinned_model} at "
            f"{pinned} effort, and this call asks for {named or pinned_model} at {asked or pinned}.\n"
            "  Send it again without `model` and `effort`. A different model or effort is a "
            "different role: write its definition, or use another agent.")


def _max_for_a_reader(ctx: GitContext, kind: str, asked: str, home: Path | None) -> str:
    if (asked or pinned_effort(ctx, kind, home)) != "max" or writes(ctx, kind, home):
        return ""
    return (f"claude-bestpractice: `{kind}` only reads, and `max` effort costs about five times "
            "`xhigh` for answers measured no better on such work.\n"
            "  Send it again with `effort: \"high\"`, or without `effort`.")


def _same_model(named: str, pinned: str) -> bool:
    """Whether a call naming `named` (or nothing) runs the model its definition pins."""
    return not named or _family(named) == _family(pinned)


def _family(model: str) -> str:
    """The tier a model id or alias names, as the harness runs it (`claude-sonnet-5-5` is
    Sonnet, `opus[1m]` Opus), or the word itself where it names no tier (`inherit`)."""
    return spend.model_family(model) or model


def _small_for_a_writer(ctx: GitContext, kind: str, named: str, home: Path | None) -> str:
    if _family(named) not in BELOW_A_WRITER or not writes(ctx, kind, home):
        return ""
    return (f"claude-bestpractice: `{kind}` can write files, and an agent that writes code runs on "
            f"Opus: on {named} it special-cases tests several times as often.\n"
            "  Send it again with `model: \"opus\"`; or, to search or read, use one that cannot "
            "write: `Explore`, `bestpractice:independent-reviewer`, `bestpractice:web-researcher`.")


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
    here = {str(ctx.worktree_root), str(ctx.worktree_root.resolve())}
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


def tier_refusal(subagent_type: str, pinned: str) -> str:
    """Why a spawn that names no tier is refused, and how to name one."""
    named = subagent_type or "this agent"
    pinned_said = (
        f"  Its definition says `model: {pinned}`, which is the parent's model spelled "
        "out rather than a tier chosen for the work.\n" if pinned == INHERIT else
        f"  Nothing pins a model for `{named}`, so it would run on this session's own "
        "model — the most expensive one in the room.\n"
    )
    return (
        f"claude-bestpractice: this spawn of `{named}` does not say what model it runs as.\n"
        f"{pinned_said}"
        "  Pass `model` on the call:\n"
        f"{WHAT_EACH_TIER_IS_FOR}"
        "  A tier pinned in the agent's own definition counts and needs nothing here — "
        "that is the founder's choice, made once."
    )


# ---------------------------------------------------------------------------------------------
# How each spawn stands, read off the chat's transcript.

# Measured on Claude Code 2.1.322. A spawn is an assistant `tool_use` of `Agent`; its result is
# a `tool_result` under the call's id, written as the call returns. A spawn of an agent type
# nobody defined passed PreToolUse, failed inside the tool (PostToolUseFailure fired) and came
# back `is_error`: no agent ran. One sent to the background came back at once, its
# `toolUseResult` saying `async_launched` with the agent's id, and the agent reports back as a
# `queue-operation` `enqueue` of a `<task-notification>` naming the call's `<tool-use-id>`, the
# moment it ends, whether the turn is running or not.
AT_WORK = "at work"
NEVER_STARTED = "never started"
BACK = "back"

_A_SPAWN = re.compile(rb'"name":"(?:Agent|Task)"')
_REPORTED = re.compile(r"<tool-use-id>([^<\s]+)</tool-use-id>")
_NOTIFICATION = "<task-notification>"


def standing(transcript_path: str, since: float = 0.0) -> dict[str, tuple[str, str, str]]:
    """Each spawn the chat's transcript holds from `since` on, by its call's id: how it stands
    (`AT_WORK`, `NEVER_STARTED`, `BACK`), what it was sent to do, and the agent's id once it went
    to the background. Empty where the transcript cannot be read: its format is Claude Code's to
    change, and a spawn nothing here can read stands as it did before this was asked."""
    calls: dict[str, dict[str, str]] = {}
    reported: set[str] = set()
    for raw in founder.lines(transcript_path):
        if b'"tool_use"' in raw and _A_SPAWN.search(raw):
            _note_spawns(_decoded(raw), since, calls)
        elif calls and b'"tool_result"' in raw:
            _note_results(_decoded(raw), calls)
        elif b'"queue-operation"' in raw and b"<tool-use-id>" in raw:
            reported.update(_reports(_decoded(raw)))
    return {call: (_how(row, call in reported), row["said"], row["agent"])
            for call, row in calls.items()}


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


def _note_spawns(entry: dict, since: float, calls: dict[str, dict[str, str]]) -> None:
    if entry.get("type") != "assistant" or founder.moment(entry.get("timestamp")) < since:
        return
    for block in _blocks(entry):
        if block.get("type") == "tool_use" and block.get("name") in SPAWN_TOOLS and block.get("id"):
            sent = block.get("input") if isinstance(block.get("input"), dict) else {}
            said = str(sent.get("description") or sent.get("subagent_type") or "an agent")
            said = redact.scrub(" ".join(redact.strip_control(said).split()))[:DESCRIPTION_CHARS]
            calls[str(block["id"])] = {"said": said, "result": "", "agent": ""}


def _note_results(entry: dict, calls: dict[str, dict[str, str]]) -> None:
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


def _reports(entry: dict) -> list[str]:
    """The calls a task's notification says have ended, as the harness queued it."""
    said = str(entry.get("content") or "")
    if entry.get("operation") != "enqueue" or not said.lstrip().startswith(_NOTIFICATION):
        return []
    return _REPORTED.findall(said)


def _how(row: dict[str, str], reported: bool) -> str:
    """No result yet is an agent still running beside the turn; launched, it is at work until it
    reports. A notification can be filed before the result that launched it."""
    if row["result"] == NEVER_STARTED:
        return NEVER_STARTED
    return BACK if reported or row["result"] == BACK else AT_WORK


def never_started(transcript_path: str, calls: list[str]) -> set[str]:
    """Which of these spawns' calls came back an error, so that no agent ran (#316)."""
    wanted = {call for call in calls if call}
    if not wanted:
        return set()
    return {call for call, (how, _, _) in standing(transcript_path).items()
            if call in wanted and how == NEVER_STARTED}


def at_work(transcript_path: str, since: float = 0.0, but: str = "") -> list[str]:
    """What each agent the chat sent off from `since` on and that has not reported back was sent
    to do: the question the Stop gate asks of `background_tasks`, asked where no event carries
    them (#318). `but` is the agent asking, which is not waiting on itself."""
    return [said for how, said, agent in standing(transcript_path, since).values()
            if how == AT_WORK and not (but and agent == but)]


# ---------------------------------------------------------------------------------------------
# What a spawn said when it came back.

_NOTIFIED_AGENT = re.compile(r"<task-id>([^<\s]+)</task-id>")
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


def came_back(transcript_path: str, kind: str) -> list[tuple[str, str, float]]:
    """Each reply a spawn of agent type `kind` (`bestpractice:` or not) came back with in the
    chat's transcript, oldest first: the agent's id (its call's where none is given), what it
    said, and when. A foreground spawn's is its call's `tool_result`; a background one's is
    the `<task-notification>` the harness queued under the call's id when it ended, which no
    hook is handed."""
    calls: set[str] = set()
    back: list[tuple[str, str, float]] = []
    for raw in founder.lines(transcript_path):
        if b'"tool_use"' in raw and _A_SPAWN.search(raw):
            calls |= _spawns_of(_decoded(raw), kind)
        elif calls and b'"tool_result"' in raw:
            back += _replies(_decoded(raw), calls)
        elif calls and b'"queue-operation"' in raw and _NOTIFICATION.encode() in raw:
            back += _notified(_decoded(raw), calls)
    return back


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


def _notified(entry: dict, calls: set[str]) -> list[tuple[str, str, float]]:
    """The reply a background agent of `calls` ended with, as its notification carries it."""
    text = str(entry.get("content") or "")
    if entry.get("operation") != "enqueue" or not text.lstrip().startswith(_NOTIFICATION):
        return []
    called = [call for call in _REPORTED.findall(text) if call in calls]
    agent, reply = _NOTIFIED_AGENT.search(text), _NOTIFIED_RESULT.search(text)
    if not called or reply is None:
        return []
    return [(agent.group(1) if agent else called[0], reply.group(1),
             founder.moment(entry.get("timestamp")))]

# The agent this plugin ships for research on the web, which reads nothing of the tree.
WEB_RESEARCHER = "bestpractice:web-researcher"


def fanout_refusal(spawned: int, ceiling: int, research: int = 0) -> str:
    """Why the next parallel agent is refused, in what it costs rather than in a rule.
    `research` is `research_fanout`, the ceiling a web-only agent is counted against apart."""
    apart = (
        f"  An agent that only searches the web is counted apart, up to `research_fanout` "
        f"({research}): `subagent_type: \"{WEB_RESEARCHER}\"`, or any agent whose definition "
        "lists no tool but WebSearch, WebFetch and the search servers' search and fetch.\n"
        if research > 0 else "")
    return (
        f"claude-bestpractice: this turn has already started {spawned} subagent(s), and "
        f"the ceiling is {ceiling}.\n"
        "  Each one pays for its own context of this repository before it reads a single "
        "line of the answer, so a fan-out is the most expensive way there is to go "
        "slightly faster — and agents searching the same tree return the same answer "
        f"{spawned} times.\n"
        f"{apart}"
        "  Use what the ones already running come back with, or do this part yourself. "
        "If the work genuinely needs more, the founder raises `subagent_fanout`; it is "
        "their number, not this session's."
    )


def research_refusal(spawned: int, ceiling: int) -> str:
    """Why the next agent that only searches the web is refused."""
    return (
        f"claude-bestpractice: this turn has already started {spawned} agent(s) that only "
        f"search the web, and the ceiling for them is {ceiling} (`research_fanout`).\n"
        "  They read nothing of this repository, so they are counted apart from the agents "
        "that search it; each still pays for its own context and its own searches.\n"
        "  Give one agent two of the subjects, or wait for those running to come back. If the "
        "work genuinely needs more at once, the founder raises `research_fanout`; it is "
        "their number, not this session's."
    )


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
