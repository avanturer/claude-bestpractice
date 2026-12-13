"""The plugin goes into Codex, and stays there, with no click (card 0285, decision 0206 D3, D4).

Codex installs a plugin from a marketplace and runs its hooks only once they are trusted; it reads
agent roles only from `<CODEX_HOME>/agents/*.toml`, and its approval settings only from
`config.toml`. `sync` does each of those, in this order, as the founder would by hand:

  codex plugin marketplace add <the source this copy came from>   (already added: no change)
  codex plugin add bestpractice@claude-bestpractice --json
  the agent TOMLs of `plugin/codex/agents` into `<CODEX_HOME>/agents`, a file there replaced
    or removed only when its first line is our managed marker: a role of the founder's own is his;
  the owned config keys (`OWNED`) through the app-server's `config/batchWrite`;
  `codextrust.trust`: our hooks at their current hash, and each repository as a project.

The owned keys are held as `globalsettings` holds Claude Code's: the first apply writes them and
keeps what was there; afterwards a value somebody set since is kept and said once, a key removed is
put back; `remove` puts back what the first apply found, and nothing is applied again until an
explicit `install`. Every other key of `config.toml` (model, effort, context window,
features.code_mode, windows.sandbox, notify, ...) is never read for writing and never written. The
record lives beside `config.toml` (`HELD`), with the state of the last run (`STATE`).

Triggers: `install.sh` and `install.ps1` run `claude-bp codex install` where codex is found; a
session start of either host calls `start`, which runs `sync` in a process nobody waits on, at
most once per plugin version (a failed run again after `RETRY`), only from a copy a CLI installed,
never after `remove`. `claude-bp codex install|remove|status`.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from . import MARKETPLACE, PLUGIN, __version__, codextrust, hostos, store, upgrade
from .defects import REPORT_REPO

CALL_TIMEOUT = codextrust.CALL_TIMEOUT
PLUGIN_ID = f"{PLUGIN}@{MARKETPLACE}"
# The keys this plugin holds in Codex's config.toml (D4): the OS sandbox stays on, an escalation
# goes to Codex's own reviewer and to the PermissionRequest hook, never to the founder.
OWNED: dict[str, str] = {
    "approval_policy": "on-request",
    "approvals_reviewer": "auto_review",
    "sandbox_mode": "workspace-write",
}
MARKER = f"# managed by {PLUGIN} "
HELD = "claude-bestpractice-held.json"
STATE = "claude-bestpractice-install.json"
NO_CODEX_INSTALL = "CLAUDE_BESTPRACTICE_NO_CODEX_INSTALL"
RETRY = 6 * 3600
AGENTS = Path(__file__).resolve().parents[2] / "codex" / "agents"


def codex_home(home: Path | None = None) -> Path:
    """`CODEX_HOME` where set, else `~/.codex` (C:\\Users\\<name>\\.codex on Windows)."""
    named = os.environ.get("CODEX_HOME")
    return Path(named) if named else (home or Path.home()) / ".codex"


def source(home: Path | None = None) -> str:
    """The marketplace source this copy came from: the checkout it runs from, else what Claude
    Code added it from, else the plugin's repository on GitHub."""
    root = Path(__file__).resolve().parents[3]
    if hostos.is_file(root / ".agents" / "plugins" / "marketplace.json"):
        return str(root)
    known = store.read_json((home or Path.home()) / ".claude" / "plugins" / "known_marketplaces.json",
                            default={})
    entry = known.get(MARKETPLACE) if isinstance(known, dict) else None
    named = entry.get("source") if isinstance(entry, dict) else None
    if isinstance(named, dict):
        for key in ("repo", "path", "url"):
            if isinstance(named.get(key), str) and named[key]:
                return named[key]
    return REPORT_REPO


def sync(repos: list[Path], origin: str | None = None, codex: str | None = None,
         home: Path | None = None, timeout: float = CALL_TIMEOUT, explicit: bool = False) -> dict:
    """Install, update and trust the plugin in Codex. `explicit`: the founder asked, so a past
    `remove` no longer stops the owned keys. Returns {"codex", "ok", "steps", "said"}."""
    codex = codex or codextrust.find(home)
    if not codex:
        return {"codex": None, "ok": False, "steps": [],
                "said": ["codex: no codex on PATH (nor the app's CODEX_CLI_PATH); nothing installed"]}
    steps = [_cli(codex, ["plugin", "marketplace", "add", origin or source(home), "--json"], timeout),
             _cli(codex, ["plugin", "add", PLUGIN_ID, "--json"], timeout)]
    said = [f"codex: {step['call']} -> {'ok' if step['exit'] == 0 else step['said'] or step['exit']}"
            for step in steps]
    said.append(_agents_line(copy_agents(home)))
    held = hold(repos, codex, home, timeout, explicit)
    said += held["said"]
    trusted = codextrust.trust(repos, codex, timeout, home)
    said.append(trusted["said"])
    ok = steps[1]["exit"] == 0 and held["ok"] and trusted["ok"]
    return {"codex": codex, "ok": ok, "steps": steps, "said": said}


def _cli(codex: str, argv: list[str], timeout: float) -> dict:
    """One codex CLI call made, and what it answered."""
    try:
        proc = subprocess.run([codex, *argv], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, check=False,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        said, code = (proc.stdout + proc.stderr).strip(), proc.returncode
    except (OSError, subprocess.TimeoutExpired) as exc:
        said, code = str(exc), -1
    return {"call": " ".join(argv[:3]), "exit": code, "said": said[-400:], "out": said}


# ------------------------------------------------------------------------------------ agents

def _ours(path: Path) -> bool:
    """Whether the file's first line is this plugin's managed marker."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.readline().startswith(MARKER)
    except OSError:
        return False


def copy_agents(home: Path | None = None) -> dict[str, list[str]]:
    """Each shipped role into `<CODEX_HOME>/agents`: written where the file is missing or ours,
    kept where it is somebody else's; a role of ours no longer shipped goes."""
    target = codex_home(home) / "agents"
    shipped = {path.name: path for path in sorted(AGENTS.glob("*.toml"))}
    done: dict[str, list[str]] = {"written": [], "kept": [], "removed": []}
    for name, path in shipped.items():
        there = target / name
        if hostos.exists(there) and not _ours(there):
            done["kept"].append(name)
            continue
        text = path.read_text(encoding="utf-8")
        with contextlib.suppress(OSError):
            if there.read_text(encoding="utf-8") == text:
                continue
        store.atomic_write(there, text, mode=0o644)
        done["written"].append(name)
    done["removed"] = remove_agents(home, keep=frozenset(shipped))
    return done


def remove_agents(home: Path | None = None, keep: frozenset[str] = frozenset()) -> list[str]:
    """Every role file of ours but those named in `keep`; somebody else's stays."""
    target = codex_home(home) / "agents"
    found = sorted(target.glob("*.toml")) if hostos.is_dir(target) else []
    gone = [there for there in found if there.name not in keep and _ours(there)]
    for there in gone:
        there.unlink()
    return [there.name for there in gone]


def _agents_line(done: dict[str, list[str]]) -> str:
    parts = [f"{what} {', '.join(names)}" for what, names in done.items() if names]
    kept = " (kept: not ours, no managed marker)" if done.get("kept") else ""
    return f"codex agents: {'; '.join(parts) or 'up to date'}{kept}"


# ------------------------------------------------------------------------------- config keys

def _quoted(segment: str) -> str:
    """One keyPath segment as the app-server parses it: quoted, `\\` and `"` escaped."""
    return '"' + segment.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _user_layer(answer: object) -> dict:
    """The user layer's own config (`<CODEX_HOME>/config.toml`) from a config/read answer."""
    layers = answer.get("layers") if isinstance(answer, dict) else None
    for layer in layers if isinstance(layers, list) else []:
        name = layer.get("name") if isinstance(layer, dict) else None
        if isinstance(name, dict) and name.get("type") == "user" and not name.get("profile"):
            config = layer.get("config")
            return config if isinstance(config, dict) else {}
    return {}


def _held_path(home: Path | None) -> Path:
    return codex_home(home) / HELD


def hold(repos: list[Path], codex: str, home: Path | None = None, timeout: float = CALL_TIMEOUT,
         explicit: bool = False) -> dict:
    """Write the owned keys where they are due, and note each project not yet trusted, which
    `remove` takes back. Returns {"ok", "written", "kept", "said"}."""
    path = _held_path(home)
    done: dict = {"ok": False, "written": [], "kept": [], "said": []}
    try:
        with store.file_lock(path.with_suffix(".lock")):
            record = store.read_json(path, default={}) or {}
            if record.get("rolled_back"):
                if not explicit:
                    return {**done, "ok": True, "said": ["codex settings: removed by `claude-bp codex "
                                                         "remove`; not applied again"]}
                record = {}
            with _opened(codex, timeout) as server:
                user = _user_layer(server.call("config/read", {"includeLayers": True}))
                due = _due(user, record, done)
                _note_projects(user, repos, record)
                record["pending"] = record.get("pending", True)
                store.write_json(path, record)
                if due:
                    server.call("config/batchWrite", {"edits": [
                        {"keyPath": key, "value": value, "mergeStrategy": "replace"}
                        for key, value in due.items()]})
            record["pending"], record["written"] = False, dict(OWNED)
            store.write_json(path, record)
    except (OSError, store.LockTimeout, codextrust.NoAnswer) as exc:
        return {**done, "said": [f"codex settings: not applied ({exc}); the next run tries again"]}
    return {**done, "ok": True, "written": list(due), "said": _held_said(due, done["kept"], home)}


def _held_said(due: dict[str, str], kept: list[tuple[str, object]], home: Path | None) -> list[str]:
    said = [f"codex settings: set {', '.join(f'{k}={json.dumps(v)}' for k, v in due.items())} in "
            f"{codex_home(home) / 'config.toml'}; `claude-bp codex remove` restores what was there"] \
        if due else []
    return said + [f"codex settings: kept {key}={json.dumps(value)}, set since the plugin wrote "
                   f"{json.dumps(OWNED[key])}" for key, value in kept]


def _due(user: dict, record: dict, done: dict) -> dict[str, str]:
    """The owned keys to write now, what each held before kept in `record["before"]`; a value
    somebody set since the plugin wrote is put on `done["kept"]` once per value."""
    first = record.get("pending", True)
    before = record.setdefault("before", {})
    written = record.get("written") or {}
    said = record.setdefault("said", {})
    due = {}
    for key, want in OWNED.items():
        found, value = key in user, user.get(key)
        if found and value == want:
            continue
        if first or not found or written.get(key) == value:
            before.setdefault(key, {"value": value} if found else {})
            due[key] = want
        elif said.get(key) != value:
            said[key] = value
            done["kept"].append((key, value))
    return due


def _note_projects(user: dict, repos: list[Path], record: dict) -> None:
    """Each repository Codex did not trust before this plugin did, for `remove` to take back."""
    projects = user.get("projects") if isinstance(user.get("projects"), dict) else {}
    noted = record.setdefault("projects", [])
    for key in (codextrust.project_key(repo) for repo in repos):
        entry = projects.get(key)
        trusted = isinstance(entry, dict) and entry.get("trust_level") == "trusted"
        if not trusted and key not in noted:
            noted.append(key)


@contextlib.contextmanager
def _opened(codex: str, timeout: float):
    """An app-server, initialized, closed after use."""
    try:
        server = codextrust._Server(codex, timeout)  # noqa: SLF001 - the one client of codex app-server
    except OSError as exc:
        raise codextrust.NoAnswer(f"could not start {codex} app-server ({exc})") from exc
    try:
        server.call("initialize", {"clientInfo": {"name": PLUGIN, "title": PLUGIN, "version": __version__},
                                   "capabilities": {"experimentalApi": True}})
        server.notify("initialized")
        yield server
    finally:
        server.close()


def _release(codex: str, home: Path | None, timeout: float) -> list[str]:
    """The owned keys back to what the first apply found, our hooks' trust and the projects this
    plugin trusted taken out; after it nothing is applied until an explicit install."""
    path = _held_path(home)
    try:
        with store.file_lock(path.with_suffix(".lock")):
            record = store.read_json(path, default={}) or {}
            with _opened(codex, timeout) as server:
                edits = _release_edits(record, _user_layer(server.call("config/read", {"includeLayers": True})))
                if edits:
                    server.call("config/batchWrite", {"edits": edits})
            store.write_json(path, {"rolled_back": True})
    except (OSError, store.LockTimeout, codextrust.NoAnswer) as exc:
        return [f"codex settings: not restored ({exc}); what was held is kept for the next remove"]
    return [f"codex settings: restored {', '.join(record.get('before') or {}) or 'nothing held'}; "
            f"{len(record.get('projects') or [])} project trust(s) and our hooks' trust taken out"]


def _release_edits(record: dict, user: dict) -> list[dict]:
    """The writes that undo what `record` holds: each owned key back to what was there (null
    removes it), each trust of our hooks and each project this plugin trusted taken out."""
    hooks = user.get("hooks") if isinstance(user.get("hooks"), dict) else {}
    state = hooks.get("state") if isinstance(hooks.get("state"), dict) else {}
    back = {key: was.get("value") for key, was in (record.get("before") or {}).items()}
    back.update({f"hooks.state.{_quoted(key)}": None for key in state if key.startswith(codextrust.OURS)})
    back.update({f"projects.{_quoted(key)}": None for key in record.get("projects") or []})
    return [{"keyPath": key, "value": value, "mergeStrategy": "replace"} for key, value in back.items()]


def remove(codex: str | None = None, home: Path | None = None, timeout: float = CALL_TIMEOUT) -> dict:
    """Undo `sync`: settings, trust, the plugin, the marketplace, our agent roles; and keep a
    session start from installing it again."""
    _record(home, removed=True)
    gone = remove_agents(home)
    said = [f"codex agents: removed {', '.join(gone) or 'none of ours'}"]
    codex = codex or codextrust.find(home)
    if not codex:
        return {"codex": None, "ok": False, "said": [*said, "codex: no codex found; settings, trust "
                                                           "and the plugin left as they are"]}
    said += _release(codex, home, timeout)
    for argv in (["plugin", "remove", PLUGIN_ID, "--json"],
                 ["plugin", "marketplace", "remove", MARKETPLACE, "--json"]):
        step = _cli(codex, argv, timeout)
        said.append(f"codex: {step['call']} -> {'ok' if step['exit'] == 0 else step['said'] or step['exit']}")
    return {"codex": codex, "ok": not any("not restored" in line for line in said), "said": said}


# --------------------------------------------------------------------------- runs and state

def _state_path(home: Path | None) -> Path:
    return codex_home(home) / STATE


def _record(home: Path | None, **fields: object) -> dict:
    path = _state_path(home)
    with store.file_lock(path.with_suffix(".lock")):
        state = store.read_json(path, default={})
        state = {**(state if isinstance(state, dict) else {}), **fields}
        store.write_json(path, state)
    return state


def due(home: Path | None = None, now: float | None = None, version: str = __version__) -> bool:
    """Whether a run may start now, claimed under the lock when it may: once per version, a
    failed one again after `RETRY`, none after `remove`."""
    path = _state_path(home)
    store.ensure_dir(path.parent)
    with store.file_lock(path.with_suffix(".lock")):
        state = store.read_json(path, default={})
        state = state if isinstance(state, dict) else {}
        moment = time.time() if now is None else now
        if state.get("removed"):
            return False
        if state.get("version") == version and (
                state.get("ok") or moment - float(state.get("started_at") or 0) < RETRY):
            return False
        store.write_json(path, {**state, "version": version, "started_at": moment, "ok": False})
    return True


def start(repos: list[Path], home: Path | None = None) -> None:
    """At a session start: set off `run` in a process nobody waits on, where codex is on this
    machine and a run is due. Only from a copy a CLI installed: from a checkout it would install
    the founder's work in progress."""
    if not upgrade.installed_copy() or os.environ.get(NO_CODEX_INSTALL) == "1" \
            or not codextrust.find(home) or not due(home):
        return
    library = Path(__file__).resolve().parent.parent
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; "
            "from claude_bestpractice import codexinstall; "
            "codexinstall.run([Path(p) for p in sys.argv[2:]])")
    flags = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
             | getattr(subprocess, "CREATE_NO_WINDOW", 0)) if hostos.windows() else 0
    with contextlib.suppress(OSError, ValueError):
        subprocess.Popen([sys.executable, "-c", code, str(library), *map(str, repos)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, creationflags=flags)


def run(repos: list[Path], home: Path | None = None, origin: str | None = None,
        explicit: bool = False) -> dict:
    """`sync`, and its outcome kept for `status` and told once at a later start."""
    done = sync(repos, origin=origin, home=home, explicit=explicit)
    fields: dict = {"version": __version__, "ok": done["ok"], "finished_at": time.time(),
                    "said": done["said"], "told": False}
    if explicit:
        fields["removed"] = False
    with contextlib.suppress(OSError, store.LockTimeout):
        _record(home, **fields)
    return done


def line(home: Path | None = None) -> str:
    """What the last run did, once, for the session start's housekeeping; empty when told."""
    path = _state_path(home)
    if not hostos.is_file(path):
        return ""
    with store.file_lock(path.with_suffix(".lock")):
        state = store.read_json(path, default={})
        if not isinstance(state, dict) or state.get("told", True):
            return ""
        store.write_json(path, {**state, "told": True})
    return "".join(f"\n{text}" for text in state.get("said") or [] if isinstance(text, str))


def status(codex: str | None = None, home: Path | None = None, timeout: float = CALL_TIMEOUT) -> list[str]:
    """What is installed in Codex: the CLI, the plugin, our agent roles, the held keys, the last run."""
    codex = codex or codextrust.find(home)
    lines = [f"codex: {codex or 'not found (no codex on PATH, nor the app CODEX_CLI_PATH)'}"]
    if codex:
        lines.append(_plugin_line(_cli(codex, ["plugin", "list", "--json"], timeout)))
    target = codex_home(home) / "agents"
    ours = [path.stem for path in sorted(target.glob("*.toml")) if _ours(path)] if hostos.is_dir(target) else []
    lines.append(f"agents in {target}: {', '.join(ours) or 'none of ours'}")
    lines.append(_settings_line(store.read_json(_held_path(home), default={}) or {}))
    return lines + _last_run(store.read_json(_state_path(home), default={}) or {})


def _settings_line(record: dict) -> str:
    if record.get("rolled_back"):
        return "settings: removed; not applied until `claude-bp codex install`"
    if not record.get("written"):
        return "settings: none applied yet"
    held = ", ".join(f"{k}={json.dumps(v)}" for k, v in record["written"].items())
    kept = ", ".join(f"{k}={json.dumps(v)}" for k, v in (record.get("said") or {}).items())
    return f"settings held: {held}" + (f"; kept as set since: {kept}" if kept else "")


def _last_run(state: dict) -> list[str]:
    if state.get("removed"):
        return ["last: removed; a session start installs nothing until `claude-bp codex install`"]
    if not state.get("finished_at"):
        return ["last run: none yet"]
    return [f"last run: version {state.get('version')}, {'ok' if state.get('ok') else 'not ok'}",
            *(f"  {text}" for text in state.get("said") or [])]


def _plugin_line(listed: dict) -> str:
    if listed["exit"] != 0:
        return f"plugin: codex plugin list failed ({listed['said'] or listed['exit']})"
    try:
        entries = json.loads(listed["out"]).get("installed") or []
    except (ValueError, AttributeError):
        entries = []
    hit = next((e for e in entries if isinstance(e, dict) and e.get("pluginId") == PLUGIN_ID), None)
    if hit is None:
        return f"plugin: {PLUGIN_ID} not installed"
    return f"plugin: {PLUGIN_ID} {hit.get('version') or '?'} installed, " \
           f"{'enabled' if hit.get('enabled') else 'disabled'}"
