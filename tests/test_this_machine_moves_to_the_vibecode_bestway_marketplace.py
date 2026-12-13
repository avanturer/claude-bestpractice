"""Card 0319: this machine moves from the claude-bestpractice marketplace to vibecode-bestway, losing nothing.

Claude Code cannot rename a marketplace: `renames` maps plugins inside one, and removing the old one
uninstalls its plugins and deletes their data directories; Codex has no map at all (decision 0209). So
`vbw move-install` does it once: it captures every switch, setting and data directory under the old ids,
adds the new marketplace, installs at every scope the old one was installed at, carries the data before
the old marketplace goes, re-applies each value under the new key, and keeps a backup. `--dry-run` says
all of it and changes nothing. A file git tracks is never written: it is named, with `vbw move-here`.

`claude` and `codex` here are stand-ins that keep their own records as the real ones do, and delete
what the real ones delete on `marketplace remove`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, RepoCase, git

from vibecode_bestway import hostos

OLD_ID, NEW_ID = "bestpractice@claude-bestpractice", "vibecode-bestway@vibecode-bestway"
OLD_LANDING, NEW_LANDING = "landing-not-slop@claude-bestpractice", "landing-not-slop@vibecode-bestway"
OLD_SOURCE = {"source": "github", "repo": "avanturer/claude-bestpractice"}
NEW_SOURCE = {"source": "github", "repo": "avanturer/vibecode-bestway"}
WRITING = ("install", "uninstall", "add", "remove", "update", "upgrade", "enable", "disable")

FAKE_CLAUDE = r'''#!{python}
import json, os, shutil, sys
from pathlib import Path
home = Path(os.environ["HOME"]); plugins = home / ".claude" / "plugins"
with open({log!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps({{"tool": "claude", "argv": sys.argv[1:], "cwd": os.getcwd()}}) + "\n")
def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {{}}
def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
args = [a for a in sys.argv[1:] if not a.startswith("--scope") and a not in ("user", "project", "local", "--json")]
scope = sys.argv[sys.argv.index("--scope") + 1] if "--scope" in sys.argv else "user"
known, installed = plugins / "known_marketplaces.json", plugins / "installed_plugins.json"
if sys.argv[1:2] == ["--version"]:
    print("2.1.400 (Claude Code)")
elif args[:3] == ["plugin", "marketplace", "add"]:
    source = args[3]
    entry = {{"source": {{"source": "github", "repo": source}}}} if source.count("/") == 1 and not os.path.isdir(source) \
        else {{"source": {{"source": "directory", "path": source}}}}
    data = load(known); data["vibecode-bestway"] = {{**entry, "installLocation": str(plugins / "marketplaces" / "vibecode-bestway")}}
    save(known, data)
elif args[:3] == ["plugin", "marketplace", "remove"]:
    name = args[3]
    data = load(known); data.pop(name, None); save(known, data)
    shutil.rmtree(plugins / "cache" / name, ignore_errors=True)
    for folder in (plugins / "data").glob(f"*-{{name}}"):
        shutil.rmtree(folder, ignore_errors=True)
    data = load(installed)
    data["plugins"] = {{key: value for key, value in data.get("plugins", {{}}).items() if not key.endswith("@" + name)}}
    save(installed, data)
elif args[:2] == ["plugin", "install"]:
    data = load(installed); entries = data.setdefault("plugins", {{}}).setdefault(args[2], [])
    entry = {{"scope": scope, "version": "4.0.0"}}
    if scope != "user":
        entry["projectPath"] = os.getcwd()
    entries.append(entry); save(installed, data)
elif args[:2] == ["plugin", "uninstall"]:
    data = load(installed); entries = data.get("plugins", {{}}).get(args[2], [])
    data.get("plugins", {{}})[args[2]] = [e for e in entries if e.get("scope") != scope]
    save(installed, data)
elif args[:2] == ["plugin", "list"]:
    for key, entries in load(installed).get("plugins", {{}}).items():
        for entry in entries:
            print(key, entry.get("scope"), entry.get("projectPath", ""))
'''

FAKE_CODEX = r'''#!{python}
import json, os, sys
with open({log!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps({{"tool": "codex", "argv": sys.argv[1:], "cwd": os.getcwd()}}) + "\n")
if sys.argv[1:2] == ["--version"]:
    print("codex-cli 0.177.4")
elif sys.argv[1:2] == ["app-server"]:
    sys.exit(1)
else:
    print("{{}}")
'''


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data, indent=2), encoding="utf-8")
    return path


def snapshot(root: Path) -> dict[str, bytes]:
    """Every file under `root` but the stand-ins' own and git's, by path."""
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*"))
            if path.is_file() and "stubs" not in path.relative_to(root).parts
            and ".git" not in path.relative_to(root).parts}


class AMachine3x(unittest.TestCase):
    """A machine 3.8.5 runs on: user, project and local installs, settings, data and the held record."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vibecode-bestway-test-"))
        self.addCleanup(hostos.remove_tree, self.tmp)
        self.home = self.tmp / "home"
        self.claude = self.home / ".claude"
        plugins = self.claude / "plugins"
        self.shop, self.notes = self.tmp / "dev" / "shop", self.tmp / "dev" / "notes"
        self.status_line = (f"s=; for d in '{plugins.as_posix()}/cache/claude-bestpractice/bestpractice'/*/; do "
                            '[ -e "${d}.orphaned_at" ] || [ ! -f "${d}bin/claude-bp-statusline" ] || '
                            's="${d}bin/claude-bp-statusline"; done; exec "$s"')
        self.settings = write(self.claude / "settings.json", {
            "model": "opus",
            "enabledPlugins": {OLD_ID: True, OLD_LANDING: False, "other@elsewhere": True},
            "extraKnownMarketplaces": {"claude-bestpractice": {"source": OLD_SOURCE, "autoUpdate": True}},
            "pluginConfigs": {OLD_ID: {"options": {"kept": "yes"}}},
            "permissions": {"allow": ["mcp__plugin_bestpractice_parallel__web_search", "Bash(claude-bp-plan:*)",
                                      "Bash(ls:*)"]},
            "statusLine": {"type": "command", "command": self.status_line}})
        self.held = write(self.claude / "claude-bestpractice-held.json", {"before": {"autoCompactWindow": 200000}})
        write(plugins / "known_marketplaces.json", {
            "claude-bestpractice": {"source": OLD_SOURCE, "autoUpdate": True,
                                    "installLocation": str(plugins / "marketplaces" / "claude-bestpractice")},
            "claude-plugins-official": {"source": {"source": "github", "repo": "anthropics/claude-plugins-official"}}})
        write(plugins / "installed_plugins.json", {"version": 2, "plugins": {
            OLD_ID: [{"scope": "user", "version": "3.8.5"},
                     {"scope": "project", "projectPath": str(self.shop), "version": "3.8.5"},
                     {"scope": "local", "projectPath": str(self.notes), "version": "3.8.5"}],
            OLD_LANDING: [{"scope": "user", "version": "1.0.2"}]}})
        self.data = write(plugins / "data" / "bestpractice-claude-bestpractice" / "self-update.json",
                          {"at": 1765600000, "calls": [["plugin", "update"]]})
        write(plugins / "cache" / "claude-bestpractice" / "bestpractice" / "3.8.5" / "bin" / "claude-bp-statusline", "")
        write(self.home / ".claude.json", {"projects": {str(self.shop): {}, str(self.notes): {}}})
        self.tracked = write(self.shop / ".claude" / "settings.json",
                             {"enabledPlugins": {OLD_ID: True},
                              "extraKnownMarketplaces": {"claude-bestpractice": {"source": OLD_SOURCE}}})
        git(["init", "-q", "-b", "main"], self.shop)
        git(["add", "-A"], self.shop)
        git(["-c", "user.email=t@example.com", "-c", "user.name=t", "-c", "commit.gpgsign=false",
             "commit", "-qm", "project settings"], self.shop)
        self.local = write(self.notes / ".claude" / "settings.local.json", {"enabledPlugins": {OLD_ID: False}})
        self.stubs = self.tmp / "stubs"
        self.log = self.stubs / "calls.jsonl"
        for name, body in (("claude", FAKE_CLAUDE), ("codex", FAKE_CODEX)):
            write(self.stubs / name, body.format(python=sys.executable, log=str(self.log))).chmod(0o755)

    def move(self, *args: str) -> subprocess.CompletedProcess:
        env = {key: value for key, value in os.environ.items()
               if key not in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "CLAUDE_PLUGIN_ROOT", "CLAUDE_PLUGIN_DATA",
                              "CLAUDE_PROJECT_DIR", "CLAUDE_CODE_SESSION_ID")
               and not key.startswith(("VIBECODE_BESTWAY_", "CLAUDE_BESTPRACTICE_"))}
        env.update(HOME=str(self.home), PATH=f"{self.stubs}{os.pathsep}{os.environ.get('PATH', '')}")
        return subprocess.run([sys.executable, str(BIN / "vbw"), "move-install", *args], cwd=str(self.tmp), env=env,
                              capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)

    def calls(self, tool: str = "") -> list[dict]:
        if not self.log.is_file():
            return []
        found = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines() if line.strip()]
        return [call for call in found if not tool or call["tool"] == tool]

    @staticmethod
    def writes(calls: list[dict]) -> list[list[str]]:
        return [call["argv"] for call in calls if any(word in call["argv"] for word in WRITING)]

    @staticmethod
    def at(argvs: list[list[str]], head: list[str], naming: str = "") -> list[int]:
        """Where in `argvs` a call starts with `head` and names `naming` in some word."""
        return [i for i, argv in enumerate(argvs) if argv[:len(head)] == head and naming in " ".join(argv)]

    @staticmethod
    def installed(call: dict) -> tuple[str, str, str]:
        """(plugin, scope, where) of a `claude plugin install` call; no `--scope` is user scope."""
        argv = call["argv"]
        scope = argv[argv.index("--scope") + 1] if "--scope" in argv else "user"
        return argv[2], scope, call["cwd"]


@unittest.skipIf(os.name == "nt", "the stand-ins are POSIX scripts")
class TestTheDryRun(AMachine3x):
    def test_it_names_everything_it_would_carry_and_changes_nothing(self):
        before = snapshot(self.tmp)

        ran = self.move("--dry-run")

        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        self.assertEqual(before, snapshot(self.tmp))
        self.assertEqual([], self.writes(self.calls()))
        for named in (str(self.settings), OLD_ID, OLD_LANDING, str(self.tracked), str(self.local),
                      "bestpractice-claude-bestpractice", self.held.name, str(self.shop), str(self.notes)):
            self.assertIn(named, ran.stdout)


@unittest.skipIf(os.name == "nt", "the stand-ins are POSIX scripts")
class TestTheMove(AMachine3x):
    def test_every_switch_and_setting_is_under_the_new_keys_and_the_rest_kept(self):
        original = self.settings.read_bytes()

        ran = self.move()

        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        settings = read(self.settings)
        self.assertEqual({NEW_ID: True, NEW_LANDING: False, "other@elsewhere": True}, settings["enabledPlugins"])
        self.assertEqual({"vibecode-bestway": {"source": NEW_SOURCE, "autoUpdate": True}},
                         settings["extraKnownMarketplaces"])
        self.assertEqual({NEW_ID: {"options": {"kept": "yes"}}}, settings["pluginConfigs"])
        self.assertEqual("opus", settings["model"])
        allow = settings["permissions"]["allow"]
        for rule in ("Bash(vbw-plan:*)", "Bash(claude-bp-plan:*)", "Bash(ls:*)"):
            self.assertIn(rule, allow)
        self.assertTrue([rule for rule in allow if rule.startswith("mcp__plugin_") and "vibecode" in rule
                         and rule.endswith("_parallel__web_search")], allow)
        status = settings["statusLine"]["command"]
        self.assertNotIn("claude-bestpractice", status)
        self.assertNotIn("claude-bp", status)
        self.assertIn("cache/vibecode-bestway/vibecode-bestway", status)
        self.assertIn("vbw-statusline", status)
        self.assertEqual({"enabledPlugins": {NEW_ID: False}}, read(self.local))
        backups = [path for path in self.home.glob(".vibecode-bestway-move*/**/*") if path.is_file()]
        self.assertIn(original, [path.read_bytes() for path in backups])

    def test_the_data_and_the_held_record_are_carried_before_the_old_marketplace_goes(self):
        data, held = self.data.read_bytes(), self.held.read_bytes()

        ran = self.move()

        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        carried = self.claude / "plugins" / "data" / "vibecode-bestway-vibecode-bestway" / "self-update.json"
        self.assertEqual(data, carried.read_bytes())
        self.assertEqual(held, (self.claude / "vibecode-bestway-held.json").read_bytes())

    def test_it_installs_at_every_scope_the_old_one_had_and_only_then_removes_the_old_marketplace(self):
        ran = self.move()

        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        calls = [call for call in self.calls("claude") if call["argv"][:1] == ["plugin"]]
        argvs = [call["argv"] for call in calls]
        added = self.at(argvs, ["plugin", "marketplace", "add"], "avanturer/vibecode-bestway")
        removed = self.at(argvs, ["plugin", "marketplace", "remove", "claude-bestpractice"])
        installed_at = self.at(argvs, ["plugin", "install"])
        installs = {self.installed(calls[i]) for i in installed_at}
        self.assertTrue(added and removed and installed_at, argvs)
        self.assertLess(added[0], min(installed_at))
        self.assertLess(max(installed_at), removed[0])
        scopes = {(name, scope) for name, scope, _ in installs}
        self.assertTrue({(NEW_ID, "user"), (NEW_ID, "project"), (NEW_ID, "local"), (NEW_LANDING, "user")} <= scopes,
                        installs)
        self.assertIn((NEW_ID, "project", str(self.shop)), installs)
        self.assertIn((NEW_ID, "local", str(self.notes)), installs)

    def test_a_settings_file_git_tracks_is_left_whole_and_named_with_the_command_that_moves_it(self):
        tracked = self.tracked.read_bytes()

        ran = self.move()

        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        self.assertEqual(tracked, self.tracked.read_bytes())
        self.assertIn(str(self.tracked), ran.stdout)
        self.assertIn("vbw move-here", ran.stdout)

    def test_a_second_run_finds_nothing_to_move(self):
        self.assertEqual(0, self.move().returncode)
        self.log.unlink()

        again = self.move()

        self.assertEqual(0, again.returncode, again.stdout + again.stderr)
        self.assertEqual([], self.writes(self.calls()))


@unittest.skipIf(os.name == "nt", "the stand-ins are POSIX scripts")
class TestCodexMovesToo(AMachine3x):
    def setUp(self) -> None:
        super().setUp()
        codex = self.home / ".codex"
        old = codex / "plugins" / "data" / "bestpractice-claude-bestpractice" / "codex-gate"
        write(old, "")
        write(codex / "config.toml", '[marketplaces.claude-bestpractice]\n'
                                     'source = "https://github.com/avanturer/claude-bestpractice.git"\n\n'
                                     '[plugins."bestpractice@claude-bestpractice"]\nenabled = true\n')
        self.codex_held = write(codex / "claude-bestpractice-held.json", {"before": {"approval_policy": "never"}})
        write(codex / "hooks.json", {"hooks": {"SessionStart": [{"hooks": [
            {"type": "command", "command": f'"{old}" session-start --host=codex',
             "commandWindows": f'& "{old}.cmd" session-start --host=codex'}]}]}})
        self.codex = codex

    def test_the_plugin_is_added_under_the_new_id_its_held_settings_carried_and_the_old_gates_gone(self):
        held = self.codex_held.read_bytes()
        self.assertTrue((BIN / "vbw").is_file(), "plugin/bin/vbw is not there")

        self.move()

        argvs = [call["argv"] for call in self.calls("codex")]
        added = self.at(argvs, ["plugin", "add", NEW_ID])
        removed = self.at(argvs, ["plugin", "marketplace", "remove", "claude-bestpractice"])
        self.assertTrue(added and removed and self.at(argvs, ["plugin", "marketplace", "add"], "vibecode-bestway"),
                        argvs)
        self.assertLess(added[0], removed[0])
        self.assertEqual(held, (self.codex / "vibecode-bestway-held.json").read_bytes())
        commands = [handler["command"] for groups in read(self.codex / "hooks.json")["hooks"].values()
                    for group in groups for handler in group["hooks"]]
        self.assertEqual([], [command for command in commands if "bestpractice-claude-bestpractice" in command])
        self.assertTrue([command for command in commands if "vibecode-bestway-vibecode-bestway" in command], commands)


class TestAStartSaysTheMachineHasNotMoved(RepoCase):
    def said(self, home: Path) -> str:
        env = {**{k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}, "HOME": str(home)}
        proc = self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                               "source": "startup"}, env=env)
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        except (ValueError, KeyError, TypeError):
            return proc.stdout + proc.stderr

    def test_it_names_the_one_command_while_the_old_marketplace_is_registered(self):
        moved, unmoved = self.tmp / "moved-home", self.tmp / "unmoved-home"
        write(moved / ".claude" / "plugins" / "known_marketplaces.json", {"vibecode-bestway": {"source": NEW_SOURCE}})
        write(unmoved / ".claude" / "plugins" / "known_marketplaces.json", {"claude-bestpractice": {"source": OLD_SOURCE}})
        self.assertIn("vbw move-install", self.said(unmoved))
        self.assertNotIn("vbw move-install", self.said(moved))


class TestTheStatusLine3xWroteIsOurs(unittest.TestCase):
    def test_it_is_brought_to_the_copy_under_the_new_name(self):
        from vibecode_bestway import limits

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
            home = Path(tmp)
            old = (f"s=; for d in '{home.as_posix()}/.claude/plugins/cache/claude-bestpractice/bestpractice'/*/; do "
                   '[ -e "${d}.orphaned_at" ] || [ ! -f "${d}bin/claude-bp-statusline" ] || '
                   's="${d}bin/claude-bp-statusline"; done; exec "$s"')
            write(home / ".claude" / "settings.json", {"statusLine": {"type": "command", "command": old}})
            script = home / ".claude" / "plugins" / "cache" / "vibecode-bestway" / "vibecode-bestway" / "4.0.0" / "bin"
            command = limits.command(script / "vbw-statusline")

            self.assertEqual((True, command), limits.install(command, home))
            self.assertIn("cache/vibecode-bestway/vibecode-bestway", command)
            self.assertEqual(command, read(home / ".claude" / "settings.json")["statusLine"]["command"])


if __name__ == "__main__":
    unittest.main()
