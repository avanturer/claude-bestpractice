"""The founder's global defaults, held by the plugin in ~/.claude/settings.json (decision 0117).

The terminal and the VS Code extension under WSL read one file, ~/.claude/settings.json
(`$CLAUDE_CONFIG_DIR/settings.json` where that is set), and a VS Code opened on the Windows side
reads C:\\Users\\<name>\\.claude\\settings.json: the same values go to both. `OWNED` is every key
the plugin holds, and nothing else in the file is touched. Only on the founder's machine: the
account `gh` files as owns `defects.REPORT_REPO`. Anyone else who installs the plugin keeps their
settings as they are.

EVERY APPLY writes every owned value over whatever is there, and the first keeps what was there for
`rollback`: the founder asked for the plugin's values to win ("наш плагин должен иметь самую
высокую политику"). A value somebody set since — `/effort`, a hand edit, a per-model
`modelSettings.<model>.autoCompactWindow` or `maxEffortLevel` that beats the top-level one — is
written back and said once with the value it replaced; a key removed is put back. A project's own
settings, which the founder commits, are never written: what beats a held key there is said. After
a rollback nothing is applied again.

The record of a file lives beside it (`HELD`), not in the plugin's data directory, which an
uninstall deletes and a native Windows install keeps apart. The record is written before the
file: a write that then fails leaves the apply pending, and the next start finishes it.

`model` is deliberately not held. `/model` saves its pick as every new chat's model, and putting
the default back would mean writing a file Claude Code reads live, under a chat that may be
running on that pick. The model new chats open on is said instead.

The harness writes this file too, with no lock of its own: the new text is written and synced
beside it first, the file read again, and replaced only if it has not moved.
"""

from __future__ import annotations

import contextlib
import json
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from . import formerly, hostos, store

# key path -> the plugin's value. The effort of the main session per model (Fable a long run's
# orchestrator at high, xhigh by the founder's own `/effort`), `max` never, the ceiling at
# Claude Code's own 1M-model default (400k), and the subagents' fallbacks: Opus, so a built-in agent that names no
# model is not moved to a smaller one server-side, at high. The two compaction variables are set
# empty: an empty one is ignored, a removed one would let the shell's export through.
OWNED: dict[str, object] = {
    "modelSettings.claude-opus-5-5.effortLevel": "medium",
    "modelSettings.claude-sonnet-5-5.effortLevel": "medium",
    "modelSettings.claude-fable-5-2.effortLevel": "high",
    "maxEffortLevel": "xhigh",
    "autoCompactWindow": 400_000,
    "env.CLAUDE_CODE_AUTO_COMPACT_WINDOW": "",
    "env.CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "",
    "env.CLAUDE_CODE_SUBAGENT_MODEL": "opus",
    "env.CLAUDE_CODE_SUBAGENT_EFFORT": "high",
}
# Keys that, set in a project's settings, beat an owned one where Claude Code reads them: said,
# never written (the project's files are the founder's).
_OVERRIDES = ("autoCompactWindow", "maxEffortLevel", "effortLevel")
# Top-level owned keys a `modelSettings.<model>` entry in a held file beats for that model: held
# there too, at the top-level value, wherever one is set.
_PER_MODEL = ("autoCompactWindow", "maxEffortLevel")

HELD = "vibecode-bestway-held.json"
LOCK = "vibecode-bestway-held.lock"
# The model a new chat opens on that needs no word: the plugin's own default.
QUIET_MODELS = frozenset({"", "opus", "claude-opus-5-5", "default"})
# Accounts every Windows install has, which are not the founder's.
_NOT_A_PERSON = frozenset({"default", "default user", "public", "all users", "defaultapppool"})
_RETRIES = 3


@dataclass
class Applied:
    """What one apply did, and what is new to say about it."""

    changed: list[str] = field(default_factory=list)
    put_back: list[tuple[str, object]] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    unwritable: list[str] = field(default_factory=list)
    overridden: list[str] = field(default_factory=list)
    model: str = ""


def settings_path(home: Path | None = None) -> Path:
    named = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(named) / "settings.json" if named else (home or Path.home()) / ".claude" / "settings.json"


def founders_machine() -> bool:
    """Whether the account `gh` files as owns the plugin's repository: the founder's machine."""
    from . import defects

    return defects.gh_account().lower() == defects.REPORT_REPO.split("/")[0].lower()


def mirrors_for(home: Path) -> list[Path]:
    """The Windows side's settings file of this account, under WSL and for its own home only: a
    test's or a sandbox's HOME never reaches C:\\Users, and neither does another person's profile.
    One profile with Claude Code settings is this account's; of several, the one named as the
    login is."""
    own = _accounts_home()
    if own is None or hostos.resolve(own) != hostos.resolve(home):
        return []
    found = sorted(path for path in Path("/mnt/c/Users").glob("*/.claude/settings.json")
                   if path.parent.parent.name.lower() not in _NOT_A_PERSON and hostos.is_file(path))
    if len(found) <= 1:
        return found
    login = (os.environ.get("USER") or os.environ.get("LOGNAME") or "").lower()
    return [path for path in found if path.parent.parent.name.lower() == login]


def _accounts_home() -> Path | None:
    """This account's home as /etc/passwd names it, under WSL only; None anywhere else. Read
    from the file rather than `pwd`, which native Windows lacks."""
    try:
        if "microsoft" not in hostos.proc("version").read_text(encoding="utf-8", errors="replace").lower():
            return None
        uid = str(os.getuid())
        rows = Path("/etc/passwd").read_text(encoding="utf-8", errors="replace").splitlines()
    except (AttributeError, OSError):
        return None
    fields = next((row.split(":") for row in rows if row.split(":")[2:3] == [uid]), None)
    return Path(fields[5]) if fields and len(fields) > 5 else None


def _files(home: Path | None, mirrors: list[Path] | None) -> list[Path]:
    return [settings_path(home), *(mirrors if mirrors is not None else mirrors_for(home or Path.home()))]


def apply(home: Path | None = None, mirrors: list[Path] | None = None,
          project: Path | None = None) -> Applied:
    """Write the owned values where they are due, and return what to say about it. `project` is
    the tree the session starts in, whose own settings may beat these."""
    applied = Applied()
    if not founders_machine():
        return applied
    files = _files(home, mirrors)
    for path in files:
        try:
            with store.file_lock(path.parent / LOCK):
                _apply_to(path, applied, is_main=path == files[0])
        except (OSError, store.LockTimeout):
            applied.unwritable.append(str(path))
    applied.overridden += _project_overrides(project)
    return applied


def _apply_to(path: Path, applied: Applied, is_main: bool) -> None:
    """One file under its lock: what is due written, what to say noted on `applied`."""
    held = _record_in(path.parent)
    record = store.read_json(held, default={}) or {}
    if record.get("rolled_back"):
        return
    text, settings = _read(path)
    if settings is None:
        _say(record, applied.unreadable, "unreadable", str(path))
        store.write_json(held, record)
        return
    if not text and hostos.exists(path):
        return  # empty mid-write, as a harness truncating first leaves it: the next start
    first = record.get("pending", True)
    record.setdefault("before", {})
    outcome = _write_due(path, text, settings, first, record, applied)
    if outcome == _LOST:
        applied.unwritable.append(str(path))
    if outcome in (_LOST, _UNPARSED):
        return
    record["pending"], record["written"] = False, dict(OWNED)
    if is_main:
        _say_model(record, applied, _read(path)[1] or {})
    store.write_json(held, record)


def _record_in(directory: Path) -> Path:
    """`HELD` in `directory`, the record 3.x kept there under the old name moved to it first: read
    as no record, it made the next apply a first one, which took the plugin's own values for the
    founder's and lost what `rollback` puts back."""
    held, former = directory / HELD, directory / formerly.HELD
    if not hostos.exists(held) and hostos.exists(former):
        with contextlib.suppress(OSError):
            hostos.replace(former, held)
    return held


# What `_write_due` did: wrote what was due, found nothing due, lost every compare-and-swap to
# another writer, or found the file no longer parsing under it.
_WROTE, _NOTHING_DUE, _LOST, _UNPARSED = "wrote", "nothing due", "lost", "unparsed"


def _write_due(path: Path, text: str, settings: dict, first: bool, record: dict,
               applied: Applied) -> str:
    """What is due written into `path`, the record saved before each attempt with `pending` as it
    stood, so a failed write is finished by the next start and a later apply never becomes a
    first one. `_LOST` is not `_NOTHING_DUE`: recorded as written, it read every founder value
    after it as one "set since", and the defaults never landed."""
    held = path.parent / HELD
    for _ in range(_RETRIES):
        put_back: list[tuple[str, object]] = []
        due = _due(settings, first, record, put_back)
        if not due:
            return _NOTHING_DUE
        record["pending"] = first
        store.write_json(held, record)
        if _replace_if_unmoved(path, text, settings):
            applied.changed += [key for key in due if key not in applied.changed]
            for key, value in put_back:  # said once the write landed, once per value
                _say(record, applied.put_back, f"put back {key}", (key, value), value)
            return _WROTE
        text, again = _read(path)
        if again is None:
            return _UNPARSED
        settings = again
    return _LOST


def _due(settings: dict, first: bool, record: dict, put_back: list) -> list[str]:
    """The held keys `settings` is given now, the value each had kept in `record["before"]`. A
    value set since the plugin wrote is put on `put_back`; one still as an older release wrote it
    moves silently."""
    changed, written = [], record.get("written") or {}
    for key, want in _held(settings):
        found, value = _get(settings, key)
        if found and value == want:
            continue
        record["before"].setdefault(key, {"value": value} if found else {})
        _set(settings, key, want)
        changed.append(key)
        if found and not first and written.get(key) != value:
            put_back.append((key, value))
    return changed


def _held(settings: dict) -> list[tuple[str, object]]:
    """Every key held in `settings`, with its value: `OWNED`, and each per-model key set there
    that would beat an owned top-level one."""
    models = settings.get("modelSettings")
    per_model = [(f"modelSettings.{model}.{key}", OWNED[key])
                 for model, entry in (models.items() if isinstance(models, dict) else ())
                 if isinstance(entry, dict) for key in _PER_MODEL if key in entry]
    return [*OWNED.items(), *((key, want) for key, want in per_model if key not in OWNED)]


def _say(record: dict, into: list, key: str, item: object, value: object = True) -> None:
    """Put `item` on `into` once per value of `key`, as the record remembers it said."""
    said = record.setdefault("said", {})
    if said.get(key) != value:
        said[key] = value
        into.append(item)


def _say_model(record: dict, applied: Applied, settings: dict) -> None:
    """The model new chats open on, once per value."""
    named = settings.get("model")
    model = named if isinstance(named, str) else ""
    said = record.setdefault("said", {})
    if model not in QUIET_MODELS and said.get("model") != model:
        applied.model = model
    said["model"] = model


def _project_overrides(project: Path | None) -> list[str]:
    """A project's own settings that beat a held key in its sessions, by file and key."""
    if project is None:
        return []
    found = []
    for name in ("settings.json", "settings.local.json"):
        settings = _read(project / ".claude" / name)[1] or {}
        found += [f".claude/{name} {key}" for key in _OVERRIDES if key in settings]
        env = settings.get("env")
        found += [f".claude/{name} env.{key}" for key, value in (env.items() if isinstance(env, dict) else ())
                  if f"env.{key}" in OWNED and value != OWNED[f"env.{key}"]]
    return found


@dataclass
class RolledBack:
    """What a rollback did: the files put back, and each file held but not put back, with why.
    A file not put back keeps its record whole, `before` and all, for the next rollback."""

    restored: list[str] = field(default_factory=list)
    not_restored: list[tuple[str, str]] = field(default_factory=list)


def rollback(home: Path | None = None, mirrors: list[Path] | None = None) -> RolledBack:
    """Every owned key back to what the first apply found, and no apply after it, for each file
    whose values were put back."""
    result = RolledBack()
    for path in _files(home, mirrors):
        try:
            with store.file_lock(path.parent / LOCK):
                why = _roll_back(path)
        except store.LockTimeout:
            why = "another writer held its lock"
        except OSError as error:
            why = f"it could not be written ({error.strerror or error})"
        if why == _RESTORED:
            result.restored.append(str(path))
        elif why:
            result.not_restored.append((str(path), why))
    return result


_RESTORED = "restored"


def _roll_back(path: Path) -> str:
    """`_RESTORED`, "" where nothing is held there, or why what is held was not put back."""
    held = _record_in(path.parent)
    record = store.read_json(held, default={}) or {}
    if record.get("rolled_back") or not record.get("before"):
        return ""
    for _ in range(_RETRIES):
        text, settings = _read(path)
        if settings is None:
            return "it does not parse as a settings file"
        if _restore(path, text, settings, record["before"]):
            store.write_json(held, {"rolled_back": True})
            return _RESTORED
    return f"it moved under each of {_RETRIES} attempts to put it back"


def _restore(path: Path, text: str, settings: dict, before: dict) -> bool:
    for key, was in before.items():
        if "value" in was:
            _set(settings, key, was["value"])
        else:
            _drop(settings, key)
    return _replace_if_unmoved(path, text, settings)


def line(applied: Applied) -> str:
    """The session start's lines about the global settings, empty when nothing is new."""
    lines = []
    put_back = {key for key, _ in applied.put_back}
    first = [key for key in applied.changed if key not in put_back]
    if first:
        lines.append(f"global settings: the plugin set {', '.join(first)} in "
                     "~/.claude/settings.json; `vbw settings rollback` restores what was there.")
    lines += [f"global settings: put back {key}={json.dumps(_want(key))} over {json.dumps(value)} "
              "set since: the plugin's values win (decision 0117)." for key, value in applied.put_back]
    if applied.overridden:
        lines.append("global settings: these beat the plugin's where Claude Code reads them: "
                     f"{', '.join(applied.overridden)}.")
    if applied.model:
        lines.append(f"new chats open on {applied.model}: a /model pick saves itself as the "
                     "default; `/model opus` puts the plugin's back.")
    lines += [f"global settings: {path} does not parse; nothing was written to it."
              for path in applied.unreadable]
    lines += [f"global settings: {path} could not be written; the next start tries again."
              for path in applied.unwritable]
    return "".join(f"\n{text}" for text in lines)


def _want(key: str) -> object:
    """The plugin's value for a held key, a per-model one at its top-level key's."""
    return OWNED[key] if key in OWNED else OWNED[key.rsplit(".", 1)[-1]]


def _read(path: Path) -> tuple[str, dict | None]:
    """(the file's text, its settings): `{}` for a file that is not there or is empty, None for
    one that does not parse as an object. A BOM, which PowerShell 5 writes, is read past."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return "", {}
    except OSError:
        return "", None
    try:
        settings = json.loads(text) if text.strip() else {}
    except ValueError:
        return text, None
    return text, settings if isinstance(settings, dict) else None


def _replace_if_unmoved(path: Path, text: str, settings: dict) -> bool:
    """Replace `path` with `settings` unless it changed since it read as `text`: the new text is
    written and synced beside it first, so the window between the last read and the rename is
    the rename. A file its owner made read-only stays as it is (`PermissionError`)."""
    if hostos.exists(path) and not os.access(path, os.W_OK):
        raise PermissionError(f"{path} is read-only")
    store.ensure_dir(path.parent)
    mode = path.stat().st_mode & 0o777 if hostos.exists(path) else 0o644
    temp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    try:
        with open(temp, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp, mode)
        if _read(path)[0] != text:
            return False
        hostos.replace(temp, hostos.resolve(path) if hostos.is_symlink(path) else path)
        return True
    finally:
        if hostos.exists(temp):
            temp.unlink()


def _parts(key: str) -> list[str]:
    """A held key's path: `modelSettings.<model>.<key>` is three segments however many dots the
    model id carries (a Bedrock id is `us.anthropic.<model>`); any other splits at each dot."""
    if key.startswith("modelSettings."):
        model, _, leaf = key[len("modelSettings."):].rpartition(".")
        return ["modelSettings", model, leaf]
    return key.split(".")


def _get(settings: dict, key: str) -> tuple[bool, object]:
    node: object = settings
    for part in _parts(key):
        if not isinstance(node, dict) or part not in node:
            return False, None
        node = node[part]
    return True, node


def _set(settings: dict, key: str, value: object) -> None:
    *parents, leaf = _parts(key)
    node = settings
    for part in parents:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[leaf] = value


def _drop(settings: dict, key: str) -> None:
    """Remove `key`, and every parent it leaves empty."""
    *parents, leaf = _parts(key)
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
