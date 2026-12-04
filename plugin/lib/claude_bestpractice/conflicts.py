"""Detect and neutralise everything that competes for the same job.

Contradictory instruction is the failure this plugin exists to prevent, and the harness
resolves a contradiction by picking one arbitrarily. All discovered instruction files
are CONCATENATED rather than overriding each other, so a stale block written into a
global file by some tool a year ago silently argues with us in every project on the
machine.

What can actually be done, and what cannot:

* A plugin CANNOT disable another plugin. No manifest field exists — verified by
  grepping the installed binary for every plausible key. Dependencies point one way:
  require, never exclude. So governance is CURATION plus HOOKS, not veto.
* Loose hooks written directly into project settings by other installers are not
  plugins, are invisible to plugin listings, and will double-fire alongside ours.
  Those we can quarantine, because they live in a file we may edit.
* A rival tool's instruction file can be excluded by path. A file Claude Code loads as the
  project's or the founder's instructions (CLAUDE.md, AGENTS.md, rules, and any file a
  CLAUDE.md imports with `@`) never is (card 0132).
* Everything else is reported, never silently altered. Deleting another tool's
  configuration without asking is how a plugin gets uninstalled in anger.

Nothing here modifies anything unless explicitly asked. Detection runs anywhere;
`apply` is a deliberate command.
"""

from __future__ import annotations

import contextlib
import json
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from . import hostos, knowledge, store
from .gitctx import GitContext

# Written into the founder's own `.claude/settings.json`, so it has to name the thing
# that wrote it. It said `_founderOsQuarantined` — a name this project shed before it ever
# shipped, leaving a reader of their own configuration with no way to tell what put it
# there. No legacy reader: the rename predates the first release, so no settings file
# anywhere carries the old key, and a compat path for a format that never shipped is what
# this project's own slop gate refuses — as it did, when this fix first tried to add one.
QUARANTINE_KEY = "_claudeBestpracticeQuarantined"
SETTINGS_FILES = (".claude/settings.json", ".claude/settings.local.json")

# Tools that own the same territory. Presence is not a problem by itself; two systems
# both injecting project context, both gating Stop, or both writing memory is.
_COMPETING_MARKERS: list[tuple[str, str, str]] = [
    ("claude-mem", "memory", "injects its own session context and writes a parallel memory store"),
    ("superpowers", "workflow", "injects an unconditional instruction block every session"),
    ("hookify", "enforcement", "runs its own rule engine on the same events"),
    ("ruflo", "workflow", "appends a block to the global instruction file"),
    ("superclaude", "workflow", "installs a large always-on command and agent set"),
    ("claude-flow", "orchestration", "runs a competing session orchestrator"),
]

# Events where two independent handlers produce two independent outcomes for one action: a Stop
# gate and another disagreeing whether the turn may end, two PreToolUse decisions with no
# precedence between them. SessionStart, SubagentStart and PreCompact are not among them: each
# hook's context or instructions are added beside the others', and nothing is decided. Counted
# as contested since 1.0.0, a project's own memory hook was offered for quarantine by `adopt`,
# which would have left the founder's sessions with no memory (2.22.0 audit).
_CONTESTED_EVENTS = {"Stop", "PreToolUse"}


@dataclass
class Conflict:
    kind: str
    where: str
    detail: str
    action: str

    def __str__(self) -> str:
        return f"[{self.kind}] {self.where}: {self.detail}"


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _ours(command: str) -> bool:
    return "claude-bestpractice" in command or "claude_bestpractice" in command


def _handlers(matchers: object) -> list[dict]:
    """Every handler under an event, tolerating any shape another tool wrote."""
    out: list[dict] = []
    if not isinstance(matchers, list):
        return out
    for matcher in matchers:
        if isinstance(matcher, dict):
            out.extend(h for h in matcher.get("hooks", []) if isinstance(h, dict))
    return out


def loose_hooks(ctx: GitContext) -> list[Conflict]:
    """Hook entries written straight into project settings by another installer.

    These are the ones that actually double-fire: two Stop gates disagreeing about
    whether the turn may end, two PreToolUse handlers both returning a decision with no
    documented precedence between them.
    """
    out: list[Conflict] = []
    for rel in SETTINGS_FILES:
        hooks = _read_json(ctx.worktree_root / rel).get("hooks")
        if not isinstance(hooks, dict):
            continue
        for event, matchers in hooks.items():
            if event == QUARANTINE_KEY:
                continue
            contested = event in _CONTESTED_EVENTS
            for handler in _handlers(matchers):
                command = str(handler.get("command", ""))
                if _ours(command):
                    continue
                out.append(
                    Conflict(
                        "loose-hook",
                        f"{rel}:{event}",
                        f"{command[:80]} — "
                        + ("contests an event we own" if contested else "runs alongside ours"),
                        "quarantine" if contested else "report",
                    )
                )
    return out


# Roughly two thousand tokens. Below it a project instruction file is doing its job; above
# it, it is a standing tax on every turn that nobody is measuring.
PROJECT_INSTRUCTIONS_MAX_BYTES = 8_000


def competing_instructions(ctx: GitContext) -> list[Conflict]:
    """Instruction files that will be concatenated with ours and may contradict them."""
    out: list[Conflict] = []
    # The project's OWN CLAUDE.md was missing from this list, which is the one file here
    # that is always legitimate and most likely to grow: the plugin watched the global one
    # and every rival tool's, and not the one sitting next to it. Reported indirectly by
    # #81, whose workaround was six hand-written lines added to exactly that file.
    #
    # A different threshold and a different remedy, because it is not a competitor. Below
    # this it is doing its job; above it, it is spending the context budget of every turn
    # in every session, and trimming is the answer rather than excluding.
    project = ctx.worktree_root / "CLAUDE.md"
    if hostos.is_file(project):
        try:
            size = project.stat().st_size
        except OSError:
            size = 0
        if size > PROJECT_INSTRUCTIONS_MAX_BYTES:
            out.append(
                Conflict(
                    "instruction-file",
                    str(project),
                    f"{size} bytes loaded into every turn of every session; "
                    "move what a session can derive into lazily-loaded files",
                    "trim",
                )
            )

    return out + _rival_instructions(ctx)


def _rival_instructions(ctx: GitContext) -> list[Conflict]:
    """Another tool's instruction file, offered for `claudeMdExcludes` unless Claude Code loads it."""
    out: list[Conflict] = []
    # Only a rival tool's files. AGENTS.md and ~/.claude/CLAUDE.md were here, marked
    # "exclude": Claude Code loads AGENTS.md as the project's instructions since 2.1.277
    # (alone, beside CLAUDE.md under "Project instructions", or through `@AGENTS.md`), and
    # `claudeMdExcludes` drops it — following adopt removed every rule of a repository whose
    # CLAUDE.md is `@AGENTS.md` (card 0132). The founder's own ~/.claude/CLAUDE.md is theirs,
    # not a competitor; what it costs per turn is `claude-bp rules`.
    candidates = [
        ctx.worktree_root / ".cursorrules",
        ctx.worktree_root / ".windsurfrules",
    ]
    # A rival file a CLAUDE.md imports (`@.cursorrules`) is loaded, and `claudeMdExcludes`
    # drops an imported file: excluding it removes those rules (card 0132, review round 1).
    present = [path for path in candidates if hostos.is_file(path)]
    loaded = {hostos.resolve(path) for path in knowledge.at_launch(ctx)} if present else set()
    for path in present:
        if hostos.resolve(path) in loaded:
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size < 200:
            continue
        out.append(
            Conflict(
                "instruction-file",
                str(path),
                f"{size} bytes concatenated into every session; contradictions resolve arbitrarily",
                "exclude",
            )
        )
    return out


def _installed_plugin_names() -> set[str]:
    """Plugin identifiers from both places the harness records them."""
    names: list[str] = []
    installed = _read_json(Path.home() / ".claude" / "plugins" / "installed_plugins.json")
    for key, value in installed.items():
        names.append(str(key))
        if isinstance(value, dict):
            names.extend(str(k) for k in value)

    enabled = _read_json(Path.home() / ".claude" / "settings.json").get("enabledPlugins")
    if isinstance(enabled, dict):
        names.extend(str(k) for k in enabled)
    return {name.lower() for name in names}


def competing_plugins() -> list[Conflict]:
    """Installed plugins that own the same job. Reported; never touched automatically."""
    installed = _installed_plugin_names()
    return [
        Conflict("competing-plugin", marker, f"owns {territory}: {why}", "disable")
        for marker, territory, why in _COMPETING_MARKERS
        if any(marker in name for name in installed)
    ]


def detect(ctx: GitContext) -> list[Conflict]:
    return loose_hooks(ctx) + competing_instructions(ctx) + competing_plugins()


def quarantine_loose_hooks(ctx: GitContext) -> tuple[int, list[str]]:
    """Move contesting hook entries into a labelled block instead of deleting them.

    Never a silent delete. The founder's own hooks may be load-bearing for something
    unrelated, and a plugin that removes another tool's configuration without saying so
    is a plugin that gets uninstalled the first time someone notices.

    Returns (moved, backups written).
    """
    moved = 0
    backups: list[str] = []

    for rel in SETTINGS_FILES:
        path = ctx.worktree_root / rel
        data = _read_json(path)
        hooks = data.get("hooks")
        if not isinstance(hooks, dict):
            continue

        quarantined = data.get(QUARANTINE_KEY)
        quarantined = quarantined if isinstance(quarantined, dict) else {}
        remaining: dict[str, list] = {}
        parked = 0

        for event, matchers in hooks.items():
            if event == QUARANTINE_KEY or not isinstance(matchers, list):
                continue
            keep, park = _split_matchers(event, matchers)
            if keep:
                remaining[event] = keep
            if park:
                quarantined.setdefault(event, []).extend(park)
                parked += len(park)

        # Counted per file. A running total across both rewrote settings.local.json because
        # settings.json had something to park: reformatted, loosened, and given an empty
        # quarantine block, with nothing in it moved.
        if not parked:
            continue
        moved += parked

        # 0600, not 0644. settings.local.json is where personal tokens live, and the
        # backup is a NEW file no standard .gitignore covers — so a world-readable copy
        # of someone's credentials appears next to it, ready for the next `git add -A`.
        backup = path.with_suffix(path.suffix + ".claude-bestpractice.bak")
        store.atomic_write(backup, json.dumps(data, indent=2), mode=0o600)
        backups.append(backup.name)

        data["hooks"] = remaining
        data[QUARANTINE_KEY] = quarantined
        _rewrite(path, data)

    return moved, backups


def _rewrite(path: Path, data: dict) -> None:
    """Write a settings file back with the mode it had.

    It was written 0644 whatever it had been. settings.local.json is where personal tokens
    live, and a founder's 0600 became 0644 through `adopt` and stayed that way through
    `adopt --restore`.
    """
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except OSError:
        mode = 0o644
    store.atomic_write(path, json.dumps(data, indent=2) + "\n", mode=mode)
    # The create is narrowed by the umask; the file had exactly this mode before.
    with contextlib.suppress(OSError):
        path.chmod(mode)


def drop_empty_quarantine(ctx: GitContext) -> list[str]:
    """Take out a quarantine block with nothing in it. Returns the files it came out of.

    What the running count left in a settings file it had nothing to take from.
    """
    cleaned = []
    for rel in SETTINGS_FILES:
        path = ctx.worktree_root / rel
        data = _read_json(path)
        if data.get(QUARANTINE_KEY) != {}:
            continue
        data.pop(QUARANTINE_KEY)
        _rewrite(path, data)
        cleaned.append(rel)
    return cleaned


def _split_matchers(event: str, matchers: list) -> tuple[list, list]:
    """Ours stays, theirs is parked — but only on events where two answers conflict.

    An uncontested event (a formatter on PostToolUse, say) is left entirely alone. This
    is a targeted takeover of the decisions we own, not a land grab.
    """
    if event not in _CONTESTED_EVENTS:
        return list(matchers), []

    keep, park = [], []
    for matcher in matchers:
        handlers = _handlers([matcher])
        if handlers and all(_ours(str(h.get("command", ""))) for h in handlers):
            keep.append(matcher)
        else:
            park.append(matcher)
    return keep, park


def restore_quarantined(ctx: GitContext) -> int:
    """Put quarantined hooks back. An override nobody can undo is a trap."""
    restored = 0
    for rel in SETTINGS_FILES:
        path = ctx.worktree_root / rel
        data = _read_json(path)
        parked = data.get(QUARANTINE_KEY)
        if not isinstance(parked, dict) or not parked:
            continue
        hooks = data.get("hooks")
        hooks = hooks if isinstance(hooks, dict) else {}
        for event, matchers in parked.items():
            hooks.setdefault(event, []).extend(matchers)
            restored += len(matchers)
        data["hooks"] = hooks
        data.pop(QUARANTINE_KEY, None)
        _rewrite(path, data)
    return restored


def exclusion_settings(conflicts: list[Conflict]) -> dict:
    """The settings block that stops competing instruction files being concatenated.

    Only what is marked "exclude": it took every instruction file, so the project's own
    CLAUDE.md over the trim line was offered for exclusion beside its advice to trim."""
    excludes = [c.where for c in conflicts if c.kind == "instruction-file" and c.action == "exclude"]
    return {"claudeMdExcludes": excludes} if excludes else {}


_ANSI = re.compile(r"\033\[[0-9;]*m")


def render(conflicts: list[Conflict]) -> str:
    if not conflicts:
        return "no conflicts detected"
    lines = [f"{len(conflicts)} conflict(s):"]
    for conflict in conflicts:
        lines.append(f"  {conflict}")
        lines.append(f"      -> {conflict.action}")
    return _ANSI.sub("", "\n".join(lines))
