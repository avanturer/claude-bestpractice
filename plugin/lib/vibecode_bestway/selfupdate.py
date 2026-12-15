"""The plugin brings its own updates to disk (decision 0102), and takes `curated` back (0164).

Claude Code updates a marketplace that is not Anthropic's only once its auto-update is turned
on, and installs a plugin only when told to. The founder asked for neither step:

> я не хочу сам ничего выполнять все должно было обновиться в этом чате и всем соседним
> активным чатам

So a session's start or a user prompt, at most once in `INTERVAL`, sets off a detached process
that asks the CLI to refresh this marketplace, to update every plugin installed from it at a
scope this session can name, and to uninstall `curated` where a run of this installed it: the
skill packs left the marketplace with card 0105, and the marketplace's
`forceRemoveDeletedPlugins` takes the packs it brought. A chat already
running then gates on the new copy through `upgrade.handover`; what Claude Code loaded for it
itself waits for a new chat.

The same run updates Codex. Its stable user hooks launch the version in the cache on each call.
The installers register a local marketplace, so the two hosts share one fetch of the default clone.

Claude Code's own switches turn its updates off (`DISABLE_AUTOUPDATER`,
`DISABLE_UPDATES`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` without
`FORCE_AUTOUPDATE_PLUGINS`), as does this marketplace's `autoUpdate` set to false. Nothing
runs with `VIBECODE_BESTWAY_NO_SELF_UPDATE=1`, from a development checkout or with neither CLI.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from functools import cache
from pathlib import Path

from . import MARKETPLACE, PLUGIN, formerly, hostos, store, upgrade

INTERVAL = 15 * 60
# One CLI call that takes longer than this is waited on no further; the next start retries.
CALL_TIMEOUT = 300
CURATED = f"curated@{MARKETPLACE}"
NO_SELF_UPDATE = "VIBECODE_BESTWAY_NO_SELF_UPDATE"
STATE = "self-update.json"
INSTALLED = Path(".claude") / "plugins" / "installed_plugins.json"


def data_dir(home: Path | None = None) -> Path:
    """The plugin's directory that outlives its versions: `CLAUDE_PLUGIN_DATA`, which Claude
    Code sets for a plugin's hooks, else where it puts that directory."""
    named = os.environ.get("CLAUDE_PLUGIN_DATA")
    return Path(named) if named else (
        (home or Path.home()) / ".claude" / "plugins" / "data" / f"{PLUGIN}-{MARKETPLACE}")


# Claude Code's own switches that stop plugin updates, unless `FORCE_AUTOUPDATE_PLUGINS=1`.
CLAUDE_CODE_OFF = ("DISABLE_AUTOUPDATER", "DISABLE_UPDATES", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC")


def off(home: Path | None = None) -> str:
    """Why no update runs here, or empty when one may."""
    if formerly.getenv(NO_SELF_UPDATE) == "1":
        return f"{NO_SELF_UPDATE}=1"
    reason = _claude_off(home)
    if reason and reason != "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC":
        from . import codexinstall, codextrust

        if codexinstall.update_state(home) and codextrust.find(home):
            return ""
    return reason


def _claude_off(home: Path | None) -> str:
    forced = os.environ.get("FORCE_AUTOUPDATE_PLUGINS") == "1"
    switched = next((name for name in CLAUDE_CODE_OFF if os.environ.get(name)), "")
    if switched and not forced:
        return switched
    return _marketplace_off(home)


def _claude_dir(home: Path | None) -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or (home or Path.home()) / ".claude")


def _marketplace(home: Path | None) -> dict:
    known = store.read_json(_claude_dir(home) / "plugins" / "known_marketplaces.json")
    entry = known.get(MARKETPLACE) if isinstance(known, dict) else None
    return entry if isinstance(entry, dict) else {}


def _marketplace_off(home: Path | None) -> str:
    """Why the founder's settings keep this marketplace from updating, or empty."""
    if _marketplace(home).get("autoUpdate") is False:
        return f"known_marketplaces.{MARKETPLACE}.autoUpdate is false"
    settings = store.read_json(_claude_dir(home) / "settings.json", default={})
    known = settings.get("extraKnownMarketplaces") if isinstance(settings, dict) else None
    entry = known.get(MARKETPLACE) if isinstance(known, dict) else None
    off_here = isinstance(entry, dict) and entry.get("autoUpdate") is False
    return f"extraKnownMarketplaces.{MARKETPLACE}.autoUpdate is false" if off_here else ""


def installed(home: Path | None = None) -> dict[str, list[dict]]:
    """Each plugin of this marketplace the CLI has installed, with its install entries."""
    data = store.read_json(_claude_dir(home) / "plugins" / INSTALLED.name, default={})
    plugins = data.get("plugins") if isinstance(data, dict) else None
    return {name: [entry for entry in entries if isinstance(entry, dict)]
            for name, entries in (plugins.items() if isinstance(plugins, dict) else ())
            if name.endswith(f"@{MARKETPLACE}") and isinstance(entries, list)}


def plan(projects: list[Path], state: dict, home: Path | None = None) -> list[tuple[list[str], Path | None]]:
    """The CLI calls to make, in order, each with the directory it runs in.

    A plugin installed for a project is updated only from that project, which is the one
    place `--scope project` finds it; a project this session is not in waits for a session
    there. `curated`, where a run installed it for the user, is uninstalled: it is gone from the
    marketplace, so it is not updated.
    """
    here = {str(hostos.resolve(path)) for path in projects}
    found = installed(home)
    calls = [(["plugin", "marketplace", "update", MARKETPLACE], None)]
    calls += [call for name, entries in sorted(found.items()) if name != CURATED
              for entry in entries if (call := _update(name, entry, here))]
    if CURATED in found and state.get("curated_installed_at"):
        calls.append((["plugin", "uninstall", CURATED, "--scope", "user"], None))
    return calls


def _update(name: str, entry: dict, here: set[str]) -> tuple[list[str], Path | None] | None:
    """The call that updates one install of `name`, or None for a project this session is
    not in."""
    scope, project = entry.get("scope"), str(entry.get("projectPath") or "")
    if scope == "user":
        return ["plugin", "update", name, "--scope", "user"], None
    if scope in ("project", "local") and project and str(hostos.resolve(Path(project))) in here:
        return ["plugin", "update", name, "--scope", scope], Path(project)
    return None


def _stamp(home: Path | None) -> Path:
    # The hosts set CLAUDE_PLUGIN_DATA to different directories, even for the same user.
    return (home or Path.home()) / ".cache" / PLUGIN / "update-start.json"


def _recent(path: Path, now: float) -> bool:
    started = store.read_json(path)
    return isinstance(started, (float, int)) and 0 <= now - started < INTERVAL


def due(home: Path | None = None, now: float | None = None) -> bool:
    """Whether a run may start now, claimed for this process when it may: the last run's
    start is stamped under the lock, so two sessions starting together run one."""
    path = _stamp(home)
    moment = time.time() if now is None else now
    with contextlib.suppress(store.LockTimeout):
        with store.file_lock(path.with_suffix(".lock"), timeout=0):
            if not _recent(path, moment):
                store.write_json(path, moment)
                return True
    return False


def activity(ctx=None) -> None:
    """A warm prompt needs just the shared timestamp, even outside a repository."""
    with contextlib.suppress(OSError):
        if _recent(_stamp(None), time.time()) or not upgrade.installed_copy():
            return
        from . import worktree

        projects = [ctx.worktree_root, worktree.main_checkout(ctx)] if ctx else []
        if project := os.environ.get("CLAUDE_PROJECT_DIR"):
            projects.append(Path(project))
        start(projects)


def start(projects: list[Path], home: Path | None = None) -> None:
    """Set off a run in a process nobody waits on, when one is allowed and due.

    Only from a copy the CLI installed: a development checkout has no version directory, and
    an update run from it would replace what the founder is testing.
    """
    if not upgrade.installed_copy() or off(home) or not _a_cli(home) or not due(home):
        return
    library = Path(__file__).resolve().parent.parent
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; "
            "from vibecode_bestway import selfupdate; "
            "selfupdate.run([Path(p) for p in sys.argv[2:]])")
    with contextlib.suppress(OSError):
        subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", code, str(library), *map(str, projects)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


def default_clone(home: Path | None) -> Path:
    return (home or Path.home()) / f".{PLUGIN}"


def _refresh(clone: Path) -> bool:
    """Only the installer's clean main tracking the official origin. Never switch branches."""
    from .defects import REPORT_REPO

    if hostos.is_symlink(clone) or not hostos.is_dir(clone / ".git"):
        return False
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "LC_ALL": "C"}
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY"):
        env.pop(key, None)

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=clone, env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, errors="replace", timeout=CALL_TIMEOUT,
                              check=True).stdout.strip()

    def clean() -> bool:
        status = git("status", "--porcelain", "--branch", "--ahead-behind", "--untracked-files=normal")
        return bool(re.fullmatch(r"## main\.\.\.origin/main( \[behind [0-9]+\])?", status))

    if git("config", "--local", "--get-all", "remote.origin.url") != f"https://github.com/{REPORT_REPO}.git":
        return False
    if Path(git("rev-parse", "--show-toplevel")) != clone or not clean():
        return False
    git("fetch", "--quiet", "--no-tags", "--no-recurse-submodules", "origin", "main")
    if not clean():
        return False
    head, fetched = git("rev-parse", "HEAD", "FETCH_HEAD").splitlines()
    if head != fetched:
        git("merge", "--ff-only", "--no-overwrite-ignore", "--no-autostash", fetched)
    return True


def running_lock(home: Path | None, *, wait: bool):
    """Keep detached startup repairs and marketplace updates from replacing the cache together."""
    stamp = _stamp(home)
    store.ensure_dir(stamp.parent)
    return hostos.command_lock(stamp.with_suffix(".running"), wait=wait)


def run(projects: list[Path], home: Path | None = None) -> list[dict]:
    """A slow or offline CLI may outlast the interval. Never overlap it."""
    with contextlib.suppress(BlockingIOError):
        with running_lock(home, wait=False):
            return _run(projects, home)
    return []


def _claude_ready(home: Path | None, refresh: Callable[[], bool]) -> bool:
    if not installed(home) or _claude_off(home):
        return False
    source = _marketplace(home).get("source", {})
    if not isinstance(source, dict) or source.get("ref") or source.get("sha"):
        return False
    local = source.get("path")
    return not local or (Path(local) == default_clone(home) and refresh())


def _run(projects: list[Path], home: Path | None) -> list[dict]:
    """Make the calls `plan` names and keep what each answered; the record of a run."""
    claude = shutil.which("claude")
    path = data_dir(home) / STATE
    state = store.read_json(path, default={})
    state = state if isinstance(state, dict) else {}
    ran = []

    @cache
    def refresh() -> bool:
        try:
            return _refresh(default_clone(home))
        except (OSError, subprocess.SubprocessError) as exc:
            ran.append({"call": "update local marketplace", "exit": -1, "said": str(exc)})
            return False

    if claude and _claude_ready(home, refresh):
        for argv, cwd in plan(projects, state, home):
            ran.append(_call(claude, argv, cwd))
            if ran[-1]["exit"] and argv[1] == "marketplace":
                break
    codex = _codex(projects, home, refresh)
    with store.file_lock(path.with_suffix(".lock")):
        state = store.read_json(path, default={})
        state = _kept(state if isinstance(state, dict) else {}, ran, codex)
        store.write_json(path, {**state, "finished_at": time.time(), "ran": ran, "told": False})
    return ran


def _kept(state: dict, ran: list[dict], codex: dict | None) -> dict:
    """The state a run leaves: `curated` no longer marked once uninstalled, Codex's outcome named."""
    if any(r["exit"] == 0 and r["call"].startswith(f"plugin uninstall {CURATED}") for r in ran):
        state.pop("curated_installed_at", None)
    state.pop("codex", None)
    return {**state, "codex": "ok" if codex["ok"] else "not ok"} if codex is not None else state


def _a_cli(home: Path | None) -> bool:
    """Whether `claude` or `codex` is on this machine: a run has something to update."""
    from . import codextrust  # here: codextrust reads this module's CALL_TIMEOUT as it loads
    return shutil.which("claude") is not None or bool(codextrust.find(home))


def _codex(projects: list[Path], home: Path | None, refresh: Callable[[], bool]) -> dict | None:
    """The Codex half of a run: `codexinstall.update`'s outcome, None where nothing ran there."""
    from . import codexinstall  # here: it imports codextrust, which reads this module as it loads
    try:
        return codexinstall.update(projects, home, refresh)
    except (OSError, store.LockTimeout):
        return {"ok": False}


def _call(claude: str, argv: list[str], cwd: Path | None) -> dict:
    """One CLI call made, and what it answered."""
    try:
        proc = subprocess.run([claude, *argv], cwd=str(cwd) if cwd else None,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=CALL_TIMEOUT, check=False)
        said, code = (proc.stdout + proc.stderr).strip(), proc.returncode
    except (OSError, subprocess.TimeoutExpired) as exc:
        said, code = str(exc), -1
    return {"call": " ".join(argv), "exit": code, "said": said[-400:]}


def line(home: Path | None = None) -> str:
    """What the last run brought, once: the plugins it updated or installed. Empty when it
    brought nothing, or was already told."""
    path = data_dir(home) / STATE
    with store.file_lock(path.with_suffix(".lock")):
        state = store.read_json(path, default={})
        if not isinstance(state, dict) or state.get("told", True):
            return ""
        store.write_json(path, {**state, "told": True})
    brought = [r["call"].split()[2] for r in state.get("ran") or []
               if isinstance(r, dict) and r.get("exit") == 0
               and ("updated from" in str(r.get("said")) or "Successfully installed" in str(r.get("said")))]
    return f"\nvibecode-bestway updated itself: {', '.join(brought)}." if brought else ""


def summary(home: Path | None = None) -> str:
    """The last run, for `vbw status`: when it finished and each call's exit."""
    state = store.read_json(data_dir(home) / STATE, default={})
    if not isinstance(state, dict) or not state.get("finished_at"):
        return f"self-update: none run yet{f' ({off(home)})' if off(home) else ''}"
    calls = ", ".join(f"{r.get('call')} → {r.get('exit')}" for r in state.get("ran") or [])
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(float(state["finished_at"])))
    codex = f"; codex: {state['codex']}" if state.get("codex") else ""
    return f"self-update: {when}: {calls or 'nothing to run'}{codex}"
