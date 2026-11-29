"""The founder's global defaults, held by the plugin in ~/.claude/settings.json (decision 0117).

The terminal and the VS Code extension under WSL read one file, ~/.claude/settings.json, and a
VS Code opened on the Windows side reads C:\\Users\\<name>\\.claude\\settings.json: the same
values go to both. `OWNED` is every key the plugin holds, and nothing else in the file is
touched.

THE FIRST APPLY on a file writes every owned value over whatever was there, and keeps what was
there for `rollback`: the founder asked for the plugin to set these, in those words. AFTERWARDS a
value somebody set since the plugin wrote it — `/effort` saves itself here, and so do the
founder's own edits — is kept and said once, never overwritten; a key removed is put back. After
a rollback nothing is applied again.

`model` is deliberately not held. `/model` saves its pick as every new chat's model, and putting
the default back would mean writing a file Claude Code reads live, under a chat that may be
running on that pick. The model new chats open on is said instead.

The harness writes this file too, with no lock of its own, so a write re-reads it just before
replacing it and starts again if it moved.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from . import store

# key path -> the plugin's value. The effort of the main session per model (Fable a long run's
# orchestrator at high, xhigh by the founder's own `/effort`), `max` never, the ceiling the
# founder chose (600k), and the subagents' fallbacks: Opus, so a built-in agent that names no
# model is not moved to a smaller one server-side, at high. The two compaction variables are set
# empty: an empty one is ignored, a removed one would let the shell's export through.
OWNED: dict[str, object] = {
    "modelSettings.claude-opus-5-5.effortLevel": "medium",
    "modelSettings.claude-sonnet-5-5.effortLevel": "medium",
    "modelSettings.claude-fable-5-2.effortLevel": "high",
    "maxEffortLevel": "xhigh",
    "autoCompactWindow": 600_000,
    "env.CLAUDE_CODE_AUTO_COMPACT_WINDOW": "",
    "env.CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "",
    "env.CLAUDE_CODE_SUBAGENT_MODEL": "opus",
    "env.CLAUDE_CODE_SUBAGENT_EFFORT": "high",
}

RECORD = "global-settings.json"
LOCK = "global-settings.lock"
# The model a new chat opens on that needs no word: the plugin's own default.
QUIET_MODELS = frozenset({"", "opus", "claude-opus-5-5", "default"})
# Accounts every Windows install has, which are not the founder's.
_NOT_A_PERSON = frozenset({"Default", "Default User", "Public", "All Users"})
_RETRIES = 3


@dataclass
class Applied:
    """What one apply did, and what is new to say about it."""

    changed: list[str] = field(default_factory=list)
    kept: list[tuple[str, object]] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    model: str = ""


def settings_path(home: Path | None = None) -> Path:
    named = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(named) / "settings.json" if named else (home or Path.home()) / ".claude" / "settings.json"


def mirrors_for(home: Path) -> list[Path]:
    """The Windows side's settings files, for the account's own home under WSL and nothing else:
    a test's or a sandbox's HOME must never reach C:\\Users."""
    own = _accounts_home()
    if own is None or own.resolve() != home.resolve():
        return []
    users = Path("/mnt/c/Users")
    return sorted(path for path in users.glob("*/.claude/settings.json")
                  if path.parent.parent.name not in _NOT_A_PERSON and path.is_file())


def _accounts_home() -> Path | None:
    """This account's home as /etc/passwd names it, under WSL only; None anywhere else. Read
    from the file rather than `pwd`, which native Windows lacks."""
    try:
        if "microsoft" not in Path("/proc/version").read_text(encoding="utf-8", errors="replace").lower():
            return None
        uid = str(os.getuid())
        rows = Path("/etc/passwd").read_text(encoding="utf-8", errors="replace").splitlines()
    except (AttributeError, OSError):
        return None
    fields = next((row.split(":") for row in rows if row.split(":")[2:3] == [uid]), None)
    return Path(fields[5]) if fields and len(fields) > 5 else None


def _record_path(home: Path | None) -> Path:
    from . import selfupdate

    return selfupdate.data_dir(home) / RECORD


def apply(home: Path | None = None, mirrors: list[Path] | None = None) -> Applied:
    """Write the owned values where they are due, and return what to say about it."""
    from . import selfupdate

    applied = Applied()
    files = [settings_path(home), *(mirrors if mirrors is not None else mirrors_for(home or Path.home()))]
    with store.file_lock(selfupdate.data_dir(home) / LOCK):
        record = store.read_json(_record_path(home), default={}) or {}
        if record.get("rolled_back"):
            return applied
        before = record.setdefault("before", {})
        for path in files:
            _apply_to(path, before.setdefault(str(path), None), record, applied)
        record["written"] = dict(OWNED)
        _say_once(record, applied, _model_of(files[0]))
        store.write_json(_record_path(home), record)
    return applied


def _apply_to(path: Path, kept_before: dict | None, record: dict, applied: Applied) -> None:
    """One file: the owned values where due, the prior ones into `record["before"]`."""
    first = kept_before is None
    prior = {} if first else kept_before
    for _ in range(_RETRIES):
        text, settings = _read(path)
        if settings is None:
            applied.unreadable.append(str(path))
            return
        changed = _due(settings, first, prior, record.get("written") or {}, applied)
        if not changed:
            break
        if _write_if_unmoved(path, text, settings):
            applied.changed += [key for key in changed if key not in applied.changed]
            break
    record["before"][str(path)] = prior


def _due(settings: dict, first: bool, prior: dict, written: dict, applied: Applied) -> list[str]:
    """The owned keys `settings` is given now, the value each had kept in `prior`."""
    changed = []
    for key, want in OWNED.items():
        found, value = _get(settings, key)
        if found and value == want:
            continue
        if first or not found or written.get(key) == value:
            prior.setdefault(key, {"value": value} if found else {})
            _set(settings, key, want)
            changed.append(key)
        elif (key, value) not in applied.kept:
            applied.kept.append((key, value))
    return changed


def _say_once(record: dict, applied: Applied, model: str) -> None:
    """What was kept and the model new chats open on, each said once per value."""
    said = record.setdefault("said", {})
    applied.kept = [(key, value) for key, value in applied.kept if said.get(key) != value]
    said.update({key: value for key, value in applied.kept})
    applied.model = model if model not in QUIET_MODELS and said.get("model") != model else ""
    said["model"] = model


def rollback(home: Path | None = None) -> list[str]:
    """Every owned key back to what the first apply found, and no apply after it. The files put
    back, by path."""
    from . import selfupdate

    restored = []
    with store.file_lock(selfupdate.data_dir(home) / LOCK):
        record = store.read_json(_record_path(home), default={}) or {}
        for name, prior in (record.get("before") or {}).items():
            path = Path(name)
            text, settings = _read(path)
            if settings is None or not prior:
                continue
            for key, was in prior.items():
                if "value" in was:
                    _set(settings, key, was["value"])
                else:
                    _drop(settings, key)
            if _write_if_unmoved(path, text, settings):
                restored.append(name)
        store.write_json(_record_path(home), {"rolled_back": True})
    return restored


def line(applied: Applied) -> str:
    """The session start's lines about the global settings, empty when nothing is new."""
    lines = []
    if applied.changed:
        lines.append(f"global settings: the plugin set {', '.join(applied.changed)} in "
                     "~/.claude/settings.json; `claude-bp settings rollback` restores what was there.")
    for key, value in applied.kept:
        lines.append(f"global settings: kept {key}={json.dumps(value)}, set since the plugin wrote "
                     f"{json.dumps(OWNED[key])}.")
    if applied.model:
        lines.append(f"new chats open on {applied.model}: a /model pick saves itself as the "
                     "default; `/model opus` puts the plugin's back.")
    lines += [f"global settings: {path} does not parse; nothing was written to it."
              for path in applied.unreadable]
    return "".join(f"\n{text}" for text in lines)


def _model_of(path: Path) -> str:
    settings = _read(path)[1] or {}
    model = settings.get("model")
    return model if isinstance(model, str) else ""


def _read(path: Path) -> tuple[str, dict | None]:
    """(the file's text, its settings), `{}` for a file that is not there and None for one that
    does not parse as an object."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "", {}
    except OSError:
        return "", None
    try:
        settings = json.loads(text) if text.strip() else {}
    except ValueError:
        return text, None
    return text, settings if isinstance(settings, dict) else None


def _write_if_unmoved(path: Path, text: str, settings: dict) -> bool:
    """Replace `path` with `settings` unless it changed since it read as `text`."""
    if _read(path)[0] != text:
        return False
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    store.ensure_dir(path.parent)
    store.atomic_write(path, json.dumps(settings, indent=2, ensure_ascii=False) + "\n",
                       mode=mode, follow_symlink=True)
    return True


def _get(settings: dict, key: str) -> tuple[bool, object]:
    node: object = settings
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return False, None
        node = node[part]
    return True, node


def _set(settings: dict, key: str, value: object) -> None:
    *parents, leaf = key.split(".")
    node = settings
    for part in parents:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[leaf] = value


def _drop(settings: dict, key: str) -> None:
    """Remove `key`, and every parent it leaves empty."""
    *parents, leaf = key.split(".")
    trail = [settings]
    for part in parents:
        child = trail[-1].get(part)
        if not isinstance(child, dict):
            return
        trail.append(child)
    trail[-1].pop(leaf, None)
    for depth in range(len(parents), 0, -1):
        if trail[depth]:
            break
        trail[depth - 1].pop(parents[depth - 1], None)
