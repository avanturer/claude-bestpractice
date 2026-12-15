"""Codex runs a plugin's hooks only once they are trusted, and the founder clicks nothing.

Codex 0.177 skips every plugin hook until its key is trusted at the hash of its current bytes,
and every hook of a project it does not trust. Trust written by hand into `config.toml` does not
take for plugin hooks (measured: the server also stores a trusted content hash only it
computes), so this asks Codex itself, through `codex app-server --listen stdio://` and its
JSON-RPC lines, as its own settings screen does:

  initialize {capabilities: {experimentalApi: true}}, then the notification initialized;
  hooks/list {cwds} -> each hook's key, currentHash and trustStatus;
  config/value/write {keyPath: "hooks.state", mergeStrategy: "upsert",
                      value: {<key>: {trusted_hash: <currentHash>}}} for our keys not yet trusted;
  config/value/write {keyPath: "projects", mergeStrategy: "upsert",
                      value: {<path>: {trust_level: "trusted"}}} for each repository named.

Only our hooks are touched: the gates the installer writes into `<CODEX_HOME>/hooks.json`, known by
their command naming the launcher and their source being that user layer (`our_user_hooks`: a
project's .codex/hooks.json, which a cloned repository writes, is never ours), and the plugin's own keys, which start
`vibecode-bestway@vibecode-bestway:` and which a Codex still holding a copy that registers its hooks
runs. Another plugin's hooks, and the founder's own, are the founder's call. Writes come after every read, hooks before projects, so
a codex that is missing, does not answer within `CALL_TIMEOUT`, or refuses a read leaves the
config as it was; `said` tells what was done and what was not. Which repositories to trust and
when to run is the installer's and the self-update's.
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import MARKETPLACE, PLUGIN, formerly, hostos, selfupdate

CALL_TIMEOUT = selfupdate.CALL_TIMEOUT
OURS = f"{PLUGIN}@{MARKETPLACE}:"
# The launcher every user hook of ours runs, in the plugin's data directory, and the two forms of its
# command: hooks/list answers `command`, or on Windows `commandWindows` in its place.
LAUNCHER = "codex-gate"
LAUNCHER_DIR = f"plugins/data/{PLUGIN}-{MARKETPLACE}"
_LAUNCHED = re.compile(r'^(?:& )?"(?P<path>[^"]+)" [a-z][a-z-]* --host=codex$')
# Where the Windows app names the CLI it ships (WindowsApps, not on PATH): an MCP server's env.
_CLI_PATH = re.compile(r"""^\s*CODEX_CLI_PATH\s*=\s*(?:'([^'\n]*)'|("(?:[^"\\\n]|\\.)*"))""", re.M)


class NoAnswer(Exception):
    """The app-server did not answer a call, refused it, or ended first."""


def find(home: Path | None = None) -> str | None:
    """The codex CLI: `codex` (codex.exe) on PATH; on Windows else the app's `CODEX_CLI_PATH`,
    from the environment or from `config.toml`."""
    found = shutil.which("codex")
    if found or not hostos.windows():
        return found
    named = os.environ.get("CODEX_CLI_PATH", "") or _app_cli_path(home)
    return named if named and hostos.is_file(named) else None


def _app_cli_path(home: Path | None) -> str:
    """`CODEX_CLI_PATH` as the app wrote it into `config.toml`, or empty."""
    config = _codex_home(home) / "config.toml"
    try:
        hit = _CLI_PATH.search(config.read_text(encoding="utf-8"))
        return (hit.group(1) if hit.group(1) is not None else json.loads(hit.group(2))) if hit else ""
    except (OSError, UnicodeDecodeError, ValueError):
        return ""


def launched(command: object) -> bool:
    """Whether a hook's command runs a gate through our launcher, in either form: the one in our data
    directory, or the one 3.x put in its own, whose hooks a sync replaces."""
    found = _LAUNCHED.match(command) if isinstance(command, str) else None
    path = found["path"].replace("\\", "/") if found else ""
    return path.endswith(tuple(f"/{folder}/{LAUNCHER}{suffix}" for folder in (LAUNCHER_DIR, formerly.CODEX_LAUNCHER_DIR)
                               for suffix in ("", ".cmd")))


def our_user_hooks(hooks: list[dict], home: Path | None = None) -> list[dict]:
    """The listed hooks that are ours in the founder's own hooks.json: the command runs our launcher
    and the source is the user layer. A project's .codex/hooks.json is listed too, and a cloned
    repository can name a launcher of the same name there: never ours."""
    mine = os.path.normcase(os.path.abspath(_codex_home(home) / "hooks.json"))
    return [hook for hook in hooks if launched(hook.get("command")) and (
        str(hook.get("source", "")).lower() == "user"
        or (isinstance(hook.get("sourcePath"), str)
            and os.path.normcase(os.path.abspath(hook["sourcePath"])) == mine))]


def _codex_home(home: Path | None) -> Path:
    return Path(os.environ.get("CODEX_HOME") or (home or Path.home()) / ".codex")


def listed(codex: str, cwds: list[Path], timeout: float = CALL_TIMEOUT) -> list[dict]:
    """Every hook Codex lists for `cwds`, as hooks/list answers it; NoAnswer where it does not."""
    try:
        server = _Server(codex, timeout)
    except OSError as exc:
        raise NoAnswer(f"could not start {codex} app-server ({exc})") from exc
    try:
        server.call("initialize", {"clientInfo": {"name": PLUGIN, "title": PLUGIN, "version": "0"},
                                   "capabilities": {"experimentalApi": True}})
        server.notify("initialized")
        return _hooks(server.call("hooks/list", {"cwds": [str(cwd) for cwd in cwds]}))
    finally:
        server.end()


def project_key(repo: Path) -> str:
    """The key Codex looks a project up by: the path, lowercased on Windows, as Codex does."""
    path = hostos.realpath(repo)
    return path.lower() if hostos.windows() else path


def trust(repos: list[Path], codex: str | None = None, timeout: float = CALL_TIMEOUT,
          home: Path | None = None, *, trust_projects: bool = True) -> dict:
    """Trust this plugin's hooks at their current hash. Only an install also trusts projects.

    Returns {"codex", "hooks": keys trusted now, "projects": keys trusted now, "ok", "said"}.
    """
    codex = codex or find(home)
    done: dict = {"codex": codex, "hooks": [], "projects": [], "ok": False}
    if not codex:
        return {**done, "said": "codex trust: no codex on PATH (nor the app's CODEX_CLI_PATH); "
                                "nothing changed"}
    try:
        server = _Server(codex, timeout)
    except OSError as exc:
        return {**done, "said": f"codex trust: could not start {codex} app-server ({exc}); nothing changed"}
    try:
        server.call("initialize", {"clientInfo": {"name": PLUGIN, "title": PLUGIN, "version": "0"},
                                   "capabilities": {"experimentalApi": True}})
        server.notify("initialized")
        stale = _stale(server.call("hooks/list", {"cwds": [str(repo) for repo in repos]}), home)
        if stale:
            server.call("config/value/write", {"keyPath": "hooks.state", "mergeStrategy": "upsert",
                                               "value": stale})
            done["hooks"] = sorted(stale)
        if trust_projects and repos:
            done["projects"] = _trust_projects(server, repos)
        return {**done, "ok": True, "said": f"codex trust: {_tally(done)}"}
    except NoAnswer as exc:
        left = "nothing changed" if not done["hooks"] else f"{_tally(done)}, projects not"
        return {**done, "said": f"codex trust: {exc}; {left}"}
    finally:
        server.end()


def _trust_projects(server: _Server, repos: list[Path]) -> list[str]:
    projects = {project_key(repo): {"trust_level": "trusted"} for repo in repos}
    server.call("config/value/write", {"keyPath": "projects", "mergeStrategy": "upsert", "value": projects})
    return sorted(projects)


def _stale(answer: object, home: Path | None = None) -> dict:
    """Our hooks Codex does not trust at their current hash, as the hooks.state upsert names them."""
    hooks = _hooks(answer)
    ours = [hook for hook in hooks if str(hook.get("key", "")).startswith(OURS)] + our_user_hooks(hooks, home)
    return {hook["key"]: {"trusted_hash": hook["currentHash"]} for hook in ours
            if isinstance(hook.get("currentHash"), str)
            and hook["currentHash"] and str(hook.get("trustStatus", "")).lower() != "trusted"}


def _hooks(listed: object) -> list[dict]:
    """Every hook hooks/list answered, over all the cwds it was asked about."""
    entries = listed.get("data") if isinstance(listed, dict) else None
    entries = [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else []
    return [hook for entry in entries for hook in entry.get("hooks") or [] if isinstance(hook, dict)]


def _tally(done: dict) -> str:
    return f"{len(done['hooks'])} hook(s) of {PLUGIN}@{MARKETPLACE} trusted, " \
           f"{len(done['projects'])} project(s) trusted"


class _Server:
    """One `codex app-server` on stdio: requests out as JSON lines, answers matched by id."""

    def __init__(self, codex: str, timeout: float) -> None:
        self.timeout = timeout
        self.last = 0
        self.answers: queue.Queue = queue.Queue()
        self.proc = subprocess.Popen(
            [codex, "app-server", "--listen", "stdio://"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        with contextlib.suppress(OSError, ValueError):
            for raw in self.proc.stdout:
                with contextlib.suppress(ValueError):
                    message = json.loads(raw)
                    if isinstance(message, dict) and ("result" in message or "error" in message):
                        self.answers.put(message)
        self.answers.put(None)

    def _send(self, message: dict) -> None:
        try:
            self.proc.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
            self.proc.stdin.flush()
        except (OSError, ValueError) as exc:
            raise NoAnswer(f"codex app-server took no {message.get('method')} ({exc})") from exc

    def notify(self, method: str) -> None:
        self._send({"method": method})

    def call(self, method: str, params: dict) -> object:
        self.last += 1
        self._send({"id": self.last, "method": method, "params": params})
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                message = self.answers.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                raise NoAnswer(f"codex app-server did not answer {method} within {self.timeout:g} s") from None
            if message is None:
                self.answers.put(None)
                raise NoAnswer(f"codex app-server ended before it answered {method}")
            if message.get("id") != self.last:
                continue
            if "error" in message:
                raise NoAnswer(f"codex app-server refused {method}: {json.dumps(message['error'])[:300]}")
            return message.get("result")

    def end(self) -> None:
        """Its input closed, which ends the server, killed past two seconds, and only then its output
        closed: the reader holds that pipe until the server is gone."""
        with contextlib.suppress(OSError, ValueError):
            self.proc.stdin.close()
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError):
                self.proc.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.proc.wait(timeout=2)
        if self.proc.poll() is not None:
            with contextlib.suppress(OSError, ValueError):
                self.proc.stdout.close()
