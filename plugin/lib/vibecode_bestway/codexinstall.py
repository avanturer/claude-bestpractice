"""The plugin goes into Codex, and stays there, with no click.

`sync` does, in this order, what the founder would by hand:

  codex plugin marketplace add <the source this copy came from>   (none named and Codex holds it: kept)
  codex plugin marketplace upgrade vibecode-bestway --json      (the self-update's run only)
  codex plugin add vibecode-bestway@vibecode-bestway --json
  release any unchanged access or compaction overrides from earlier installations;
  every handler of `plugin/hooks/codex.json` into `<CODEX_HOME>/hooks.json`, its command calling
    the launcher `codex-gate` in the plugin's data directory; the founder's entries stay put;
  `codextrust.trust`: those hooks at their current hash, and each repository as a project;
  the agent TOMLs of `plugin/codex/agents` into `<CODEX_HOME>/agents`, a file there replaced
    or removed only when its first line is our managed marker: a role of the founder's own is his.

The gates are user hooks, and the manifest registers none: Codex trusts a plugin's hooks by the
hash of the whole plugin directory, so an update left every open chat refusing every call; a user
hook is trusted by its declaration, which an update never changes, and the launcher runs the
gate of whichever version Codex loads.

Access and compaction belong to the user. An earlier release's saved overrides can be undone
once, on upgrade or removal. After `remove` nothing is applied until an explicit `install`.

Triggers: `install.sh` / `install.ps1` run `vbw codex install`; a session start of either
host calls `start`, which runs `sync` in a process nobody waits on, at most once per plugin version
(a failed run again at the next start, one still running or killed after `RETRY`), only from a copy
a CLI installed, never after `remove`. The self-update calls `update` to refresh an enabled install,
leaving its stable hook declarations and project permissions in place.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from . import MARKETPLACE, PLUGIN, __version__, codextrust, formerly, hostos, manifests, selfupdate, store, upgrade
from .defects import REPORT_REPO

CALL_TIMEOUT = codextrust.CALL_TIMEOUT
PLUGIN_ID = f"{PLUGIN}@{MARKETPLACE}"
# Historical write signatures, used only to identify overrides that can be undone.
_OLD_ACCESS = {
    "approval_policy": "on-request",
    "approvals_reviewer": "auto_review",
    "sandbox_mode": "workspace-write",
}
_OLD_LIMIT = "model_auto_compact_token_limit"
_LARGE_CONTEXT = {"model_context_window": 1_000_000, _OLD_LIMIT: 600_000}
_OLD_SETTINGS = {**_OLD_ACCESS, _OLD_LIMIT: 400_000}
# Only choices different from the corresponding override could have been replaced.
_PRIOR_CHOICES = {
    "approval_policy": ("never", "untrusted", "on-failure"),
    "approvals_reviewer": ("user",),
    "sandbox_mode": ("read-only", "danger-full-access"),
}
MARKER = f"# managed by {PLUGIN} "
HELD = "vibecode-bestway-held.json"
STATE = "vibecode-bestway-install.json"
# A pending notification from an earlier release can still reach the next session.
PUT_BACK = "codex settings: put "
_SKIPPED_POLICY = ('codex settings: Codex no longer accepts approval_policy="untrusted". '
                   'The current access settings were left unchanged.')
NO_CODEX_INSTALL = "VIBECODE_BESTWAY_NO_CODEX_INSTALL"
RETRY = 6 * 3600
AGENTS = Path(__file__).resolve().parents[2] / "codex" / "agents"
TEMPLATE = Path(__file__).resolve().parents[2] / "hooks" / "codex.json"
LAUNCHERS = tuple(Path(__file__).resolve().parents[2] / "codex" / name
                  for name in (codextrust.LAUNCHER, f"{codextrust.LAUNCHER}.cmd"))
_TEMPLATE_GATE = re.compile(r'^"\$\{CLAUDE_PLUGIN_ROOT\}/bin/(?P<gate>[a-z][a-z-]*)" --host=codex$')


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
         home: Path | None = None, timeout: float = CALL_TIMEOUT, explicit: bool = False,
         upgrade: bool = False, reconcile: bool = False) -> dict:
    """Install, update and trust the plugin in Codex. `explicit`: the founder asked to reinstall
    after a past `remove`. `upgrade`: the self-update's run, which fetches the
    marketplace again first (a marketplace added from a local path answers that it is not a Git one,
    and is read where it lies). The trust runs whatever a step before it answered, so no run leaves
    an installed version untrusted. With no `origin` named, a marketplace Codex already holds keeps
    its source: the copy that runs may be Codex's cache, which knows no source, and naming it broke the install. Returns
    {"codex", "ok", "steps", "hooks": keys trusted now, "said"}."""
    codex = codex or codextrust.find(home)
    if not codex:
        return {"codex": None, "ok": False, "steps": [], "hooks": [],
                "said": ["codex: no codex on PATH (nor the app's CODEX_CLI_PATH); nothing installed"]}
    # Read before `plugin add`: the copy this runs from may be Codex's cache, which it replaces.
    shipped = _shipped()
    steps = [] if reconcile else _added(codex, origin, home, timeout, upgrade)
    said = [f"codex: {step['call']} -> {'ok' if step['exit'] == 0 else step['said'] or step['exit']}"
            for step in steps]
    install = not (reconcile or upgrade)
    added = _steps_ok(steps)
    held = hold(repos if install else [], codex, home, timeout, explicit, added=added)
    said += held["said"]
    wired_ok, wired_said = write_user_hooks(home, shipped)
    said.append(wired_said)
    trusted = codextrust.trust(repos, codex, timeout, home, trust_projects=install)
    said += _trust_said(trusted)
    agents_ok, agents_said = _agents(home)
    said.append(agents_said)
    ok = all((added, held["ok"], wired_ok, trusted["ok"], agents_ok))
    return {"codex": codex, "ok": ok, "steps": steps, "hooks": trusted["hooks"], "put_back": held["put_back"],
            "said": said}


def _trust_said(trusted: dict) -> list[str]:
    """The trust's line, and where it failed what that leaves: Codex skipping every hook of ours."""
    return [trusted["said"]] + ([] if trusted["ok"] else [
        "codex: the plugin's hooks are not trusted, so Codex skips them; the next session start "
        "tries again (`vbw codex install` does it now)"])


# ------------------------------------------------------------------------------- user hooks

def data_dir(home: Path | None = None) -> Path:
    """The plugin's data directory in Codex, which Codex's uninstall of the plugin leaves."""
    return codex_home(home) / codextrust.LAUNCHER_DIR


def launcher(home: Path | None = None) -> Path:
    return data_dir(home) / codextrust.LAUNCHER


def _shipped() -> tuple[dict, dict[str, bytes]] | str:
    """The hooks template and the launcher files of this copy, or why they could not be read."""
    try:
        template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        launchers = {path.name: path.read_bytes() for path in LAUNCHERS}
        # Finder's PATH can select an older Python than the one the user installed with.
        if sys.platform == "darwin":
            python = os.fsencode(sys.executable)
            if not python.startswith(b"/") or len(python) > 250 or re.search(rb"\s", python):
                return "install with a stable absolute Python path without whitespace on macOS"
            name = codextrust.LAUNCHER
            launchers[name] = b"#!" + python + b"\n" + launchers[name].partition(b"\n")[2]
        return template, launchers
    except (OSError, ValueError) as exc:
        return f"{type(exc).__name__}: {exc}"


def user_hooks(template: dict, path: Path) -> dict[str, list[dict]]:
    """Each group of the template, by event, every handler's commands calling the launcher at `path`."""
    out: dict[str, list[dict]] = {}
    for event, groups in template["hooks"].items():
        for group in groups:
            handlers = []
            for handler in group["hooks"]:
                gate = _TEMPLATE_GATE.match(handler["command"])["gate"]
                handlers.append({**handler, "command": f'"{path}" {gate} --host=codex',
                                 "commandWindows": f'& "{path}.cmd" {gate} --host=codex'})
            out.setdefault(event, []).append({**group, "hooks": handlers})
    return out


def _ours_group(group: object) -> bool:
    """A group whose every handler runs a gate through our launcher."""
    handlers = group.get("hooks") if isinstance(group, dict) else None
    return isinstance(handlers, list) and bool(handlers) and all(
        isinstance(handler, dict) and codextrust.launched(handler.get("command")) for handler in handlers)


def _placed(data: dict, want: dict[str, list[dict]]) -> bool:
    """`data`'s hooks with our groups replaced, in their places, by `want`'s: one left over
    dropped, one more added after the founder's; an event only ours had and no longer has goes.
    Whether anything changed."""
    hooks = data.setdefault("hooks", {})
    changed = False
    for event in [*want, *(name for name in list(hooks) if name not in want)]:
        groups = hooks.get(event, [])
        if not isinstance(groups, list):
            continue
        left, placed = list(want.get(event, [])), []
        for group in groups:
            if not _ours_group(group):
                placed.append(group)
            elif left:
                placed.append(left.pop(0))
        placed += left
        if placed == groups:
            continue
        changed = True
        if placed:
            hooks[event] = placed
        else:
            del hooks[event]
    return changed


def read_hooks_file(home: Path | None = None) -> tuple[Path, dict | None, str]:
    """hooks.json, what it holds (empty where missing), and why it cannot be written to (None)."""
    path = codex_home(home) / "hooks.json"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return path, {}, ""
    except (OSError, UnicodeDecodeError) as exc:
        return path, None, f"unreadable ({exc})"
    try:
        data = json.loads(text)
    except ValueError as exc:
        return path, None, f"not JSON ({exc})"
    if not isinstance(data, dict) or not isinstance(data.get("hooks", {}), dict):
        return path, None, "not a hooks file (no `hooks` object)"
    return path, data, ""


def write_user_hooks(home: Path | None, shipped: tuple[dict, dict[str, bytes]] | str) -> tuple[bool, str]:
    """The launcher copied and every gate of the template in hooks.json, the founder's entries left
    as they are; a hooks.json that does not parse is left byte for byte, and said."""
    if isinstance(shipped, str):
        return False, f"codex hooks.json: this copy's template or launcher unreadable ({shipped}); not written"
    template, launchers = shipped
    path, data, why = read_hooks_file(home)
    if data is None:
        return False, f"codex hooks.json: {path} {why}; left as it is, so no gate runs in Codex until it parses"
    try:
        _write_launchers(home, launchers)
        if not _placed(data, user_hooks(template, launcher(home))):
            return True, "codex hooks.json: the gates are there, up to date"
        _write_hooks(path, data)
    except OSError as exc:
        return False, f"codex hooks.json: not written ({exc}); the next run tries again"
    return True, f"codex hooks.json: the gates written as user hooks in {path}"


def _write_launchers(home: Path | None, launchers: dict[str, bytes]) -> None:
    for name, content in launchers.items():
        there = data_dir(home) / name
        with contextlib.suppress(OSError):
            if there.read_bytes() == content:
                continue
        store.atomic_write(there, content, mode=0o755)


def _write_hooks(path: Path, data: dict) -> None:
    """hooks.json written as the founder's own file: through a dotfile manager's link, which a
    replace would break, and its words as he wrote them, not as \\uXXXX."""
    store.atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", mode=0o644,
                       follow_symlink=True)


def _our_places(data: dict) -> set[tuple[str, int, int]]:
    """(event label, group, handler) of each handler of ours, as Codex's hook keys end."""
    places = set()
    for event, groups in (data.get("hooks") or {}).items():
        label = re.sub(r"(?<!^)(?=[A-Z])", "_", event).lower()
        for group_index, group in enumerate(groups if isinstance(groups, list) else []):
            handlers = group.get("hooks") if isinstance(group, dict) else None
            for index, handler in enumerate(handlers if isinstance(handlers, list) else []):
                if isinstance(handler, dict) and codextrust.launched(handler.get("command")):
                    places.add((label, group_index, index))
    return places


def _user_keys(path: Path, data: dict, state: dict) -> list[str]:
    """The trust entries of `state` that name a handler of ours in hooks.json at `path`:
    `<path>:<event label>:<group>:<handler>`, the path as Codex printed it, long form or not."""
    places, keys = _our_places(data), []
    for key in state:
        parts = key.rsplit(":", 3)
        if len(parts) == 4 and parts[2].isdigit() and parts[3].isdigit() \
                and (parts[1], int(parts[2]), int(parts[3])) in places \
                and _plain(parts[0]) == _plain(str(path)):
            keys.append(key)
    return keys


def _plain(path: str) -> str:
    """A path as Codex may print it on Windows, `\\\\?\\C:\\...` or `\\\\?\\UNC\\server\\...`, in the form
    the path it is compared with takes."""
    if path.startswith("\\\\?\\UNC\\"):
        path = "\\\\" + path[8:]
    elif path.startswith("\\\\?\\"):
        path = path[4:]
    return os.path.normcase(os.path.abspath(path))


# What Codex answers an upgrade of a marketplace added from a local path (core-plugins manager.rs).
NOT_GIT = "is not configured as a Git marketplace"


def _steps_ok(steps: list[dict]) -> bool:
    """Every CLI call went through, but an upgrade Codex answered is of a marketplace that is not a
    Git one: a Git marketplace whose fetch failed is a failure."""
    return all(step["exit"] == 0 or (step["call"] == "plugin marketplace upgrade" and NOT_GIT in step["out"])
               for step in steps)


def _config(home: Path | None) -> dict:
    try:
        text = (codex_home(home) / "config.toml").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    return manifests.toml(text)


def _updates_off(home: Path | None) -> bool:
    config = _config(home)
    market = _table(config, f"marketplaces.{MARKETPLACE}") or {}
    plugin = _table(config, f"plugins.{PLUGIN_ID}") or {}
    if market.get("ref") or market.get("sha"):
        return True
    # The Python 3.10 TOML reader returns boolean literals as strings.
    return any(value in (False, "false") for value in
               (market.get("auto_update"), plugin.get("auto_update"), plugin.get("enabled")))


def _added(codex: str, origin: str | None, home: Path | None, timeout: float, upgrade: bool) -> list[dict]:
    """The CLI calls that put the plugin into Codex: the marketplace added from `origin`, else from
    `source` unless Codex holds it already, fetched again first on `upgrade`, and the plugin added."""
    if origin is None and not upgrade and MARKETPLACE not in (_table(_config(home), "marketplaces") or {}):
        origin = source(home)
    calls = [*([["plugin", "marketplace", "add", origin, "--json"]] if origin else []),
             *([["plugin", "marketplace", "upgrade", MARKETPLACE, "--json"]] if upgrade else []),
             ["plugin", "add", PLUGIN_ID, "--json"]]
    return [_cli(codex, argv, timeout) for argv in calls]


def _agents(home: Path | None) -> tuple[bool, str]:
    """The roles copied, and the line that says so; a failed copy said, for the next run to redo."""
    try:
        return True, _agents_line(copy_agents(home))
    except OSError as exc:
        return False, f"codex agents: not copied ({exc}); the next run tries again"


def _cli(codex: str, argv: list[str], timeout: float) -> dict:
    """One codex CLI call made, and what it answered."""
    try:
        proc = subprocess.run([codex, *argv], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, check=False,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        stdout, code = proc.stdout, proc.returncode
        said = (stdout + proc.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        stdout, said, code = "", str(exc), -1
    return {"call": " ".join(argv[:3]), "exit": code, "said": said[-400:], "out": said, "stdout": stdout}


# ------------------------------------------------------------------------------------ agents

def _ours(path: Path) -> bool:
    """Whether the file's first line is this plugin's managed marker, or the one 3.x wrote."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.readline().startswith((MARKER, f"{formerly.CODEX_ROLE_MARKER} "))
    except OSError:
        return False


def copy_agents(home: Path | None = None, source: Path | None = None) -> dict[str, list[str]]:
    """Each shipped role into `<CODEX_HOME>/agents`: written where the file is missing or ours,
    kept where it is somebody else's; a role of ours no longer shipped goes, unless this copy ships none."""
    target = codex_home(home) / "agents"
    shipped = {path.name: path for path in sorted((source or AGENTS).glob("*.toml"))}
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
    # A copy that holds no roles (the self-update runs from a cache copy `plugin add` has just
    # replaced) cannot tell a retired role from a current one: it removes nothing.
    done["removed"] = remove_agents(home, keep=frozenset(shipped)) if shipped else []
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


def _held_record(path: Path) -> dict[str, object]:
    found = store.read_json(path, default={})
    return found if isinstance(found, dict) else {}


def _restore_settings(user: dict[str, object], record: dict[str, object]) -> dict[str, object]:
    if record.get("pending") is not False or record.get("rolled_back"):
        return {}
    before, written = record.get("before"), record.get("written")
    if not isinstance(before, dict) or not isinstance(written, dict):
        return {}
    if _OLD_LIMIT in written and type(written[_OLD_LIMIT]) is not int:
        return {}
    return _restore_access(user, before, written) | _restore_limit(user, before, written)


def _restore_access(user: dict[str, object], before: dict[str, object],
                    written: dict[str, object]) -> dict[str, object]:
    """Replaying part of an access choice can undo a restriction the user added.
    Earlier versions listed even unchanged values in `written`. Only changes have a `before` entry."""
    if written not in (_OLD_ACCESS, _OLD_SETTINGS) or not before.keys() <= _OLD_SETTINGS.keys():
        return {}
    if any(user.get(key) != value for key, value in _OLD_ACCESS.items()):
        return {}
    edits: dict[str, object] = {}
    for key in before.keys() & _OLD_ACCESS.keys():
        saved = before[key]
        if not isinstance(saved, dict) or not _saved_access(key, saved):
            return {}
        edits[key] = saved.get("value")
    return edits


def _saved_access(key: str, saved: dict[str, object]) -> bool:
    return not saved or (saved.keys() == {"value"} and saved["value"] in _PRIOR_CHOICES[key])


def _restore_limit(user: dict[str, object], before: dict[str, object],
                   written: dict[str, object]) -> dict[str, object]:
    original, applied = before.get(_OLD_LIMIT), written.get(_OLD_LIMIT)
    # A sync that knows only the access keys can drop the limit from `written` while keeping `before`.
    if written == _OLD_ACCESS:
        applied = _OLD_SETTINGS[_OLD_LIMIT]
    if applied != _OLD_SETTINGS[_OLD_LIMIT] or type(user.get(_OLD_LIMIT)) is not int or user[_OLD_LIMIT] != applied:
        return {}
    if original == {}:
        return {_OLD_LIMIT: None}
    if not isinstance(original, dict) or original.keys() != {"value"}:
        return {}
    limit = original["value"]
    return {_OLD_LIMIT: limit} if type(limit) is int and limit > 0 else {}


def _unsupported_policy(exc: codextrust.NoAnswer) -> bool:
    try:
        error = json.loads(str(exc).partition("refused config/batchWrite: ")[2])
    except ValueError:
        return False
    data = error.get("data") if isinstance(error, dict) else None
    return (isinstance(data, dict) and data.get("config_write_error_code") == "configValidationError"
            and 'approval_policy = "untrusted" is no longer supported' in str(error.get("message")))


def _write_restorations(server: codextrust._Server, edits: dict[str, object]) -> tuple[list[str], list[str]]:
    """A validation refusal rejects the entire batch. Retry only unrelated keys when Codex
    has retired the saved policy. Other failures leave the record available to retry."""
    def write(batch: dict[str, object]) -> None:
        if batch:
            server.call("config/batchWrite", {"edits": [
                {"keyPath": key, "value": value, "mergeStrategy": "replace"}
                for key, value in batch.items()]})

    try:
        write(edits)
    except codextrust.NoAnswer as exc:
        if edits.get("approval_policy") != "untrusted" or not _unsupported_policy(exc):
            raise
        remaining = {key: value for key, value in edits.items() if key not in _OLD_ACCESS}
        write(remaining)
        return list(remaining), [_SKIPPED_POLICY]
    return list(edits), []


def _context_defaults(user: dict, record: dict, edits: dict) -> bool:
    """Check once, including a limit about to be restored from an older install.
    Save intent before batchWrite so a failed write can be retried."""
    if "context_reset" in record:
        return record["context_reset"] is True
    effective = user | edits
    match = all(type(effective.get(k)) is int and effective[k] == v for k, v in _LARGE_CONTEXT.items())
    if match:
        record["context_pending"] = True
        edits.update(dict.fromkeys(_LARGE_CONTEXT))
    return match or (record.get("context_pending") is True and _LARGE_CONTEXT.keys().isdisjoint(user))


def hold(repos: list[Path], codex: str, home: Path | None = None, timeout: float = CALL_TIMEOUT,
         explicit: bool = False, *, added: bool = False) -> dict:
    """Track projects to untrust on removal. Retire a prior install's settings record only
    after the app-server accepts the restoration, so a failed write can be retried."""
    path = _held_path(home)
    done: dict = {"ok": False, "written": [], "put_back": [], "said": []}
    try:
        with store.file_lock(path.with_suffix(".lock")):
            record = _held_record(path)
            if record.get("rolled_back"):
                if not explicit:
                    return {**done, "ok": True, "said": ["codex settings: removed by `vbw codex "
                                                         "remove`; not applied again"]}
                record = {}
            with _opened(codex, timeout) as server:
                user = _user_layer(server.call("config/read", {"includeLayers": True}))
                edits = _restore_settings(user, record)
                context = {k: record[k] for k in ("context_pending", "context_reset") if k in record}
                if added:
                    context = {"context_reset": _context_defaults(user, record, edits)}
                _note_projects(user, repos, record)
                record.setdefault("created", _absent_tables(user))
                store.write_json(path, record)
                written, said = _write_restorations(server, edits)
            store.write_json(path, {"projects": record["projects"], "created": record["created"], **context})
    except (OSError, store.LockTimeout, codextrust.NoAnswer) as exc:
        return {**done, "said": [f"codex settings: not applied ({exc}); the next run tries again"]}
    return {**done, "ok": True, "written": written, "said": said}


def put_back_in(text: str) -> str:
    """Session start surfaces access notices and keeps the remaining installer output private."""
    return "".join(f"\n{said}" for said in text.splitlines() if said.startswith((PUT_BACK, _SKIPPED_POLICY)))


def _note_projects(user: dict, repos: list[Path], record: dict) -> None:
    """Each repository Codex did not trust before this plugin did, for `remove` to take back."""
    projects = user.get("projects") if isinstance(user.get("projects"), dict) else {}
    noted = record.setdefault("projects", [])
    for key in (codextrust.project_key(repo) for repo in repos):
        entry = projects.get(key)
        trusted = isinstance(entry, dict) and entry.get("trust_level") == "trusted"
        if not trusted and key not in noted:
            noted.append(key)


# The tables a sync may add to config.toml, the outer before the inner.
TABLES = ("projects", "hooks", "hooks.state")


def _table(user: dict, name: str) -> dict | None:
    node: object = user
    for part in name.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node if isinstance(node, dict) else None


def _absent_tables(user: dict) -> list[str]:
    """The tables config.toml does not hold before the plugin first writes to it: the ones
    `remove` may drop once they are left empty. A record from before this was kept names none,
    since its tables are there by now: the founder's are never dropped."""
    return [name for name in TABLES if _table(user, name) is None]


def _emptied_tables(user: dict, record: dict, keys: set[str]) -> dict[str, None]:
    """Each table the plugin created (`record["created"]`) that is empty once `keys` (of hooks.state)
    and the projects it trusted are taken out, each with the null that drops it, the inner before
    the outer, as those writes must go."""
    created = record.get("created") or []
    left = {"projects": set(_table(user, "projects") or {}) - set(record.get("projects") or []),
            "hooks.state": set(_table(user, "hooks.state") or {}) - keys}
    gone = "hooks.state" in created and not left["hooks.state"]
    left["hooks"] = set(_table(user, "hooks") or {}) - ({"state"} if gone else set())
    return {name: None for name in reversed(TABLES) if name in created and not left[name]}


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
        server.end()


def _release(codex: str, home: Path | None, timeout: float) -> tuple[bool, list[str]]:
    """Undo outstanding overrides and remove our trust before removing the hooks themselves."""
    path = _held_path(home)
    hooks_path, data, why = read_hooks_file(home)
    try:
        with store.file_lock(path.with_suffix(".lock")):
            record = _held_record(path)
            with _opened(codex, timeout) as server:
                user = _user_layer(server.call("config/read", {"includeLayers": True}))
                edits = _release_edits(record, user, hooks_path, data or {})
                _, notices = _write_restorations(server, edits)
            store.write_json(path, {"rolled_back": True})
    except (OSError, store.LockTimeout, codextrust.NoAnswer) as exc:
        return False, [f"codex settings: not restored ({exc}); what was held is kept for the next remove"]
    said = "codex: project and hook trust added by the plugin removed"
    taken, line = _take_out_user_hooks(hooks_path, data, why)
    return taken, [*notices, said, line]


def _take_out_user_hooks(path: Path, data: dict | None, why: str) -> tuple[bool, str]:
    """Every entry of ours out of hooks.json, every other one left where it is."""
    if data is None:
        return False, f"codex hooks.json: {path} {why}; left as it is, our gates still in it"
    try:
        if _placed(data, {}):
            _write_hooks(path, data)
    except OSError as exc:
        return False, f"codex hooks.json: our gates not taken out ({exc})"
    return True, "codex hooks.json: our gates taken out, every other entry kept"


def _release_edits(record: dict, user: dict, hooks_path: Path, data: dict) -> dict[str, object]:
    """Read hook trust before our entries leave hooks.json because the keys are positional.
    A null replacement removes a setting, trust entry or newly empty table."""
    state = _table(user, "hooks.state") or {}
    ours = {key for key in state if key.startswith(codextrust.OURS)} | set(_user_keys(hooks_path, data, state))
    back = _restore_settings(user, record)
    if (record.get("context_reset") is True or record.get("context_pending") is True) and (
            _LARGE_CONTEXT.keys().isdisjoint(user)):
        back.update(_LARGE_CONTEXT)
    back.update({f"hooks.state.{_quoted(key)}": None for key in sorted(ours)})
    back.update({f"projects.{_quoted(key)}": None for key in record.get("projects") or []})
    back.update(_emptied_tables(user, record, ours))
    return back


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
    released, lines = _release(codex, home, timeout)
    said += lines
    for argv in (["plugin", "remove", PLUGIN_ID, "--json"],
                 ["plugin", "marketplace", "remove", MARKETPLACE, "--json"]):
        step = _cli(codex, argv, timeout)
        said.append(f"codex: {step['call']} -> {'ok' if step['exit'] == 0 else step['said'] or step['exit']}")
    return {"codex": codex, "ok": released, "said": said}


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
    """Whether a run may start now, claimed under the lock when it may: once per version, one that
    ended failed again at once (hooks left untrusted are skipped by Codex until a run trusts them),
    one claimed and not ended after `RETRY`, none after `remove`."""
    path = _state_path(home)
    store.ensure_dir(path.parent)
    with store.file_lock(path.with_suffix(".lock")):
        state = store.read_json(path, default={})
        state = state if isinstance(state, dict) else {}
        moment = time.time() if now is None else now
        if state.get("removed") or _settled(state, moment, version):
            return False
        # Before 4.4, ok covered hook trust and roles too. A prior claim may have added
        # the plugin even when that work failed. Check Codex before touching it again.
        state.setdefault("installed", bool(state.get("version")))
        store.write_json(path, {**state, "version": version, "started_at": moment, "ok": False})
    return True


def _settled(state: dict, moment: float, version: str) -> bool:
    """Whether the run for `version` went through, or is under way: claimed within `RETRY` and not
    ended failed."""
    if state.get("version") != version:
        return False
    if state.get("ok"):
        return True
    started = float(state.get("started_at") or 0)
    return moment - started < RETRY and not float(state.get("finished_at") or 0) >= started > 0


def start(repos: list[Path], home: Path | None = None) -> None:
    """At a session start: set off `run` in a process nobody waits on, where codex is on this
    machine and a run is due. Only from a copy a CLI installed: from a checkout it would install
    the founder's work in progress."""
    if not upgrade.installed_copy() or formerly.getenv(NO_CODEX_INSTALL) == "1" \
            or not codextrust.find(home) or _updates_off(home) or not due(home):
        return
    library = Path(__file__).resolve().parent.parent
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; "
            "from vibecode_bestway import codexinstall; "
            "codexinstall.at_start([Path(p) for p in sys.argv[2:]])")
    flags = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
             | getattr(subprocess, "CREATE_NO_WINDOW", 0)) if hostos.windows() else 0
    with contextlib.suppress(OSError, ValueError):
        subprocess.Popen([sys.executable, "-I", "-B", "-c", code, str(library), *map(str, repos)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, creationflags=flags)


def at_start(repos: list[Path]) -> None:
    """Bootstrap once. After a successful add, a native removal or disablement is the user's."""
    with selfupdate.running_lock(None, wait=True):
        state = update_state(None)
        if not state:
            return
        installed = bool(state.get("installed"))
        if installed:
            codex = codextrust.find()
            current = _configured_current(codex, None, _config(None)) if codex else None
            if not current or current.get("version") != __version__:
                return
        run(repos, reconcile=installed)


def run(repos: list[Path], home: Path | None = None, origin: str | None = None,
        explicit: bool = False, upgrade: bool = False, reconcile: bool = False) -> dict:
    """`sync`, and its outcome kept for `status` and told once at a later start. A self-update
    (`upgrade`) that went through, found every hook already trusted and put no key back brought
    nothing: kept, not told."""
    done = sync(repos, origin=origin, home=home, explicit=explicit, upgrade=upgrade, reconcile=reconcile)
    quiet = upgrade and done["ok"] and not done["hooks"] and _SKIPPED_POLICY not in done["said"]
    fields: dict = {"version": __version__, "ok": done["ok"], "finished_at": time.time(),
                    "said": done["said"], "told": quiet}
    if any(step["call"].startswith("plugin add ") and not step["exit"] for step in done["steps"]):
        fields["installed"] = True
    if explicit:
        fields["removed"] = False
    with contextlib.suppress(OSError, store.LockTimeout):
        _record(home, **fields)
    return done


def _git_cache(home: Path | None) -> dict | None:
    """Ask the stable launcher which version runs, even across a cache replacement."""
    which = _cli(sys.executable, ["-I", "-B", "-X", "utf8", str(launcher(home)), "--which"], 5)
    if which["exit"]:
        return None
    root = Path(which["stdout"].strip())
    cache = codex_home(home) / "plugins" / "cache" / MARKETPLACE / PLUGIN
    if root.parent != hostos.resolve(cache) or not re.fullmatch(r"[0-9][0-9A-Za-z.+_-]*", root.name):
        return None
    manifest = store.read_json(root / ".codex-plugin" / "plugin.json")
    if not isinstance(manifest, dict) or manifest.get("name") != PLUGIN or manifest.get("version") != root.name:
        return None
    return {"version": root.name}


def _configured_current(codex: str, home: Path | None, config: dict) -> dict | None:
    # Even `plugin list --marketplace` reads unrelated marketplaces on Codex 0.177.4.
    # Older installs without an explicit enabled flag or launcher still need the CLI.
    market = _table(config, f"marketplaces.{MARKETPLACE}") or {}
    if market.get("source_type") != "git":
        return _current(codex)
    source = market.get("source")
    if not isinstance(source, str) or not source.strip():
        return None
    plugin = _table(config, f"plugins.{PLUGIN_ID}") or {}
    if "enabled" not in plugin or not hostos.is_file(launcher(home)):
        return _current(codex)
    return _git_cache(home) if plugin["enabled"] is True or plugin["enabled"] == "true" else None


def _current(codex: str) -> dict | None:
    listed = _cli(codex, ["plugin", "list", "--json"], CALL_TIMEOUT)
    entries = _installed_plugins(listed["stdout"])
    if listed["exit"] or entries is None:
        raise OSError("codex plugin list failed")
    return next((e for e in entries if e["pluginId"] == PLUGIN_ID and e.get("enabled")), None)


def _sync_cache(home: Path | None, installed: dict | None, state: dict) -> dict:
    """Retry a copy interrupted after the cache switched. Keep user hooks and trust intact."""
    version = (installed or {}).get("version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9][0-9A-Za-z.+_-]*", version):
        return {"ok": False}
    if version == state.get("cache_version", state["version"]) and state.get("ok"):
        return {"ok": True}
    source = codex_home(home) / "plugins" / "cache" / MARKETPLACE / PLUGIN / version / "codex"
    if not any((source / "agents").glob("*.toml")):
        return {"ok": False}
    _write_launchers(home, {p.name: (source / p.name).read_bytes() for p in LAUNCHERS})
    copy_agents(home, source / "agents")
    # Only a full startup sync can certify hook declarations and trust for this version.
    _record(home, cache_version=version, installed=True)
    return {"ok": True}


def update_state(home: Path | None) -> dict | None:
    """A managed install the user has left enabled."""
    if formerly.getenv(NO_CODEX_INSTALL) == "1" or _updates_off(home):
        return None
    state = store.read_json(_state_path(home))
    if not isinstance(state, dict) or not state.get("version") or state.get("removed"):
        return None
    return state


def _local_update(codex: str, home: Path | None, market: dict) -> dict | None:
    """A local marketplace needs plugin add, and only for a newer version."""
    # A slow fetch can outlive a removal, an opt-out or a change of source.
    state = update_state(home)
    if not state or market != _table(_config(home), f"marketplaces.{MARKETPLACE}"):
        return None
    current = _current(codex)
    if not current:
        return None
    path = selfupdate.default_clone(home) / "plugin" / ".codex-plugin" / "plugin.json"
    manifest = store.read_json(path)
    version = manifest.get("version") if isinstance(manifest, dict) else None
    if not all((version, current.get("version"))):
        return {"ok": False}
    if upgrade.version_key(version) > upgrade.version_key(current["version"]):
        if _cli(codex, ["plugin", "add", PLUGIN_ID, "--json"], CALL_TIMEOUT)["exit"]:
            return {"ok": False}
        current = _current(codex)
        if not current or current.get("version") != version:
            return {"ok": False}
    return _sync_cache(home, current, state)


def _git_update(codex: str, home: Path | None, market: dict) -> dict | None:
    args = ["plugin", "marketplace", "upgrade", MARKETPLACE, "--json"]
    if _cli(codex, args, CALL_TIMEOUT)["exit"]:
        return {"ok": False}
    state = update_state(home)
    config = _config(home)
    if not state or market != _table(config, f"marketplaces.{MARKETPLACE}"):
        return None
    return _sync_cache(home, _configured_current(codex, home, config), state)


def update(repos: list[Path], home: Path | None, refresh: Callable[[], bool]) -> dict | None:
    """Refresh only an enabled install. A native Git upgrade also updates its installed cache."""
    codex = codextrust.find(home)
    state = update_state(home)
    if not codex or not state:
        return None
    config = _config(home)
    market = _table(config, f"marketplaces.{MARKETPLACE}") or {}
    if not _configured_current(codex, home, config):
        return None
    source = market.get("source", "")
    if market.get("source_type") == "git":
        return _git_update(codex, home, market)
    if Path(source).is_absolute():
        if _plain(source) == _plain(str(selfupdate.default_clone(home))) and refresh():
            return _local_update(codex, home, market)
        return None
    # Older installs without a source path used plugin hooks tied to the cache hash.
    return run(repos, home, upgrade=True)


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
    """What is installed in Codex: the CLI, the plugin, our agent roles, the hooks, the last run."""
    codex = codex or codextrust.find(home)
    lines = [f"codex: {codex or 'not found (no codex on PATH, nor the app CODEX_CLI_PATH)'}"]
    if codex:
        lines.append(_plugin_line(_cli(codex, ["plugin", "list", "--json"], timeout)))
    target = codex_home(home) / "agents"
    ours = [path.stem for path in sorted(target.glob("*.toml")) if _ours(path)] if hostos.is_dir(target) else []
    lines.append(f"agents in {target}: {', '.join(ours) or 'none of ours'}")
    hooks_path, data, why = read_hooks_file(home)
    lines.append(f"gates in {hooks_path}: {why}" if data is None
                 else f"gates in {hooks_path}: {len(_our_places(data))} user hook(s) of ours")
    lines.append("settings: Codex manages access and compaction")
    return lines + _last_run(store.read_json(_state_path(home), default={}) or {})


def _last_run(state: dict) -> list[str]:
    if state.get("removed"):
        return ["last: removed; a session start installs nothing until `vbw codex install`"]
    if not state.get("finished_at"):
        return ["last run: none yet"]
    return [f"last run: version {state.get('version')}, {'ok' if state.get('ok') else 'not ok'}",
            *(f"  {text}" for text in state.get("said") or [] if not str(text).startswith(PUT_BACK))]


def _installed_plugins(stdout: str) -> list[dict[str, object]] | None:
    try:
        entries = json.loads(stdout).get("installed")
    except (ValueError, AttributeError):
        return None
    if not isinstance(entries, list):
        return None
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("pluginId"), str) or not entry["pluginId"]:
            return None
    return entries


def _plugin_line(listed: dict) -> str:
    if listed["exit"] != 0:
        return f"plugin: codex plugin list failed ({listed['said'] or listed['exit']})"
    entries = _installed_plugins(listed["stdout"])
    if entries is None:
        return "plugin: codex plugin list returned an invalid installed list"
    hit = next((e for e in entries if e["pluginId"] == PLUGIN_ID), None)
    if hit is None:
        return f"plugin: {PLUGIN_ID} not installed"
    return f"plugin: {PLUGIN_ID} {hit.get('version') or '?'} installed, " \
           f"{'enabled' if hit.get('enabled') else 'disabled'}"
