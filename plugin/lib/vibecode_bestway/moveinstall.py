"""`vbw move-install`: this machine off the old marketplace and onto vibecode-bestway, losing nothing.

Claude Code cannot rename a marketplace: `renames` maps plugins inside one, and `marketplace remove`
uninstalls its plugins and deletes their data directories; Codex has no map at all.
So the founder runs this once, with every chat closed. `plan` captures what the machine holds under
the old ids; `move` keeps a backup (`~/.vibecode-bestway-move-<time>/`), adds the new marketplace,
carries the data directories and the held records, installs at every scope the old one had (a project
or local install from its project), removes the old marketplace only once every install is there, and
re-applies each captured value under its new key in each settings file git does not track. A tracked
file is named, for `vbw move-here` in its repository; a shell line setting an old environment name is
named, never edited. Codex moves with it: the new id added before the old marketplace goes. A second
run finds nothing to move. `install.sh` and `install.ps1` run it.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import MARKETPLACE, PLUGIN, __version__, codexinstall, codextrust, formerly, globalsettings, hostos
from . import limits, manifests, sessions, store
from .defects import REPORT_REPO

NEW_ID = f"{PLUGIN}@{MARKETPLACE}"
# The install script's clone, which `install.sh` moves to this name.
HOME_CLONE = ".vibecode-bestway"
BACKUP_PREFIX = ".vibecode-bestway-move-"
CALL_TIMEOUT = 300
# The tables of a settings file whose keys are plugin ids.
_BY_ID = ("enabledPlugins", "pluginConfigs")
_PERMISSIONS = ("allow", "deny", "ask")
# Where a founder's shell sets an environment variable at login.
_SHELL_FILES = (".bashrc", ".bash_profile", ".profile", ".zshrc", ".zprofile", ".zshenv",
                ".config/fish/config.fish")
# A permission rule's old spellings and their new ones: a command, an MCP tool of the plugin's own
# servers, a skill or agent of its namespace.
_RULE_WORDS = (
    (re.compile(rf"(?<![\w-]){re.escape(formerly.COMMAND)}(?!\w)"), "vbw"),
    (re.compile(rf"mcp__plugin_{re.escape(formerly.PLUGIN)}_"), f"mcp__plugin_{PLUGIN}_"),
    (re.compile(rf"(?<![\w-]){re.escape(formerly.PLUGIN)}:"), f"{PLUGIN}:"),
)


@dataclass
class Install:
    """One install of a plugin of the old marketplace, and its id under the new one."""
    old: str
    new: str
    scope: str
    project: str = ""

    def said(self) -> str:
        where = f", {self.project}" if self.project else ""
        return f"{self.old} ({self.scope}{where}) -> {self.new}"


@dataclass
class Codex:
    """What Codex holds under the old name."""
    home: Path
    source: str | None
    registered: bool
    ids: list[str]
    disabled: bool
    files: list[tuple[Path, Path]]
    old_gates: bool


@dataclass
class Plan:
    """Everything the machine holds under the old names, captured before anything changes."""
    home: Path
    claude_dir: Path
    given: str
    registered: bool = False
    new_registered: bool = False
    source: dict = field(default_factory=dict)
    auto_update: bool = False
    installs: list[Install] = field(default_factory=list)
    data: list[tuple[Path, Path]] = field(default_factory=list)
    held: list[tuple[Path, Path]] = field(default_factory=list)
    settings: dict[Path, dict] = field(default_factory=dict)
    tracked: list[Path] = field(default_factory=list)
    unreadable: list[Path] = field(default_factory=list)
    projects: list[Path] = field(default_factory=list)
    shell: list[str] = field(default_factory=list)
    codex: Codex | None = None

    def empty(self) -> bool:
        return not (self.registered or self.installs or self.data or self.held or self.settings
                    or self.codex)


# ------------------------------------------------------------------------------------ names

def new_id(key: str) -> str | None:
    """`<plugin>@<old marketplace>` under the new marketplace, the plugin's own old names as
    vibecode-bestway; None for an id of any other marketplace."""
    plugin, at, market = key.rpartition("@")
    if not at or market != formerly.MARKETPLACE:
        return None
    return f"{PLUGIN if plugin in (*formerly.PLUGINS, PLUGIN) else plugin}@{MARKETPLACE}"


def _data_name(name: str) -> str | None:
    """A data directory of a plugin of the old marketplace (`<plugin>-<marketplace>`) under its new name."""
    suffix = f"-{formerly.MARKETPLACE}"
    if not name.endswith(suffix):
        return None
    found = new_id(f"{name[:-len(suffix)]}@{formerly.MARKETPLACE}")
    return found.replace("@", "-") if found else None


def renamed_source(source: object, given: str = "") -> dict:
    """The new marketplace's source: `given` where named; else the old one's, its repository renamed,
    and the install script's moved clone in place of the old one."""
    if given:
        if hostos.is_dir(Path(given)):
            return {"source": "directory", "path": given}
        return {"source": "github", "repo": given} if given.count("/") == 1 else {"source": "git", "url": given}
    if not isinstance(source, dict):
        return {"source": "github", "repo": REPORT_REPO}
    kind = source.get("source")
    if kind == "github" and str(source.get("repo", "")).lower() == formerly.REPOSITORY:
        return {**source, "repo": REPORT_REPO}
    if kind in ("git", "url") and isinstance(source.get("url"), str):
        return {**source, "url": _renamed_url(source["url"])}
    if kind == "directory" and isinstance(source.get("path"), str):
        return {**source, "path": _renamed_path(source["path"])}
    return dict(source)


def _renamed_url(url: str) -> str:
    return re.sub(re.escape(formerly.REPOSITORY), REPORT_REPO, url, flags=re.I)


def _renamed_path(path: str) -> str:
    """The install script's old clone as the moved one, once it has moved; any other path as it is."""
    old = Path(path)
    moved = old.parent / HOME_CLONE
    return str(moved) if old.name == formerly.HOME_CLONE and hostos.is_dir(moved) else path


def _added_from(source: dict) -> str:
    """What `claude plugin marketplace add` takes for `source`."""
    for key in ("repo", "path", "url"):
        if isinstance(source.get(key), str) and source[key]:
            return source[key]
    return REPORT_REPO


def rule_twin(rule: str) -> str:
    """A permission rule with each old spelling it names replaced; the rule itself where it names none."""
    for pattern, new in _RULE_WORDS:
        rule = pattern.sub(new, rule)
    return rule


def status_line(command: str, claude_dir: Path) -> str | None:
    """The status line 3.x wrote, brought to the copy under the new name; None for any other."""
    old = formerly.command(limits.SCRIPT)
    if old not in command:
        return None
    if f"/cache/{formerly.MARKETPLACE}/" in command.replace("\\", "/"):
        script = claude_dir / "plugins" / "cache" / MARKETPLACE / PLUGIN / __version__ / "bin" / limits.SCRIPT
        return limits.command(script)
    return command.replace(f"/{formerly.HOME_CLONE}/", f"/{HOME_CLONE}/").replace(old, limits.SCRIPT)


def rekeyed(settings: dict, before: dict, claude_dir: Path, given: str = "") -> list[str]:
    """`settings` with every value `before` held under an old key put under its new one, in its place,
    and the old key gone: a value `before` already held under the new key is kept, and any other
    beats what a CLI wrote there since. A permission rule naming an old spelling gets its twin
    beside it; the status line 3.x wrote is brought to the new copy. What changed, said."""
    said: list[str] = []
    for table in _BY_ID:
        was = before.get(table)
        for key, value in (was.items() if isinstance(was, dict) else ()):
            new = new_id(key)
            if new is None:
                continue
            settings[table] = _renamed(settings.get(table), key, new, was[new] if new in was else value)
            said.append(f"{table}.{key} -> {new}")
    known = before.get("extraKnownMarketplaces")
    if isinstance(known, dict) and formerly.MARKETPLACE in known:
        entry = known[formerly.MARKETPLACE]
        if MARKETPLACE in known:
            entry = known[MARKETPLACE]
        elif isinstance(entry, dict):
            entry = {**entry, "source": renamed_source(entry.get("source"), given)}
        settings["extraKnownMarketplaces"] = _renamed(settings.get("extraKnownMarketplaces"),
                                                      formerly.MARKETPLACE, MARKETPLACE, entry)
        said.append(f"extraKnownMarketplaces.{formerly.MARKETPLACE} -> {MARKETPLACE}")
    rules = settings.get("permissions")
    for name in _PERMISSIONS:
        listed = rules.get(name) if isinstance(rules, dict) else None
        if not isinstance(listed, list):
            continue
        out: list = []
        for rule in listed:
            out.append(rule)
            twin = rule_twin(rule) if isinstance(rule, str) else rule
            if twin != rule and twin not in listed and twin not in out:
                out.append(twin)
                said.append(f"permissions.{name}: {twin} beside {rule}")
        rules[name] = out
    line = settings.get(limits.SETTING)
    command = line.get("command") if isinstance(line, dict) else None
    moved = status_line(command, claude_dir) if isinstance(command, str) else None
    if moved:
        settings[limits.SETTING] = {**line, "command": moved}
        said.append(f"{limits.SETTING} -> the copy under {MARKETPLACE}")
    return said


def _renamed(table: object, old: str, new: str, value: object) -> dict:
    """`table` with `old` replaced by `new` holding `value`, where `old` stood; appended where it is gone."""
    out: dict = {}
    for key, was in (table.items() if isinstance(table, dict) else ()):
        if key == old:
            out[new] = value
        elif key != new:
            out[key] = was
    out.setdefault(new, value)
    return out


# ------------------------------------------------------------------------------------- plan

def claude_dir(home: Path | None = None) -> Path:
    """`CLAUDE_CONFIG_DIR` where set, else `~/.claude`."""
    named = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(named) if named else (home or Path.home()) / ".claude"


def _claude_json(home: Path) -> Path:
    named = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(named) / ".claude.json" if named else home / ".claude.json"


def _json(path: Path) -> dict:
    found = store.read_json(path, default={})
    return found if isinstance(found, dict) else {}


def _installed(directory: Path) -> dict:
    plugins = _json(directory / "plugins" / "installed_plugins.json").get("plugins")
    return plugins if isinstance(plugins, dict) else {}


def plan(home: Path | None = None, given: str = "") -> Plan:
    """What this machine holds under the old names. Reads only."""
    home = home or Path.home()
    directory = claude_dir(home)
    found = Plan(home=home, claude_dir=directory, given=given)
    known = _json(directory / "plugins" / "known_marketplaces.json")
    old = known.get(formerly.MARKETPLACE)
    found.registered, found.new_registered = isinstance(old, dict), MARKETPLACE in known
    found.source = renamed_source(old.get("source") if isinstance(old, dict) else None, given)
    found.auto_update = isinstance(old, dict) and old.get("autoUpdate") is True
    projects: list[Path] = []
    for key, entries in _installed(directory).items():
        new = new_id(key)
        # `curated` left the marketplace: nothing to install it from.
        if new is None or key.split("@")[0] == "curated" or not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            scope = str(entry.get("scope") or "user")
            project = str(entry.get("projectPath") or "") if scope != "user" else ""
            install = Install(key, new, scope, project)
            if not any((i.new, i.scope, i.project) == (new, scope, project) for i in found.installs):
                found.installs.append(install)
            if project:
                projects.append(Path(project))
    data = directory / "plugins" / "data"
    for folder in sorted(data.glob(f"*-{formerly.MARKETPLACE}")) if hostos.is_dir(data) else []:
        name = _data_name(folder.name)
        if name and hostos.is_dir(folder):
            found.data.append((folder, data / name))
    if hostos.exists(directory / formerly.HELD):
        found.held.append((directory / formerly.HELD, directory / globalsettings.HELD))
    listed = _json(_claude_json(home)).get("projects")
    projects += [Path(key) for key in (listed if isinstance(listed, dict) else {})]
    found.projects = list(dict.fromkeys(projects))
    _settings_files(found)
    found.shell = _shell_lines(home)
    found.codex = _codex_plan(home, given)
    return found


def _settings_files(found: Plan) -> None:
    """Each settings file, the user's and each project's, that holds a value under an old key: kept
    whole as it is now where git does not track it, named where it does."""
    files = [found.claude_dir / "settings.json", found.claude_dir / "settings.local.json"]
    files += [project / ".claude" / name for project in found.projects
              for name in ("settings.json", "settings.local.json")]
    for path in dict.fromkeys(files):
        if not hostos.is_file(path):
            continue
        settings = store.read_json(path, default=None)
        if not isinstance(settings, dict):
            found.unreadable.append(path)
        elif rekeyed(copy.deepcopy(settings), settings, found.claude_dir, found.given):
            if _tracked(path):
                found.tracked.append(path)
            else:
                found.settings[path] = settings


def _tracked(path: Path) -> bool:
    """Whether git tracks `path` in the repository it sits in."""
    try:
        proc = subprocess.run(["git", "ls-files", "--error-unmatch", "--", path.name], cwd=str(path.parent),
                              capture_output=True, timeout=30, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def _shell_lines(home: Path) -> list[str]:
    """Each line of the founder's shell files that names an old environment variable."""
    prefixes = tuple(formerly.environment_name(now) for now in ("VIBECODE_BESTWAY_", "VBW_"))
    pattern = re.compile(r"\b(?:" + "|".join(map(re.escape, prefixes)) + r")\w+")
    lines = []
    for name in _SHELL_FILES:
        try:
            text = (home / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            for old in dict.fromkeys(pattern.findall(line)):
                lines.append(f"{home / name}:{number}: {old} -> {_new_env_name(old)}")
    return lines


def _new_env_name(old: str) -> str:
    """The 4.x name of a 3.x environment variable."""
    for now in ("VIBECODE_BESTWAY_", "VBW_"):
        then = formerly.environment_name(now)
        if old.startswith(then):
            return now + old[len(then):]
    return old


def _codex_plan(home: Path, given: str) -> Codex | None:
    """What Codex holds under the old name, or None where it holds nothing."""
    codex_home = codexinstall.codex_home(home)
    try:
        config = manifests.toml((codex_home / "config.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        config = {}
    markets = config.get("marketplaces") if isinstance(config.get("marketplaces"), dict) else {}
    plugins = config.get("plugins") if isinstance(config.get("plugins"), dict) else {}
    ids = [key for key in plugins if new_id(key)]
    disabled = any(isinstance(plugins[key], dict) and plugins[key].get("enabled") is False for key in ids)
    files = [(codex_home / old, codex_home / new) for old, new in
             ((formerly.HELD, codexinstall.HELD), (formerly.CODEX_STATE, codexinstall.STATE))
             if hostos.exists(codex_home / old)]
    gates = _old_gates(codex_home)
    registered = formerly.MARKETPLACE in markets
    if not (registered or ids or files or gates):
        return None
    old = markets.get(formerly.MARKETPLACE) if registered else None
    named = old.get("source") if isinstance(old, dict) else None
    source = given or (_renamed_path(_renamed_url(named)) if isinstance(named, str) and named else None)
    return Codex(codex_home, source, registered, ids, disabled, files, bool(gates))


def _old_launcher() -> str:
    """The 3.x launcher's directory under Codex's home."""
    return f"plugins/data/{formerly.PLUGIN}-{formerly.MARKETPLACE}/{codextrust.LAUNCHER}"


def _old_gates(codex_home: Path) -> list[str]:
    """The user hooks that run a gate through the 3.x launcher."""
    data = _json(codex_home / "hooks.json").get("hooks")
    return [handler["command"] for groups in (data.values() if isinstance(data, dict) else ())
            for group in (groups if isinstance(groups, list) else ()) if isinstance(group, dict)
            for handler in (group.get("hooks") if isinstance(group.get("hooks"), list) else ())
            if isinstance(handler, dict) and isinstance(handler.get("command"), str)
            and _old_launcher() in handler["command"].replace("\\", "/")]


# -------------------------------------------------------------------------------- the words

def describe(found: Plan) -> list[str]:
    """Every item the move carries, and what it leaves to someone else."""
    lines = []
    if found.registered:
        lines.append(f"marketplace: {formerly.MARKETPLACE} -> {MARKETPLACE} (from {_added_from(found.source)})")
    lines += [f"install: {install.said()}" for install in found.installs]
    lines += [f"data: {old} -> {new.name}" for old, new in found.data]
    lines += [f"held record: {old} -> {new.name}" for old, new in found.held]
    for path, settings in found.settings.items():
        said = rekeyed(copy.deepcopy(settings), settings, found.claude_dir, found.given)
        lines.append(f"settings: {path}: " + "; ".join(said))
    lines += [f"project: {project}" for project in found.projects]
    if found.codex:
        cx = found.codex
        lines.append(f"codex: {', '.join(cx.ids) or 'no plugin'} -> {NEW_ID}"
                     + (f", from {cx.source}" if cx.source else "")
                     + ("; kept disabled" if cx.disabled else ""))
        lines += [f"codex held record: {old} -> {new.name}" for old, new in cx.files]
        if cx.old_gates:
            lines.append(f"codex hooks: the gates of the {formerly.MARKETPLACE} launcher replaced by {NEW_ID}'s")
    return lines


def left(found: Plan) -> list[str]:
    """What the move does not write, and who does."""
    lines = [f"left whole, git tracks it: {path}; a session in that repository moves it with "
             "`vbw move-here`" for path in found.tracked]
    lines += [f"not JSON, left as it is: {path}" for path in found.unreadable]
    lines += [f"shell line, yours to rename (the old name is still read for now): {line}" for line in found.shell]
    return lines


# ------------------------------------------------------------------------------------- move

def live_chats(projects: list[Path]) -> list[str]:
    """The chats this plugin has on record as running in `projects`, under either state folder."""
    found = []
    for project in projects:
        try:
            proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                  cwd=str(project), capture_output=True, text=True, timeout=30,
                                  check=False, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if proc.returncode != 0:
            continue
        common = Path(proc.stdout.strip())
        for name in dict.fromkeys((store.TIER_B_DIRNAME, formerly.STATE_DIRNAME)):
            for path in sorted((common / name / sessions.SESSIONS_DIR).glob("*.json")):
                raw = store.read_json(path, default=None)
                try:
                    record = sessions.SessionRecord.from_dict(raw)
                except (TypeError, AttributeError):
                    continue
                if _running(record):
                    found.append(f"{project}: chat {record.session_id} (pid {record.pid})")
    return found


def _running(record: sessions.SessionRecord) -> bool:
    return (isinstance(record.pid, int) and record.pid > 0 and not record.ended_at
            and time.time() - float(record.heartbeat_at or 0) < sessions.HEARTBEAT_DEAD_SECONDS
            and not sessions._from_an_earlier_boot(record)  # noqa: SLF001 - the reaper's own reading of a boot
            and hostos.pid_alive(record.pid))


def backup(found: Plan) -> Path:
    """A copy of every file and folder the move changes, under `~/.vibecode-bestway-move-<time>/`."""
    root = found.home / (BACKUP_PREFIX + time.strftime("%Y%m%d-%H%M%S"))
    while root.exists():
        root = root.with_name(root.name + "-1")
    plugins = found.claude_dir / "plugins"
    files = [plugins / "known_marketplaces.json", plugins / "installed_plugins.json", *found.settings,
             *(old for old, _new in found.held)]
    if found.codex:
        files += [found.codex.home / "config.toml", found.codex.home / "hooks.json",
                  *(old for old, _new in found.codex.files)]
    for path in files:
        if hostos.is_file(path):
            target = root / _inside(path, found.home)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    for old, _new in found.data:
        shutil.copytree(old, root / _inside(old, found.home), symlinks=True)
    return root


def _inside(path: Path, home: Path) -> Path:
    """`path` as a relative one: from `home` where it is under it, else from its root."""
    try:
        return path.relative_to(home)
    except ValueError:
        return Path("_root", *path.parts[1:])


def _carry_tree(old: Path, new: Path) -> None:
    """Every file of `old` into `new`, a file `new` already has kept."""
    for path in sorted(old.rglob("*")):
        target = new / path.relative_to(old)
        if path.is_dir() and not path.is_symlink():
            target.mkdir(parents=True, exist_ok=True)
        elif not os.path.lexists(target):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target, follow_symlinks=False)
    new.mkdir(parents=True, exist_ok=True)


def _carry_file(old: Path, new: Path) -> None:
    """`old` to `new`, unless `new` is there: then it is the newer and `old` goes."""
    if not os.path.lexists(new):
        shutil.copy2(old, new)
    old.unlink()


def _call(cli: str, argv: list[str], cwd: str = "") -> tuple[bool, str]:
    """One CLI call: whether it went through, and the line that says so."""
    try:
        proc = subprocess.run([cli, *argv], cwd=cwd or None, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=CALL_TIMEOUT, check=False,
                              stdin=subprocess.DEVNULL)
        code, said = proc.returncode, (proc.stdout + proc.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        code, said = -1, str(exc)
    where = f" (in {cwd})" if cwd else ""
    return code == 0, f"{Path(cli).name} {' '.join(argv)}{where} -> {'ok' if code == 0 else said[-300:] or code}"


def _has(directory: Path, install: Install) -> bool:
    """Whether the CLI lists `install` under its new id at its scope."""
    entries = _installed(directory).get(install.new)
    for entry in entries if isinstance(entries, list) else ():
        if not isinstance(entry, dict) or entry.get("scope", "user") != install.scope:
            continue
        there = str(entry.get("projectPath") or "")
        if not install.project or (there and hostos.resolve(Path(there)) == hostos.resolve(Path(install.project))):
            return True
    return False


def move(found: Plan) -> tuple[list[str], list[str]]:
    """Carry out `found`: (what was done, the manual line for each thing that was not)."""
    done: list[str] = []
    manual: list[str] = []
    if found.registered or found.installs or found.data:
        _move_claude(found, done, manual)
    for old, new in found.held:
        _carry_file(old, new)
        lock = old.with_name(formerly.HELD_LOCK)
        if hostos.exists(lock):
            lock.unlink()
        done.append(f"held record: {new}")
    for path, before in found.settings.items():
        current = store.read_json(path, default=None)
        if not isinstance(current, dict):
            manual.append(f"{path} no longer parses: rename its keys by hand ({', '.join(before)})")
            continue
        said = rekeyed(current, before, found.claude_dir, found.given)
        if said:
            mode = path.stat().st_mode & 0o777
            store.atomic_write(path, json.dumps(current, indent=2, ensure_ascii=False) + "\n", mode=mode,
                               follow_symlink=True)
            done.append(f"settings: {path}: {len(said)} value(s) under the new keys")
    if found.codex:
        _move_codex(found.codex, found.home, done, manual)
    return done, manual


def _move_claude(found: Plan, done: list[str], manual: list[str]) -> None:
    """The Claude Code half: the new marketplace, the data, the installs, the old marketplace last."""
    claude = shutil.which("claude")
    if not claude:
        manual.append("no `claude` on PATH: nothing moved in Claude Code; run this again where it is")
        return
    plugins = found.claude_dir / "plugins"
    if not found.new_registered:
        ok, line = _call(claude, ["plugin", "marketplace", "add", _added_from(found.source)])
        done.append(line)
        if not ok:
            manual.append(f"claude plugin marketplace add {_added_from(found.source)}; then run this again")
            return
    for old, new in found.data:
        _carry_tree(old, new)
        done.append(f"data: {old} -> {new}")
    for install in found.installs:
        if _has(found.claude_dir, install):
            continue
        if install.project and not hostos.is_dir(Path(install.project)):
            done.append(f"install: {install.said()}: the project is gone, so not installed there")
            continue
        _ok, line = _call(claude, ["plugin", "install", install.new, "--scope", install.scope], install.project)
        done.append(line)
    missing = [install for install in found.installs if not _has(found.claude_dir, install)
               and (not install.project or hostos.is_dir(Path(install.project)))]
    if missing:
        manual += [f"claude plugin install {i.new} --scope {i.scope}" + (f" (in {i.project})" if i.project else "")
                   for i in missing]
        manual.append(f"the {formerly.MARKETPLACE} marketplace is kept until those are installed; then run this again")
        return
    if found.auto_update:
        known_path = plugins / "known_marketplaces.json"
        known = _json(known_path)
        entry = known.get(MARKETPLACE)
        if isinstance(entry, dict) and "autoUpdate" not in entry:
            known[MARKETPLACE] = {**entry, "autoUpdate": True}
            store.atomic_write(known_path, json.dumps(known, indent=2) + "\n", mode=0o644)
            done.append(f"{MARKETPLACE}: auto-update on, as {formerly.MARKETPLACE} had it")
    if found.registered:
        ok, line = _call(claude, ["plugin", "marketplace", "remove", formerly.MARKETPLACE])
        done.append(line)
        if not ok:
            manual.append(f"claude plugin marketplace remove {formerly.MARKETPLACE}")


def _move_codex(cx: Codex, home: Path, done: list[str], manual: list[str]) -> None:
    """The Codex half: held settings carried, the old gates out of hooks.json, the plugin added under
    the new id, its switch carried, and only then the old plugin and marketplace removed."""
    for old, new in cx.files:
        _carry_file(old, new)
        done.append(f"codex: {old.name} -> {new.name}")
    if cx.old_gates:
        path, data, why = codexinstall.read_hooks_file(home)
        if data is None:
            manual.append(f"codex hooks.json: {path} {why}; take out the gates naming {_old_launcher()}")
        else:
            for event, groups in list(data.get("hooks", {}).items()):
                kept = [group for group in groups if not _old_group(group)] if isinstance(groups, list) else groups
                if kept:
                    data["hooks"][event] = kept
                else:
                    del data["hooks"][event]
            codexinstall._write_hooks(path, data)  # noqa: SLF001 - hooks.json written as codexinstall writes it
            done.append("codex hooks.json: the 3.x gates taken out")
    codex = codextrust.find(home)
    if not codex:
        manual.append("no `codex` found: in Codex run `vbw codex install`, then this again")
        return
    synced = codexinstall.sync([], origin=cx.source, codex=codex, home=home)
    done += synced["said"]
    if not all(step["exit"] == 0 for step in synced["steps"]):
        manual.append(f"codex: {NEW_ID} was not added; the {formerly.MARKETPLACE} marketplace is kept: "
                      "run `vbw codex install`, then this again")
        return
    if not synced["ok"]:
        manual.append("codex: `vbw codex install` finishes what the lines above say did not go through")
    if cx.disabled:
        key = f"plugins.{codexinstall._quoted(NEW_ID)}.enabled"  # noqa: SLF001 - the app-server's key path
        try:
            with codexinstall._opened(codex, CALL_TIMEOUT) as server:  # noqa: SLF001 - the one client
                server.call("config/batchWrite", {"edits": [{"keyPath": key, "value": False,
                                                             "mergeStrategy": "replace"}]})
            done.append(f"codex: {NEW_ID} kept disabled")
        except (OSError, codextrust.NoAnswer) as exc:
            manual.append(f'codex: it was disabled; set `enabled = false` under [plugins."{NEW_ID}"] in '
                          f"{cx.home / 'config.toml'} ({exc})")
    for old in cx.ids:
        ok, line = _call(codex, ["plugin", "remove", old, "--json"])
        done.append(line)
    if cx.registered:
        ok, line = _call(codex, ["plugin", "marketplace", "remove", formerly.MARKETPLACE, "--json"])
        done.append(line)
        if not ok:
            manual.append(f"codex plugin marketplace remove {formerly.MARKETPLACE}")


def _old_group(group: object) -> bool:
    """A hooks.json group whose every handler runs a gate through the 3.x launcher."""
    handlers = group.get("hooks") if isinstance(group, dict) else None
    return isinstance(handlers, list) and bool(handlers) and all(
        isinstance(handler, dict) and _old_launcher() in str(handler.get("command", "")).replace("\\", "/")
        for handler in handlers)


def run(dry_run: bool = False, force: bool = False, given: str = "", home: Path | None = None) -> int:
    """`vbw move-install`: say the plan, refuse while a chat runs, move, say what is left. The exit."""
    found = plan(home, given)
    head = f"vibecode-bestway: move-install, {formerly.MARKETPLACE} -> {MARKETPLACE}"
    if found.empty():
        print(f"{head}: nothing to move")
        for line in left(found):
            print(f"  {line}")
        return 0
    print(f"{head}{' (dry run: nothing changes)' if dry_run else ''}")
    for line in describe(found):
        print(f"  {line}")
    for line in left(found):
        print(f"  {line}")
    if dry_run:
        print("Run it again without --dry-run, with every chat of Claude Code and Codex closed.")
        return 0
    running = [] if force else live_chats(found.projects)
    if running:
        print("Refused: these chats are running; close them (or pass --force) and run this again:")
        for line in running:
            print(f"  {line}")
        return 1
    print(f"  backup: {backup(found)}")
    done, manual = move(found)
    for line in done:
        print(f"  done: {line}")
    for line in manual:
        print(f"  BY HAND: {line}")
    return 1 if manual else 0


def unmoved_line(home: Path | None = None) -> str:
    """The session start's line while the old marketplace is registered here, in Claude Code or Codex;
    empty once the machine has moved."""
    known = _json(claude_dir(home) / "plugins" / "known_marketplaces.json")
    try:
        codex = (codexinstall.codex_home(home) / "config.toml").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        codex = ""
    if formerly.MARKETPLACE not in known and f"[marketplaces.{formerly.MARKETPLACE}]" not in codex:
        return ""
    return (f"\nthis machine still has the old {formerly.MARKETPLACE} marketplace, which updates nothing past 3.x: "
            "ask the founder to close every chat and run `vbw move-install --dry-run`, then `vbw move-install`, "
            "in a terminal.")
