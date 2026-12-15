"""Card 0304: an update of the plugin leaves every open Codex chat gated, because Codex trusts what
never changes.

Codex 0.177.4 trusts a plugin's hooks by the hash of the whole plugin directory, snapshotted per
thread, so every update left each open chat refusing every tool call (PreToolUse is onFailure:
block) until Codex restarted. A hook in CODEX_HOME/hooks.json is trusted by its declaration alone
(event, matcher, handler with its command: codex-rs/hooks/src/engine/discovery.rs:1047-1072), so the
sync writes the gates there, each command calling one launcher that lives outside the versioned
cache (<CODEX_HOME>/plugins/data/vibecode-bestway-vibecode-bestway/codex-gate, which Codex's own
uninstall leaves: core-plugins/src/store.rs:343) and runs the gate of the version Codex loads.

A fake codex here answers the CLI calls and the app-server lines the installer makes, as 0.177.4
does: `hooks/list` lists CODEX_HOME/hooks.json under Codex's keys (<path>:<event>:<group>:<handler>,
hooks/src/lib.rs:126-135) at a hash of the declaration, trusted where config's hooks.state holds that
hash; `plugin add` installs the marketplace's version into plugins/cache and drops the others
(store.rs:648-655); `plugin remove` deletes plugins/cache/<marketplace>/<plugin> only.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, FAKE_CODEX_CONFIG, REPO_ROOT

from vibecode_bestway import codexinstall, hostos, manifests

PLUGIN = REPO_ROOT / "plugin"
TEMPLATE = PLUGIN / "hooks" / "codex.json"
CODEX_MANIFEST = PLUGIN / ".codex-plugin" / "plugin.json"
ROLES = PLUGIN / "codex" / "agents"
DATA = Path("plugins") / "data" / "vibecode-bestway-vibecode-bestway"
CACHE = Path("plugins") / "cache" / "vibecode-bestway" / "vibecode-bestway"
TEMPLATE_GATE = re.compile(r'^"\$\{CLAUDE_PLUGIN_ROOT\}/bin/(?P<gate>[a-z][a-z-]*)" --host=codex$')
POSIX = re.compile(r'^"(?P<launcher>[^"]+)" (?P<gate>[a-z][a-z-]*) --host=codex$')
WINDOWS = re.compile(r'^& "(?P<launcher>[^"]+\.cmd)" (?P<gate>[a-z][a-z-]*) --host=codex$')
COMMANDS = ("command", "commandWindows")

FAKE_CODEX = r'''#!{python}
import hashlib, json, os, shutil, sys
from pathlib import Path

here = Path(__file__).resolve().parent
config_path = here / "config.json"
codex_home = Path(os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex"))
base = codex_home / "plugins" / "cache" / "vibecode-bestway" / "vibecode-bestway"
LABELS = {"PreToolUse": "pre_tool_use", "PermissionRequest": "permission_request",
          "PostToolUse": "post_tool_use", "PreCompact": "pre_compact", "PostCompact": "post_compact",
          "SessionStart": "session_start", "SessionEnd": "session_end",
          "UserPromptSubmit": "user_prompt_submit", "SubagentStart": "subagent_start",
          "SubagentStop": "subagent_stop", "Stop": "stop"}

''' + FAKE_CODEX_CONFIG + r'''

def user_hooks():
    path = codex_home / "hooks.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    state = (config().get("hooks") or {}).get("state") or {}
    listed = []
    for event, groups in (data.get("hooks") or {}).items():
        for gi, group in enumerate(groups):
            for hi, handler in enumerate(group.get("hooks") or []):
                normal = {k: v for k, v in handler.items() if k != "commandWindows"}
                identity = {"event_name": LABELS[event], "matcher": group.get("matcher"), "hooks": [normal]}
                digest = "sha256:" + hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
                key = f"{path}:{LABELS[event]}:{gi}:{hi}"
                held = (state.get(key) or {}).get("trusted_hash")
                listed.append({"key": key, "eventName": event[0].lower() + event[1:],
                               "handlerType": "command", "command": handler.get("command"),
                               "matcher": group.get("matcher"), "sourcePath": str(path),
                               "source": "user", "pluginId": None, "isManaged": False,
                               "enabled": True, "currentHash": digest,
                               "trustStatus": "trusted" if held == digest else "modified" if held else "untrusted"})
    return listed

def install():
    market = here / "market.txt"
    version = market.read_text().strip() if market.exists() else "3.8.2"
    source = here / "market" / version
    if source.is_dir():
        base.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(base / version, ignore_errors=True)
        shutil.copytree(source, base / version)
        for other in base.iterdir():
            if other.is_dir() and other.name != version:
                shutil.rmtree(other)
    return version

args = sys.argv[1:]
with open(here / "calls.jsonl", "a", encoding="utf-8") as calls:
    calls.write(json.dumps(args) + "\n")
if args[:2] == ["plugin", "add"]:
    print(json.dumps({"pluginId": args[2], "version": install()}))
elif args[:3] == ["plugin", "marketplace", "upgrade"]:
    install()
    print(json.dumps({"upgradedRoots": [], "errors": []}))
elif args[:2] == ["plugin", "remove"]:
    shutil.rmtree(base, ignore_errors=True)
    print(json.dumps({"pluginId": args[2]}))
elif args[:2] == ["plugin", "marketplace"]:
    print(json.dumps({"marketplaceName": "vibecode-bestway", "alreadyAdded": False}))
elif args[:2] == ["plugin", "list"]:
    print(json.dumps({"installed": [], "available": []}))
elif args[:1] == ["app-server"]:
    serve(lambda method, params: {"data": [{"cwd": c, "hooks": user_hooks(), "warnings": [], "errors": []}
                                           for c in params["cwds"]]} if method == "hooks/list" else None,
          codex_home / "config.toml")
else:
    sys.exit(2)
'''

# A gate of a fake installed copy: says who ran it and with what, then answers as told.
FAKE_GATE = r'''#!{python}
import json, os, sys
from pathlib import Path
log = os.environ.get("FAKE_GATE_LOG")
if log:
    with open(log, "a", encoding="utf-8") as out:
        out.write(json.dumps({"gate": Path(__file__).name, "version": Path(__file__).resolve().parents[1].name,
                              "root": os.environ.get("CLAUDE_PLUGIN_ROOT"),
                              "data": os.environ.get("CLAUDE_PLUGIN_DATA"),
                              "argv": sys.argv[1:], "stdin": sys.stdin.read()}) + "\n")
sys.stdout.write(os.environ.get("FAKE_GATE_SAY", ""))
sys.exit(int(os.environ.get("FAKE_GATE_EXIT", "0")))
'''

FOUNDERS_CONFIG = {"model": "gpt-6.3-astra", "model_reasoning_effort": "high", "approval_policy": "never",
                   "features": {"code_mode": True}, "notify": ["app"]}
FOUNDERS_HOOKS = {
    "description": "the founder's own hooks",
    "hooks": {
        "PreToolUse": [{"matcher": "^Bash$", "hooks": [
            {"type": "command", "command": "echo founder-pre", "timeout": 5}]}],
        "Stop": [{"hooks": [{"type": "command", "command": "echo founder-stop"}]}],
    },
}


def template() -> list[tuple[str, str | None, dict, str]]:
    """(event, matcher, the handler but its commands, gate) for every handler of the template."""
    data = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    out = []
    for event, groups in data["hooks"].items():
        for group in groups:
            for handler in group["hooks"]:
                gate = TEMPLATE_GATE.match(handler["command"])["gate"]
                out.append((event, group.get("matcher"), {k: v for k, v in handler.items() if k not in COMMANDS}, gate))
    return out


def gates() -> list[str]:
    return sorted({gate for *_, gate in template()})


def make_copy(root: Path, version: str, registers_hooks: bool = False) -> Path:
    """An installed copy of the plugin as Codex caches it: its manifests and a fake of every gate."""
    copy = root / version
    (copy / ".codex-plugin").mkdir(parents=True)
    (copy / ".claude-plugin").mkdir(parents=True)
    manifest = {"name": "vibecode-bestway", "version": version, "skills": "./skills/"}
    if registers_hooks:
        manifest["hooks"] = "./hooks/codex.json"
        (copy / "hooks").mkdir()
        shutil.copy(TEMPLATE, copy / "hooks" / "codex.json")
    (copy / ".codex-plugin" / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    (copy / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "vibecode-bestway", "version": version}),
                                                       encoding="utf-8")
    (copy / "bin").mkdir()
    for gate in gates():
        path = copy / "bin" / gate
        path.write_text(FAKE_GATE.replace("{python}", sys.executable), encoding="utf-8")
        path.chmod(0o755)
    return copy


@unittest.skipIf(hostos.windows(), "the fake codex and the launcher run as POSIX scripts here")
class CodexHomeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home dir"
        self.codex_home = self.home / ".codex"
        self.codex_home.mkdir(parents=True)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.repo = self.root / "Game Repo"
        self.repo.mkdir()
        codex = self.bin / "codex"
        codex.write_text(FAKE_CODEX.replace("{python}", sys.executable), encoding="utf-8")
        codex.chmod(0o755)
        self.market("3.8.2")
        self.config(FOUNDERS_CONFIG)
        self.log = self.root / "ran.jsonl"
        env = mock.patch.dict(os.environ, {"PATH": f"{self.bin}{os.pathsep}/usr/bin:/bin",
                                           "CODEX_HOME": str(self.codex_home),
                                           codexinstall.NO_CODEX_INSTALL: ""})
        env.start()
        self.addCleanup(env.stop)

    # --- the machine
    def market(self, version: str, registers_hooks: bool = False) -> None:
        """The version the marketplace holds, which the next `plugin add` installs."""
        (self.bin / "market.txt").write_text(version)
        if not (self.bin / "market" / version).exists():
            make_copy(self.bin / "market", version, registers_hooks)

    def config(self, data: dict | None = None) -> dict:
        path = self.bin / "config.json"
        if data is not None:
            path.write_text(json.dumps(data), encoding="utf-8")
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def hooks_file(self) -> Path:
        return self.codex_home / "hooks.json"

    def hooks(self) -> dict:
        return json.loads(self.hooks_file().read_text(encoding="utf-8"))

    def launcher(self) -> Path:
        return self.codex_home / DATA / "codex-gate"

    def cache(self) -> Path:
        return self.codex_home / CACHE

    def sync(self, **kw) -> dict:
        return codexinstall.sync([self.repo], origin="avanturer/vibecode-bestway", home=self.home,
                                 timeout=30, **kw)

    def listed(self) -> list[dict]:
        """What the fake app-server answers hooks/list now."""
        lines = [json.dumps({"id": 1, "method": "initialize", "params": {}}),
                 json.dumps({"method": "initialized"}),
                 json.dumps({"id": 2, "method": "hooks/list", "params": {"cwds": [str(self.repo)]}})]
        proc = subprocess.run([str(self.bin / "codex"), "app-server", "--listen", "stdio://"],
                              input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=60)
        answer = next(json.loads(line) for line in proc.stdout.splitlines() if json.loads(line).get("id") == 2)
        return answer["result"]["data"][0]["hooks"]

    # --- what the sync wrote
    def ours(self) -> list[tuple[str, int, str | None, dict]]:
        """(event, group index, matcher, handler) for each handler of ours in hooks.json: its command
        calls the launcher."""
        if not self.hooks_file().exists():
            return []
        out = []
        for event, groups in (self.hooks().get("hooks") or {}).items():
            for index, group in enumerate(groups):
                for handler in group.get("hooks") or []:
                    found = POSIX.match(str(handler.get("command", "")))
                    if found and Path(found["launcher"]) == self.launcher():
                        out.append((event, index, group.get("matcher"), handler))
        return out

    def our_keys(self) -> set[str]:
        return {hook["key"] for hook in self.listed()
                if (found := POSIX.match(str(hook["command"]))) and Path(found["launcher"]) == self.launcher()}

    def run_command(self, command: str, payload: dict | None = None, **env: str) -> subprocess.CompletedProcess:
        """One hooks.json command, started as Codex starts it on POSIX."""
        return subprocess.run(["sh", "-c", command], input=json.dumps(payload or {"hook_event_name": "x"}),
                              capture_output=True, text=True, cwd=str(self.repo), timeout=60,
                              env={**os.environ, "FAKE_GATE_LOG": str(self.log), **env})

    def ran(self) -> list[dict]:
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []


class TestTheSyncWritesTheGatesAsUserHooks(CodexHomeCase):
    def test_every_gate_of_the_template_is_a_user_hook_calling_one_launcher(self):
        done = self.sync()

        self.assertTrue(done["ok"], done["said"])
        ours = self.ours()
        self.assertEqual(sorted((event, matcher, json.dumps(rest, sort_keys=True), gate)
                                for event, matcher, rest, gate in template()),
                         sorted((event, matcher, json.dumps({k: v for k, v in handler.items() if k not in COMMANDS},
                                                            sort_keys=True), POSIX.match(handler["command"])["gate"])
                                for event, _index, matcher, handler in ours),
                         "hooks.json does not hold every handler of plugin/hooks/codex.json as ours")
        for event, _index, _matcher, handler in ours:
            windows = WINDOWS.match(str(handler.get("commandWindows", "")))
            self.assertIsNotNone(windows, 'commandWindows is not & "<launcher>.cmd" <gate> --host=codex')
            self.assertEqual(POSIX.match(handler["command"])["gate"], windows["gate"])
            self.assertEqual(f"{self.launcher()}.cmd", windows["launcher"])
        self.assertTrue(os.access(self.launcher(), os.X_OK), "the launcher is not there, executable")
        self.assertTrue(Path(f"{self.launcher()}.cmd").is_file(), "no launcher for PowerShell")
        self.assertNotIn(str(self.cache()), str(self.launcher()))

    def test_the_founders_entries_stay_where_they_were_and_a_second_sync_adds_nothing(self):
        self.hooks_file().write_text(json.dumps(FOUNDERS_HOOKS, indent=2), encoding="utf-8")

        self.sync()
        first = self.ours()
        self.sync()

        data = self.hooks()
        self.assertEqual(FOUNDERS_HOOKS["description"], data.get("description"))
        for event, groups in FOUNDERS_HOOKS["hooks"].items():
            self.assertEqual(groups, data["hooks"][event][:len(groups)])
        self.assertTrue(first, "the first sync wrote no entry of ours")
        self.assertEqual(first, self.ours(), "the second sync changed or added entries of ours")
        self.assertEqual(len(template()), len(self.ours()))

    def test_a_hooks_file_that_is_not_json_is_left_as_it_is(self):
        broken = '{"hooks": {"Stop": [ the founder was editing this\n'
        self.hooks_file().write_text(broken, encoding="utf-8")

        done = self.sync()

        self.assertEqual(broken, self.hooks_file().read_text(encoding="utf-8"))
        self.assertFalse(done["ok"], done["said"])
        self.assertIn("hooks.json", "\n".join(done["said"]))

    def test_a_hooks_file_kept_as_a_link_stays_a_link_and_keeps_its_words(self):
        """Card 0307: a dotfile manager keeps hooks.json as a link into its own repository. The sync
        and the remove replaced the link with a plain file, and wrote non-ASCII as \\uXXXX."""
        kept = self.root / "dotfiles" / "hooks.json"
        kept.parent.mkdir()
        founders = {**FOUNDERS_HOOKS, "description": "хуки основателя"}
        kept.write_text(json.dumps(founders, ensure_ascii=False), encoding="utf-8")
        self.hooks_file().symlink_to(kept)

        self.assertTrue(self.sync()["ok"])
        self.assertTrue(self.hooks_file().is_symlink(), "the sync replaced the link")
        self.assertIn("хуки основателя", kept.read_text(encoding="utf-8"))
        self.assertEqual(len(template()), len(self.ours()))

        codexinstall.remove(home=self.home, timeout=30)
        self.assertTrue(self.hooks_file().is_symlink(), "the remove replaced the link")
        self.assertEqual(founders, json.loads(kept.read_text(encoding="utf-8")))
        self.assertIn("хуки основателя", kept.read_text(encoding="utf-8"))

    def test_the_sync_trusts_exactly_our_entries(self):
        self.hooks_file().write_text(json.dumps(FOUNDERS_HOOKS), encoding="utf-8")

        done = self.sync()

        self.assertTrue(done["ok"], done["said"])
        listed = {hook["key"]: hook for hook in self.listed()}
        ours = self.our_keys()
        self.assertEqual(len(template()), len(ours))
        state = (self.config().get("hooks") or {}).get("state") or {}
        for key in ours:
            self.assertEqual("trusted", listed[key]["trustStatus"])
        for key in set(listed) - ours:
            self.assertNotIn(key, state, "the sync trusted a hook of the founder's")


class TestAnUpdateChangesNothingCodexTrusts(CodexHomeCase):
    def test_after_an_update_the_entries_are_the_same_and_still_trusted(self):
        self.sync()
        entries, state = self.ours(), (self.config().get("hooks") or {}).get("state")
        self.assertTrue(entries, "the sync wrote no entry of ours")

        self.market("3.9.0")
        self.sync(upgrade=True)

        self.assertEqual(entries, self.ours())
        self.assertEqual(state, (self.config().get("hooks") or {}).get("state"))
        self.assertEqual({"trusted"}, {hook["trustStatus"] for hook in self.listed() if hook["key"] in self.our_keys()})
        self.assertEqual(["3.9.0"], sorted(p.name for p in self.cache().iterdir()))


class TestTheLauncherRunsTheVersionCodexLoads(CodexHomeCase):
    def setUp(self):
        super().setUp()
        self.sync()

    def command(self, event: str) -> str:
        found = [handler["command"] for named, _i, _m, handler in self.ours() if named == event]
        self.assertTrue(found, f"no entry of ours for {event}")
        return found[0]

    def test_each_command_runs_its_gate_from_the_installed_copy_with_what_codex_gave_a_plugin_hook(self):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}}

        proc = self.run_command(self.command("PreToolUse"), payload, FAKE_GATE_SAY='{"ok": 1}', FAKE_GATE_EXIT="2")

        self.assertEqual(2, proc.returncode, proc.stderr)
        self.assertEqual('{"ok": 1}', proc.stdout)
        [ran] = self.ran()
        self.assertEqual(("pre-tool", "3.8.2"), (ran["gate"], ran["version"]))
        self.assertEqual((self.cache() / "3.8.2").resolve(), Path(ran["root"]).resolve())
        self.assertEqual((self.codex_home / DATA).resolve(), Path(ran["data"]).resolve())
        self.assertEqual("--host=codex", ran["argv"][-1])
        self.assertEqual(payload, json.loads(ran["stdin"]))

    def test_a_newer_version_is_run_without_a_new_sync_and_versions_compare_as_numbers(self):
        make_copy(self.cache(), "3.9.0")
        make_copy(self.cache(), "3.10.0")

        proc = self.run_command(self.command("Stop"))

        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([("evidence-gate", "3.10.0")], [(r["gate"], r["version"]) for r in self.ran()])

    def test_with_the_plugin_removed_from_codex_every_command_exits_0_and_says_nothing(self):
        commands = [handler["command"] for *_rest, handler in self.ours()]
        self.assertTrue(commands, "the sync wrote no entry of ours")
        hostos.remove_tree(self.cache())

        for command in commands:
            proc = self.run_command(command)
            self.assertEqual((0, "", ""), (proc.returncode, proc.stdout, proc.stderr))
        self.assertEqual([], self.ran())

    def test_a_copy_that_registers_its_own_hooks_is_not_run_a_second_time(self):
        hostos.remove_tree(self.cache())
        make_copy(self.cache(), "3.8.0", registers_hooks=True)

        proc = self.run_command(self.command("PreToolUse"))

        self.assertEqual((0, ""), (proc.returncode, proc.stdout))
        self.assertEqual([], self.ran(), "a 3.8.0 copy's gate ran from the user hook beside its own plugin hook")


FALLBACK_HOOKS = [("falls back to hooks/hooks.json", PLUGIN / "hooks" / "hooks.json")]


def loaded_from_paths(paths: list[str]) -> list:
    """The events of the hooks files a manifest names by path; none under ./ is the legacy file."""
    named = [item for item in paths if item.startswith("./")]
    if not named:
        return FALLBACK_HOOKS
    return [event for item in named
            for event in json.loads((PLUGIN / item).read_text(encoding="utf-8")).get("hooks") or {}]


class TestTheCodexManifestRegistersNoHook(unittest.TestCase):
    def loaded(self, manifest: dict) -> list:
        """The hook events Codex 0.177.4 loads from this plugin (core-plugins loader.rs:1195-1260,
        manifest.rs:150-158 and 407-430): a manifest with no `hooks` (or one naming no path) is a
        legacy one, read from hooks/hooks.json."""
        hooks = manifest.get("hooks")
        hooks = [hooks] if isinstance(hooks, (str, dict)) else hooks if isinstance(hooks, list) else []
        kinds = {type(item) for item in hooks}
        if kinds == {str}:
            return loaded_from_paths(hooks)
        if kinds == {dict}:
            return [event for item in hooks for event in item.get("hooks") or {}]
        return FALLBACK_HOOKS

    def test_codex_loads_no_hook_of_the_plugin_and_still_its_skills_and_servers(self):
        manifest = json.loads(CODEX_MANIFEST.read_text(encoding="utf-8"))

        self.assertEqual([], self.loaded(manifest))
        self.assertTrue((PLUGIN / manifest["skills"]).is_dir())
        self.assertTrue((PLUGIN / manifest["mcpServers"]).is_file())


class TestRemoveTakesOutOursAndLeavesTheFounders(CodexHomeCase):
    def test_our_entries_and_their_trust_go_and_the_founders_stay(self):
        launcher = self.launcher()
        ours = {}
        for event, matcher, rest, gate in template():
            group = {"hooks": [{**rest, "command": f'"{launcher}" {gate} --host=codex',
                                "commandWindows": f'& "{launcher}.cmd" {gate} --host=codex'}]}
            ours.setdefault(event, []).append({"matcher": matcher, **group} if matcher is not None else group)
        written = {"description": FOUNDERS_HOOKS["description"], "hooks": {
            event: FOUNDERS_HOOKS["hooks"].get(event, []) + ours.get(event, [])
            for event in {*FOUNDERS_HOOKS["hooks"], *ours}}}
        self.hooks_file().write_text(json.dumps(written), encoding="utf-8")
        founders_key = f"{self.hooks_file()}:pre_tool_use:0:0"
        state = {hook["key"]: {"trusted_hash": hook["currentHash"]} for hook in self.listed()}
        self.assertIn(founders_key, state)
        self.config({**FOUNDERS_CONFIG, "hooks": {"state": state}})

        done = codexinstall.remove(home=self.home, timeout=30)

        self.assertTrue(done["ok"], done["said"])
        data = self.hooks()
        self.assertEqual(FOUNDERS_HOOKS["description"], data.get("description"))
        self.assertEqual(FOUNDERS_HOOKS["hooks"], {event: groups for event, groups in data["hooks"].items() if groups})
        self.assertEqual({founders_key: state[founders_key], f"{self.hooks_file()}:stop:0:0":
                          state[f"{self.hooks_file()}:stop:0:0"]},
                         (self.config().get("hooks") or {}).get("state"))


    def test_our_trust_is_taken_out_when_codex_printed_its_path_in_the_long_form(self):
        """Card 0308: Codex on Windows may name hooks.json \\\\?\\C:\\..., and the remove compared it with
        the path it reads, so our trust keys were left in config.toml."""
        self.sync()
        config = self.config()
        state = config["hooks"]["state"]
        config["hooks"]["state"] = {("\\\\?\\" + key if key.startswith(str(self.hooks_file())) else key): value
                                    for key, value in state.items()}
        self.assertTrue(any(key.startswith("\\\\?\\") for key in config["hooks"]["state"]))
        self.config(config)

        codexinstall.remove(home=self.home, timeout=30)

        self.assertEqual({}, (self.config().get("hooks") or {}).get("state") or {})


    def test_a_table_the_install_created_goes_when_the_remove_leaves_it_empty(self):
        """Card 0310, live 13.12: after the remove config.toml kept empty [projects] and [hooks.state]
        tables the install had added."""
        self.sync()
        self.assertTrue(self.config().get("projects") and self.config()["hooks"]["state"])

        codexinstall.remove(home=self.home, timeout=30)

        self.assertNotIn("projects", self.config())
        self.assertNotIn("hooks", self.config())

    def test_a_table_the_founder_had_stays_even_empty(self):
        other = {"/elsewhere/repo": {"trust_level": "trusted"}}
        self.config({**FOUNDERS_CONFIG, "projects": dict(other), "hooks": {"state": {}}})
        self.sync()

        codexinstall.remove(home=self.home, timeout=30)

        self.assertEqual(other, self.config().get("projects"))
        self.assertEqual({"state": {}}, self.config().get("hooks"))


class TestFromThePluginHooksOf380(CodexHomeCase):
    def test_the_first_sync_of_the_new_version_leaves_user_hooks_trusted_and_no_plugin_hook(self):
        """What 3.8.0 left: its copy in Codex's cache registering its hooks, trusted, and the run of
        3.8.0 settled. The next run (a session start's, once per version) is the new version's."""
        make_copy(self.cache(), "3.8.0", registers_hooks=True)
        self.config({**FOUNDERS_CONFIG, "hooks": {"state": {
            "vibecode-bestway@vibecode-bestway:hooks/codex.json:pre_tool_use:0:0": {"trusted_hash": "sha256:old"}}}})
        moment = time.time() - 60
        (self.codex_home / codexinstall.STATE).write_text(json.dumps(
            {"version": "3.8.0", "ok": True, "started_at": moment, "finished_at": moment, "told": True}))
        self.market("3.8.2")

        self.assertTrue(codexinstall.due(self.home))
        codexinstall.run([self.repo], home=self.home)

        self.assertEqual(["3.8.2"], sorted(p.name for p in self.cache().iterdir()))
        copy = json.loads((self.cache() / "3.8.2" / ".codex-plugin" / "plugin.json").read_text())
        self.assertNotIn("hooks", copy)
        self.assertEqual(len(template()), len(self.ours()))
        self.assertEqual({"trusted"}, {hook["trustStatus"] for hook in self.listed() if hook["key"] in self.our_keys()})
        proc = self.run_command([h["command"] for e, _i, _m, h in self.ours() if e == "PreToolUse"][0])
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([("pre-tool", "3.8.2")], [(r["gate"], r["version"]) for r in self.ran()])


class TestTheDoctorProvesTheUserHooks(CodexHomeCase):
    def doctor(self) -> str:
        made = self.root / "doctor-tmp"
        made.mkdir(exist_ok=True)
        env = {key: value for key, value in os.environ.items() if key != "CODEX_HOME"}
        proc = subprocess.run([sys.executable, str(BIN / "vbw"), "doctor", "--host=codex"],
                              capture_output=True, text=True, timeout=600, check=False,
                              env={**env, "HOME": str(self.home), "TMPDIR": str(made)})
        return proc.stdout + proc.stderr

    def test_synced_and_installed_it_passes_and_names_the_version_reached(self):
        self.market("3.10.0")
        self.sync()

        said = self.doctor()

        lines = re.findall(r"^\s*(PASS|FAIL)\s+codex user hooks.*$", said, re.M)
        self.assertTrue(lines, said)
        self.assertNotRegex(said, r"(?m)^\s*FAIL\s+codex user hooks")
        self.assertRegex(said, r"(?m)^\s*PASS\s+codex user hooks.*3\.10\.0")

    def test_each_way_the_user_hooks_can_fail_is_a_failure(self):
        failed = r"(?m)^\s*FAIL\s+codex user hooks"
        self.assertRegex(self.doctor(), failed, "never synced: hooks.json holds nothing of ours")
        self.sync()
        state = self.config()
        self.config({**state, "hooks": {"state": {}}})
        self.assertRegex(self.doctor(), failed, "synced, but Codex trusts none of them")
        self.config(state)
        hostos.remove_tree(self.cache())
        self.assertRegex(self.doctor(), failed, "synced and trusted, but no version of the plugin is in Codex")


class TestCodexChoosesItsCompactionLimit(CodexHomeCase):
    key = "model_auto_compact_token_limit"

    def installed_with_limit(self) -> None:
        original = self.config()
        before = {self.key: {"value": original[self.key]} if self.key in original else {}}
        record = {"pending": False, "written": {self.key: 400000},
                  "before": {} if original.get(self.key) == 400000 else before}
        (self.codex_home / codexinstall.HELD).write_text(json.dumps(record), encoding="utf-8")
        self.config({**original, self.key: 400000})

    def test_large_window_and_limit_return_to_model_defaults_once(self):
        pair = {"model_context_window": 1000000, self.key: 600000}
        self.config({**FOUNDERS_CONFIG, **pair})
        self.assertTrue(self.sync()["ok"])
        self.assertTrue(pair.keys().isdisjoint(self.config()))
        self.config({**self.config(), **pair})
        self.assertTrue(self.sync()["ok"])
        self.assertEqual(pair, {key: self.config()[key] for key in pair})

    def test_failed_add_keeps_the_pair_until_install_succeeds(self):
        pair = {"model_context_window": 1000000, self.key: 600000}
        self.config({**FOUNDERS_CONFIG, **pair})
        executable = self.bin / "codex"
        fake = executable.read_text(encoding="utf-8")
        executable.write_text(fake.replace('    print(json.dumps({"pluginId": args[2], "version": install()}))',
                                           '    sys.exit(1)'), encoding="utf-8")
        self.assertFalse(self.sync()["ok"])
        self.assertTrue(pair.items() <= self.config().items())
        executable.write_text(fake, encoding="utf-8")
        self.assertTrue(self.sync()["ok"])
        self.assertTrue(pair.keys().isdisjoint(self.config()))

    def lost_reply(self):
        original = {**FOUNDERS_CONFIG, "model_context_window": 1000000, self.key: 600000}
        self.config(original)
        executable = self.bin / "codex"
        fake = executable.read_text(encoding="utf-8")
        fail = 'if any(e["keyPath"] == "model_context_window" for e in params.get("edits", [])): sys.exit(1)'
        executable.write_text(fake.replace('result = {"status": "ok"}', fail), encoding="utf-8")
        self.assertFalse(self.sync()["ok"])
        self.assertNotIn("model_context_window", self.config())
        self.assertNotIn(self.key, self.config())
        executable.write_text(fake, encoding="utf-8")
        return original

    def test_removal_recovers_the_pair_after_a_lost_write_reply(self):
        original = self.lost_reply()
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual(original, self.config())

    def test_retry_keeps_the_pair_for_removal_after_a_lost_write_reply(self):
        original = self.lost_reply()
        self.assertTrue(self.sync()["ok"])
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual(original, self.config())

    def test_removal_keeps_a_later_choice_of_window_without_a_limit(self):
        self.config({**FOUNDERS_CONFIG, "model_context_window": 1000000, self.key: 600000})
        self.assertTrue(self.sync()["ok"])
        self.config({**self.config(), "model_context_window": 500000})
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual({**FOUNDERS_CONFIG, "model_context_window": 500000}, self.config())

    def test_another_combination_is_left_intact(self):
        original = {**FOUNDERS_CONFIG, "model_context_window": 1000000, self.key: 700000}
        self.config(original)
        self.assertTrue(self.sync()["ok"])
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual(original, self.config())

    def test_upgrade_from_old_limit_saves_the_pair_for_removal(self):
        original = {**FOUNDERS_CONFIG, "model_context_window": 1000000, self.key: 600000}
        self.config(original)
        self.installed_with_limit()
        self.assertTrue(self.sync()["ok"])
        self.assertNotIn("model_context_window", self.config())
        self.assertNotIn(self.key, self.config())
        self.assertTrue(self.sync()["ok"])
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual(original, self.config())

    def test_fresh_install_leaves_defaults_and_hand_edits_alone(self):
        self.assertTrue(self.sync()["ok"])
        self.assertNotIn(self.key, self.config())
        self.config({**self.config(), self.key: 600000})
        self.assertTrue(self.sync()["ok"])
        self.assertEqual(600000, self.config()[self.key])
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual({**FOUNDERS_CONFIG, self.key: 600000}, self.config())

    def test_upgrade_releases_only_the_old_override_and_forgets_it(self):
        self.installed_with_limit()
        self.assertNotIn(self.key, "\n".join(codexinstall.status(home=self.home)))
        self.assertTrue(self.sync()["ok"])
        self.assertNotIn(self.key, self.config())
        self.assertNotIn(self.key, "\n".join(codexinstall.status(home=self.home)))
        self.config({**self.config(), self.key: 400000})
        self.assertTrue(self.sync()["ok"])
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual({**FOUNDERS_CONFIG, self.key: 400000}, self.config())

    def test_upgrade_restores_the_original_user_limit_once(self):
        self.config({**FOUNDERS_CONFIG, self.key: 600000})
        self.installed_with_limit()
        self.assertTrue(self.sync()["ok"])
        self.assertEqual(600000, self.config()[self.key])
        self.config({**self.config(), self.key: 700000})
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual({**FOUNDERS_CONFIG, self.key: 700000}, self.config())

    def test_a_preexisting_limit_equal_to_the_plugins_was_never_ours(self):
        self.config({**FOUNDERS_CONFIG, self.key: 400000})
        self.installed_with_limit()
        self.assertTrue(self.sync()["ok"])
        self.assertEqual(400000, self.config()[self.key])

    def test_upgrade_preserves_a_hand_edit(self):
        self.installed_with_limit()
        self.config({**self.config(), self.key: 700000})
        self.assertTrue(self.sync()["ok"])
        self.assertEqual(700000, self.config()[self.key])
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual({**FOUNDERS_CONFIG, self.key: 700000}, self.config())

    def test_removing_an_old_install_directly_respects_a_user_deletion(self):
        self.config({**FOUNDERS_CONFIG, self.key: 600000})
        self.installed_with_limit()
        current = self.config()
        del current[self.key]
        self.config(current)
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual(FOUNDERS_CONFIG, self.config())

    def test_a_partial_record_does_not_authorize_deleting_a_user_setting(self):
        self.config({**FOUNDERS_CONFIG, self.key: 400000})
        record = {"before": {self.key: {"unknown": 600000}}, "written": {self.key: 400000}}
        (self.codex_home / codexinstall.HELD).write_text(json.dumps(record), encoding="utf-8")
        self.assertTrue(self.sync()["ok"])
        self.assertEqual(400000, self.config().get(self.key))

    def test_only_a_complete_positive_integer_limit_can_be_restored(self):
        for saved, applied in (({"value": True}, 400000), ({"value": 0}, 400000),
                               ({"value": 600000, "extra": 1}, 400000), ({"value": 600000}, 400000.0)):
            with self.subTest(saved=saved, applied=applied):
                self.config({**FOUNDERS_CONFIG, self.key: 400000})
                record = {"pending": False, "before": {self.key: saved}, "written": {self.key: applied}}
                (self.codex_home / codexinstall.HELD).write_text(json.dumps(record), encoding="utf-8")
                self.assertTrue(self.sync()["ok"])
                self.assertEqual(400000, self.config().get(self.key))

    def test_a_sync_that_forgot_the_limit_kept_the_proof_of_what_it_replaced(self):
        # A 3.8.1 sync after 3.8.2 replaced only "written" (card 0309).
        held = self.codex_home / codexinstall.HELD
        for remove in (False, True):
            for prior, current, expected in ((None, 400000, None), (600000, 400000, 600000),
                                             (400000, 400000, 400000), (600000, 700000, 700000)):
                with self.subTest(remove=remove, prior=prior, current=current):
                    self.config({**FOUNDERS_CONFIG, **({self.key: prior} if prior else {})})
                    self.installed_with_limit()
                    record = json.loads(held.read_text(encoding="utf-8"))
                    record["written"] = {"approval_policy": "on-request", "approvals_reviewer": "auto_review",
                                         "sandbox_mode": "workspace-write"}
                    held.write_text(json.dumps(record), encoding="utf-8")
                    self.config({**self.config(), self.key: current})
                    done = codexinstall.remove(home=self.home, timeout=30) if remove else self.sync()
                    self.assertTrue(done["ok"], done["said"])
                    self.assertEqual(expected, self.config().get(self.key))


class TestCodexAccessEditsSurviveSync(CodexHomeCase):
    def test_an_unreadable_record_or_unknown_choice_leaves_current_access_intact(self):
        current = {"approval_policy": "on-request", "approvals_reviewer": "auto_review",
                   "sandbox_mode": "workspace-write"}
        invalid = {"pending": False, "written": current,
                   "before": {"approval_policy": {"value": "never"}, "sandbox_mode": {"value": "unknown"}}}
        for record in ([invalid], invalid):
            with self.subTest(record=record):
                self.config(current)
                (self.codex_home / codexinstall.HELD).write_text(json.dumps(record), encoding="utf-8")
                self.assertTrue(self.sync()["ok"])
                self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
                self.assertEqual(current, self.config())

    def test_an_approval_policy_set_by_hand_survives_the_next_sync(self):
        self.sync()
        self.config({**self.config(), "approval_policy": "untrusted"})

        self.sync()

        self.assertEqual("untrusted", self.config()["approval_policy"])

    def test_repeated_sync_never_reasserts_a_sandbox_mode(self):
        self.sync()
        for mode in ("danger-full-access", "read-only"):
            self.config({**self.config(), "sandbox_mode": mode})
            for _ in range(2):
                done = self.sync()
                self.assertTrue(done["ok"], done["said"])
                self.assertEqual(mode, self.config()["sandbox_mode"])
                self.assertNotIn("sandbox_mode", "\n".join(done["said"]))

    def test_a_key_an_older_version_left_out_of_written_stays_as_edited(self):
        key = "approval_policy"
        self.sync()
        held = self.codex_home / codexinstall.HELD
        record = json.loads(held.read_text(encoding="utf-8"))
        record.update(pending=False, before={key: {"value": "never"}},
                      written={"approvals_reviewer": "auto_review", "sandbox_mode": "workspace-write"})
        held.write_text(json.dumps(record), encoding="utf-8")
        self.config({**self.config(), key: "untrusted"})

        done = self.sync()

        self.assertTrue(done["ok"], done["said"])
        self.assertEqual("untrusted", self.config()[key])
        self.assertNotIn(key, "\n".join(done["said"]))


class TestCodexRolesInheritCompaction(unittest.TestCase):
    def test_no_role_sets_a_compaction_threshold(self):
        roles = {path.stem: manifests.toml(path.read_text(encoding="utf-8")) for path in ROLES.glob("*.toml")}
        self.assertTrue(roles)
        self.assertEqual([], [name for name, role in roles.items() if "model_auto_compact_token_limit" in role])


if __name__ == "__main__":
    unittest.main()
