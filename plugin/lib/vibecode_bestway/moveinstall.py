"""`vbw move-install`: this machine off the old marketplace and onto vibecode-bestway, losing nothing.

Claude Code cannot rename a marketplace: `renames` maps plugins inside one, and `marketplace remove`
uninstalls its plugins and deletes their data directories; Codex has no map at all. So the founder
runs this once, with every chat closed. `plan` captures what the machine holds under the old ids;
`move` keeps a backup (`~/.vibecode-bestway-move-<time>/`), adds the new marketplace, carries the
data directories and the held records, installs at every scope the old one had (a project or local
install from its project), removes the old marketplace only once every install is there, and
re-applies each captured value under its new key in each settings file git does not track. A tracked
file is named, for `vbw move-here` in its repository; a shell line setting an old environment name is
named, never edited. Codex moves with it: the new id added (its sync replaces the gates 3.x wrote)
before the old marketplace goes, the old hooks' trust taken out. A second run finds nothing to move.
`install.sh` and `install.ps1` run it.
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
_SETTINGS_FILES = ("settings.json", "settings.local.json")
# Where a founder's shell sets an environment variable at login.
_SHELL_FILES = (".bashrc", ".bash_profile", ".profile", ".zshrc", ".zprofile", ".zshenv",
                ".config/fish/config.fish")
_NEW_ENVIRONMENT = ("VIBECODE_BESTWAY_", "VBW_")
# A permission rule's old spellings and their new ones: a command, an MCP tool of the plugin's own
# servers, a skill or agent of its namespace.
_RULE_WORDS = (
    (re.compile(rf"(?<![\w-]){re.escape(formerly.COMMAND)}(?!\w)"), "vbw"),
    (re.compile(rf"mcp__plugin_{re.escape(formerly.PLUGIN)}_"), f"mcp__plugin_{PLUGIN}_"),
    (re.compile(rf"(?<![\w-]){re.escape(formerly.PLUGIN)}:"), f"{PLUGIN}:"),
)
# How Codex keyed the trust of a hook the 3.x plugin registered.
_OLD_TRUST = f"{formerly.PLUGIN}@{formerly.MARKETPLACE}:"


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
    trust: list[str]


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
    found = new_id(f"{name[:-len(suffix)]}@{formerly.MARKETPLACE}") if name.endswith(suffix) else None
    return found.replace("@", "-") if found else None


def renamed_source(source: object, given: str = "") -> dict:
    """The new marketplace's source: `given` where named; else the old one's, its repository renamed,
    and the install script's moved clone in place of the old one."""
    if given:
        return _given_source(given)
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


def _given_source(given: str) -> dict:
    """A source named on the command line: a folder, `owner/repo` on GitHub, or a git URL."""
    if hostos.is_dir(Path(given)):
        return {"source": "directory", "path": given}
    return {"source": "github", "repo": given} if given.count("/") == 1 else {"source": "git", "url": given}


def _renamed_url(url: str) -> str:
    return re.sub(re.escape(formerly.REPOSITORY), REPORT_REPO, url, flags=re.I)


def _renamed_path(path: str) -> str:
    """The install script's old clone as the moved one, once it has moved; any other path as it is."""
    old = Path(path)
    moved = old.parent / HOME_CLONE
    return str(moved) if old.name == formerly.HOME_CLONE and hostos.is_dir(moved) else path


def _added_from(source: dict) -> str:
    """What `claude plugin marketplace add` takes for `source`."""
    named = [source[key] for key in ("repo", "path", "url") if isinstance(source.get(key), str) and source[key]]
    return named[0] if named else REPORT_REPO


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


# ---------------------------------------------------------------------------- settings files

def rekeyed(settings: dict, before: dict, claude_dir: Path, given: str = "") -> list[str]:
    """`settings` with every value `before` held under an old key put under its new one, in its place,
    and the old key gone: a value `before` already held under the new key is kept, and any other
    beats what a CLI wrote there since. A permission rule naming an old spelling gets its twin
    beside it; the status line 3.x wrote is brought to the new copy. What changed, said."""
    return (_rekey_ids(settings, before) + _rekey_marketplace(settings, before, given)
            + _twin_rules(settings) + _move_status_line(settings, claude_dir))


def _rekey_ids(settings: dict, before: dict) -> list[str]:
    said = []
    for table in _BY_ID:
        was = before.get(table) if isinstance(before.get(table), dict) else {}
        for key, value in was.items():
            new = new_id(key)
            if new:
                settings[table] = _renamed(settings.get(table), key, new, _value_under(table, was, new, value))
                said.append(f"{table}.{key} -> {new}")
    return said


def _value_under(table: str, was: dict, new: str, value: object) -> object:
    """What `new` holds once the old keys are gone: in `enabledPlugins` a `false` under any id that
    becomes it, over a `true` an install wrote there (as `config.switched_off` reads the switches);
    else what it held, else the old key's value."""
    if table == "enabledPlugins" and any(held is False for key, held in was.items() if new_id(key) == new):
        return False
    return was.get(new, value)


def _rekey_marketplace(settings: dict, before: dict, given: str) -> list[str]:
    known = before.get("extraKnownMarketplaces")
    if not isinstance(known, dict) or formerly.MARKETPLACE not in known:
        return []
    entry = known[formerly.MARKETPLACE]
    if MARKETPLACE in known:
        entry = known[MARKETPLACE]
    elif isinstance(entry, dict):
        entry = {**entry, "source": renamed_source(entry.get("source"), given)}
    settings["extraKnownMarketplaces"] = _renamed(settings.get("extraKnownMarketplaces"),
                                                  formerly.MARKETPLACE, MARKETPLACE, entry)
    return [f"extraKnownMarketplaces.{formerly.MARKETPLACE} -> {MARKETPLACE}"]


def _twin_rules(settings: dict) -> list[str]:
    rules = settings.get("permissions") if isinstance(settings.get("permissions"), dict) else {}
    said = []
    for name in _PERMISSIONS:
        listed = rules.get(name)
        if not isinstance(listed, list):
            continue
        out: list = []
        for rule in listed:
            twin = rule_twin(rule) if isinstance(rule, str) else rule
            out += [rule] if twin in (rule, *listed, *out) else [rule, twin]
            said += [] if twin in (rule, *listed) else [f"permissions.{name}: {twin} beside {rule}"]
        rules[name] = out
    return said


def _move_status_line(settings: dict, claude_dir: Path) -> list[str]:
    line = settings.get(limits.SETTING)
    command = line.get("command") if isinstance(line, dict) else None
    moved = status_line(command, claude_dir) if isinstance(command, str) else None
    if not moved:
        return []
    settings[limits.SETTING] = {**line, "command": moved}
    return [f"{limits.SETTING} -> the copy under {MARKETPLACE}"]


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
    found = Plan(home=home, claude_dir=claude_dir(home), given=given)
    _plan_marketplace(found)
    _plan_installs(found)
    _plan_data(found)
    listed = _json(_claude_json(home)).get("projects")
    projects = [Path(i.project) for i in found.installs if i.project]
    projects += [Path(key) for key in (listed if isinstance(listed, dict) else {})]
    found.projects = list(dict.fromkeys(projects))
    _plan_settings_files(found)
    found.shell = _shell_lines(home)
    found.codex = _codex_plan(home, given)
    return found


def _plan_marketplace(found: Plan) -> None:
    known = _json(found.claude_dir / "plugins" / "known_marketplaces.json")
    old = known.get(formerly.MARKETPLACE)
    old = old if isinstance(old, dict) else None
    found.registered, found.new_registered = old is not None, MARKETPLACE in known
    found.source = renamed_source((old or {}).get("source"), found.given)
    found.auto_update = (old or {}).get("autoUpdate") is True


def _plan_installs(found: Plan) -> None:
    """Each install of a plugin of the old marketplace, once per new id, scope and project. `curated`
    left the marketplace: there is nothing to install it from."""
    seen: dict[tuple[str, str, str], Install] = {}
    for key, entries in _installed(found.claude_dir).items():
        new = new_id(key)
        if new is None or key.split("@")[0] == "curated" or not isinstance(entries, list):
            continue
        for install in filter(None, (_install_of(key, new, entry) for entry in entries)):
            seen.setdefault((install.new, install.scope, install.project), install)
    found.installs = list(seen.values())


def _install_of(key: str, new: str, entry: object) -> Install | None:
    if not isinstance(entry, dict):
        return None
    scope = str(entry.get("scope") or "user")
    return Install(key, new, scope, "" if scope == "user" else str(entry.get("projectPath") or ""))


def _plan_data(found: Plan) -> None:
    """The data directories and the held record, each with the name it moves to."""
    data = found.claude_dir / "plugins" / "data"
    for folder in sorted(data.glob(f"*-{formerly.MARKETPLACE}")) if hostos.is_dir(data) else []:
        name = _data_name(folder.name)
        if name and hostos.is_dir(folder):
            found.data.append((folder, data / name))
    if hostos.exists(found.claude_dir / formerly.HELD):
        found.held.append((found.claude_dir / formerly.HELD, found.claude_dir / globalsettings.HELD))


def _plan_settings_files(found: Plan) -> None:
    """Each settings file, the user's and each project's, that holds a value under an old key: kept
    whole as it is now where git does not track it, named where it does."""
    files = [found.claude_dir / name for name in _SETTINGS_FILES]
    files += [project / ".claude" / name for project in found.projects for name in _SETTINGS_FILES]
    for path in (path for path in dict.fromkeys(files) if hostos.is_file(path)):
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
    olds = {formerly.environment_name(now): now for now in _NEW_ENVIRONMENT}
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, olds)) + r")(\w+)")
    lines = []
    for name in _SHELL_FILES:
        try:
            text = (home / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines += [f"{home / name}:{number}: {prefix}{rest} -> {olds[prefix]}{rest}"
                  for number, line in enumerate(text.splitlines(), 1)
                  for prefix, rest in dict.fromkeys(pattern.findall(line))]
    return lines


def _codex_plan(home: Path, given: str) -> Codex | None:
    """What Codex holds under the old name, or None where it holds nothing."""
    codex_home = codexinstall.codex_home(home)
    markets, plugins, state = _codex_config(codex_home)
    ids = [key for key in plugins if new_id(key)]
    files = [(codex_home / old, codex_home / new) for old, new in
             ((formerly.HELD, codexinstall.HELD), (formerly.CODEX_STATE, codexinstall.STATE))
             if hostos.exists(codex_home / old)]
    trust = [key for key in state if key.startswith(_OLD_TRUST)]
    gates = _old_gates(codex_home)
    registered = formerly.MARKETPLACE in markets
    if not any((registered, ids, files, gates, trust)):
        return None
    disabled = any(_off(plugins[key]) for key in ids)
    return Codex(codex_home, given or _codex_source(markets.get(formerly.MARKETPLACE)), registered, ids,
                 disabled, files, gates, trust)


def _off(entry: object) -> bool:
    """Whether a plugin's table in Codex's config switches it off."""
    return isinstance(entry, dict) and entry.get("enabled") is False


def _codex_source(entry: object) -> str | None:
    """The old marketplace's source in Codex, its repository renamed; None where it names none."""
    named = entry.get("source") if isinstance(entry, dict) else None
    return _renamed_path(_renamed_url(named)) if isinstance(named, str) and named else None


def _codex_config(codex_home: Path) -> tuple[dict, dict, dict]:
    """The `marketplaces`, `plugins` and `hooks.state` tables of Codex's config.toml."""
    try:
        config = manifests.toml((codex_home / "config.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        config = {}

    def table(where: dict, name: str) -> dict:
        found = where.get(name)
        return found if isinstance(found, dict) else {}

    return table(config, "marketplaces"), table(config, "plugins"), table(table(config, "hooks"), "state")


def _old_gates(codex_home: Path) -> bool:
    """Whether hooks.json holds a user hook that runs a gate through the 3.x launcher."""
    try:
        text = (codex_home / "hooks.json").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return f"{formerly.CODEX_LAUNCHER_DIR}/{codextrust.LAUNCHER}" in text.replace("\\\\", "/")


# -------------------------------------------------------------------------------- the words

def describe(found: Plan) -> list[str]:
    """Every item the move carries."""
    lines = [f"marketplace: {formerly.MARKETPLACE} -> {MARKETPLACE} (from {_added_from(found.source)})"
             ] if found.registered else []
    lines += [f"install: {install.said()}" for install in found.installs]
    lines += [f"data: {old} -> {new.name}" for old, new in found.data]
    lines += [f"held record: {old} -> {new.name}" for old, new in found.held]
    lines += [f"settings: {path}: " + "; ".join(rekeyed(copy.deepcopy(settings), settings, found.claude_dir,
                                                        found.given))
              for path, settings in found.settings.items()]
    lines += [f"project: {project}" for project in found.projects]
    return lines + (_describe_codex(found.codex) if found.codex else [])


def _describe_codex(cx: Codex) -> list[str]:
    lines = [f"codex: {', '.join(cx.ids) or 'no plugin'} -> {NEW_ID}" + (f", from {cx.source}" if cx.source else "")
             + ("; kept disabled" if cx.disabled else "")]
    lines += [f"codex held record: {old} -> {new.name}" for old, new in cx.files]
    lines += ["codex hooks: the gates of the 3.x launcher replaced by the new one's"] if cx.old_gates else []
    lines += [f"codex trust of the 3.x hooks taken out: {len(cx.trust)} key(s)"] if cx.trust else []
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
        common = _common_dir(project)
        folders = [common / name / sessions.SESSIONS_DIR
                   for name in dict.fromkeys((store.TIER_B_DIRNAME, formerly.STATE_DIRNAME))] if common else []
        found += [f"{project}: chat {record.session_id} (pid {record.pid})"
                  for folder in folders for record in _records(folder) if _running(record)]
    return found


def _common_dir(project: Path) -> Path | None:
    try:
        proc = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                              cwd=str(project), capture_output=True, text=True, timeout=30,
                              check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return Path(proc.stdout.strip()) if proc.returncode == 0 else None


def _records(folder: Path) -> list[sessions.SessionRecord]:
    records = []
    for path in sorted(folder.glob("*.json")):
        try:
            records.append(sessions.SessionRecord.from_dict(store.read_json(path, default=None)))
        except (TypeError, AttributeError):
            continue
    return records


def _running(record: sessions.SessionRecord) -> bool:
    return (isinstance(record.pid, int) and record.pid > 0 and not record.ended_at
            and time.time() - float(record.heartbeat_at or 0) < sessions.HEARTBEAT_DEAD_SECONDS
            and not sessions._from_an_earlier_boot(record)  # noqa: SLF001 - the reaper's own reading of a boot
            and hostos.pid_alive(record.pid))


def backup(found: Plan) -> Path:
    """A copy of every file and folder the move changes, under `~/.vibecode-bestway-move-<time>/`."""
    root = found.home / (BACKUP_PREFIX + time.strftime("%Y%m%d-%H%M%S"))
    while hostos.exists(root):
        root = root.with_name(root.name + "-1")
    plugins = found.claude_dir / "plugins"
    files = [plugins / "known_marketplaces.json", plugins / "installed_plugins.json", *found.settings,
             *(old for old, _new in found.held)]
    if found.codex:
        files += [found.codex.home / "config.toml", found.codex.home / "hooks.json",
                  *(old for old, _new in found.codex.files)]
    for path in (path for path in files if hostos.is_file(path)):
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
    new.mkdir(parents=True, exist_ok=True)
    for path in sorted(old.rglob("*")):
        target = new / path.relative_to(old)
        if hostos.is_dir(path) and not hostos.is_symlink(path):
            target.mkdir(parents=True, exist_ok=True)
        elif not os.path.lexists(target):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target, follow_symlinks=False)


def _carry_file(old: Path, new: Path) -> None:
    """`old` to `new`, unless `new` is there: then it is the newer and `old` goes."""
    if not os.path.lexists(new):
        shutil.copy2(old, new)
    old.unlink()


def _call(argv: list[str], cwd: str = "") -> tuple[bool, str]:
    """One CLI call, the CLI first in `argv`: whether it went through, and the line that says so."""
    try:
        proc = subprocess.run(argv, cwd=cwd or None, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=CALL_TIMEOUT, check=False,
                              stdin=subprocess.DEVNULL)
        code, said = proc.returncode, (proc.stdout + proc.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        code, said = -1, str(exc)
    where = f" (in {cwd})" if cwd else ""
    return code == 0, f"{Path(argv[0]).name} {' '.join(argv[1:])}{where} -> {'ok' if code == 0 else said[-300:] or code}"


def _has(directory: Path, install: Install) -> bool:
    """Whether the CLI lists `install` under its new id at its scope."""
    entries = _installed(directory).get(install.new)
    want = hostos.resolve(Path(install.project)) if install.project else None
    return any(entry.get("scope", "user") == install.scope
               and (want is None or hostos.resolve(Path(str(entry.get("projectPath") or "."))) == want)
               for entry in (entries if isinstance(entries, list) else ()) if isinstance(entry, dict))


def move(found: Plan) -> tuple[list[str], list[str]]:
    """Carry out `found`: (what was done, the manual line for each thing that was not)."""
    done: list[str] = []
    manual: list[str] = []
    moved = _move_claude(found, done, manual) if found.registered or found.installs or found.data else True
    if moved:
        _carry_settings(found, done, manual)
    else:
        manual.append("the settings files and the held record are left as they are, so the installed copy "
                      "keeps running: do the step above, then run this again")
    if found.codex:
        _move_codex(found.codex, found.home, done, manual)
    return done, manual


def _carry_settings(found: Plan, done: list[str], manual: list[str]) -> None:
    """The held record and every captured value under the new names: only once Claude Code has the
    plugin under them, or the copy still installed would read its switches gone."""
    for old, new in found.held:
        _carry_file(old, new)
        with_lock = old.with_name(formerly.HELD_LOCK)
        if hostos.exists(with_lock):
            with_lock.unlink()
        done.append(f"held record: {new}")
    for path, before in found.settings.items():
        _write_settings(path, before, found, done, manual)


def _write_settings(path: Path, before: dict, found: Plan, done: list[str], manual: list[str]) -> None:
    """One settings file with the values it held under old keys under the new ones, as it is now."""
    current = store.read_json(path, default=None)
    if not isinstance(current, dict):
        manual.append(f"{path} no longer parses: rename its keys by hand ({', '.join(before)})")
        return
    said = rekeyed(current, before, found.claude_dir, found.given)
    if said:
        store.atomic_write(path, json.dumps(current, indent=2, ensure_ascii=False) + "\n",
                           mode=path.stat().st_mode & 0o777, follow_symlink=True)
        done.append(f"settings: {path}: {len(said)} value(s) under the new keys")


def _move_claude(found: Plan, done: list[str], manual: list[str]) -> bool:
    """The Claude Code half: the new marketplace, the data, the installs, the old marketplace last.
    Whether the plugin is installed under the new name at every scope the old one had."""
    claude = shutil.which("claude")
    if not claude:
        manual.append("no `claude` on PATH: nothing moved in Claude Code; run this again where it is")
        return False
    if not found.new_registered:
        ok, line = _call([claude, "plugin", "marketplace", "add", _added_from(found.source)])
        done.append(line)
        if not ok:
            manual.append(f"claude plugin marketplace add {_added_from(found.source)}; then run this again")
            return False
    for old, new in found.data:
        _carry_tree(old, new)
        done.append(f"data: {old} -> {new}")
    if not _install_all(claude, found, done, manual):
        return False
    _keep_auto_update(found, done)
    if found.registered:
        ok, line = _call([claude, "plugin", "marketplace", "remove", formerly.MARKETPLACE])
        done.append(line)
        manual += [] if ok else [f"claude plugin marketplace remove {formerly.MARKETPLACE}"]
    return True


def _install_all(claude: str, found: Plan, done: list[str], manual: list[str]) -> bool:
    """Each install under its new id, from its project; whether every one is there. A project that is
    gone is said and passed over: there is nothing left there to install into."""
    for install in (i for i in found.installs if not _has(found.claude_dir, i)):
        if install.project and not hostos.is_dir(Path(install.project)):
            done.append(f"install: {install.said()}: the project is gone, so not installed there")
            continue
        done.append(_call([claude, "plugin", "install", install.new, "--scope", install.scope], install.project)[1])
    missing = _missing(found)
    manual += [f"claude plugin install {i.new} --scope {i.scope}" + (f" (in {i.project})" if i.project else "")
               for i in missing]
    manual += [f"the {formerly.MARKETPLACE} marketplace is kept until those are installed; then run this "
               "again"] if missing else []
    return not missing


def _missing(found: Plan) -> list[Install]:
    """The installs the CLI does not list, of those whose project is still there."""
    return [i for i in found.installs if not _has(found.claude_dir, i)
            and (not i.project or hostos.is_dir(Path(i.project)))]


def _keep_auto_update(found: Plan, done: list[str]) -> None:
    """The new marketplace updated on its own where the old one was."""
    path = found.claude_dir / "plugins" / "known_marketplaces.json"
    known = _json(path)
    entry = known.get(MARKETPLACE)
    if found.auto_update and isinstance(entry, dict) and "autoUpdate" not in entry:
        known[MARKETPLACE] = {**entry, "autoUpdate": True}
        store.atomic_write(path, json.dumps(known, indent=2) + "\n", mode=0o644)
        done.append(f"{MARKETPLACE}: auto-update on, as {formerly.MARKETPLACE} had it")


def _move_codex(cx: Codex, home: Path, done: list[str], manual: list[str]) -> None:
    """The Codex half: held settings carried, the plugin added under the new id (its sync replaces the
    3.x gates in hooks.json), its switch carried and the 3.x hooks' trust taken out, and only then
    the old plugin and marketplace removed."""
    for old, new in cx.files:
        _carry_file(old, new)
        done.append(f"codex: {old.name} -> {new.name}")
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
    manual += [] if synced["ok"] else ["codex: `vbw codex install` finishes what the lines above say did "
                                       "not go through"]
    _codex_settings(cx, codex, done, manual)
    done += [_call([codex, "plugin", "remove", old, "--json"])[1] for old in cx.ids]
    if cx.registered:
        ok, line = _call([codex, "plugin", "marketplace", "remove", formerly.MARKETPLACE, "--json"])
        done.append(line)
        manual += [] if ok else [f"codex plugin marketplace remove {formerly.MARKETPLACE}"]


def _codex_settings(cx: Codex, codex: str, done: list[str], manual: list[str]) -> None:
    """Through the app-server, the one writer of Codex's config: the plugin kept disabled where the old
    one was, and the trust Codex kept of each 3.x hook taken out."""
    quoted = codexinstall._quoted  # noqa: SLF001 - the app-server's key path, as codexinstall writes it
    edits = [{"keyPath": f"plugins.{quoted(NEW_ID)}.enabled", "value": False, "mergeStrategy": "replace"}
             ] if cx.disabled else []
    edits += [{"keyPath": f"hooks.state.{quoted(key)}", "value": None, "mergeStrategy": "replace"}
              for key in cx.trust]
    if not edits:
        return
    try:
        with codexinstall._opened(codex, CALL_TIMEOUT) as server:  # noqa: SLF001 - the one client
            server.call("config/batchWrite", {"edits": edits})
        done.append(f"codex config: {len(edits)} key(s) written")
    except (OSError, codextrust.NoAnswer) as exc:
        manual.append(f"codex config ({exc}): in {cx.home / 'config.toml'}"
                      + (f', set enabled = false under [plugins."{NEW_ID}"]' if cx.disabled else "")
                      + (f", take out the hooks.state entries starting {_OLD_TRUST}" if cx.trust else ""))


def run(dry_run: bool = False, force: bool = False, given: str = "", home: Path | None = None) -> int:
    """`vbw move-install`: say the plan, refuse while a chat runs, move, say what is left. The exit."""
    found = plan(home, given)
    head = f"vibecode-bestway: move-install, {formerly.MARKETPLACE} -> {MARKETPLACE}"
    if found.empty():
        _say(f"{head}: nothing to move", left(found))
        return 0
    _say(head + (" (dry run: nothing changes)" if dry_run else ""), describe(found) + left(found))
    if dry_run:
        print("Run it again without --dry-run, with every chat of Claude Code and Codex closed.")
        return 0
    running = [] if force else live_chats(found.projects)
    if running:
        _say("Refused: these chats are running; close them (or pass --force) and run this again:", running)
        return 1
    print(f"  backup: {backup(found)}")
    done, manual = move(found)
    _say("", [f"done: {line}" for line in done] + [f"BY HAND: {line}" for line in manual])
    return 1 if manual else 0


def _say(head: str, lines: list[str]) -> None:
    if head:
        print(head)
    for line in lines:
        print(f"  {line}")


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
