"""Card 0285: the plugin goes into Codex with no click, and comes out whole.

A fake codex here answers the CLI calls the installer makes (`plugin marketplace add`, `plugin add`,
`plugin list`, `plugin remove`, `plugin marketplace remove`) and `app-server --listen stdio://` as
0.177.4 does, keeping the user layer of `config.toml` as JSON beside it, so each test reads what a
real Codex would hold afterwards: the founder's keys, ours, and what a removal put back.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import FAKE_CODEX_CONFIG, REPO_ROOT
from test_codex_gates_answer_as_codex_reads import CodexCase

from vibecode_bestway import codexinstall, codextrust, hostos, selfupdate

FAKE_CODEX = r'''#!{python}
import json, sys
from pathlib import Path
here = Path(__file__).resolve().parent
config_path = here / "config.json"

''' + FAKE_CODEX_CONFIG + r'''

with open(here / "calls.jsonl", "a", encoding="utf-8") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\n")
args = sys.argv[1:]
if args[:2] == ["plugin", "add"]:
    (here / "installed.json").write_text(json.dumps([args[2]]), encoding="utf-8")
    print(json.dumps({"pluginId": args[2], "version": "3.7.0"}))
elif args[:2] == ["plugin", "list"]:
    ids = json.loads((here / "installed.json").read_text()) if (here / "installed.json").exists() else []
    print(json.dumps({"installed": [{"pluginId": i, "version": "3.7.0", "enabled": True} for i in ids],
                      "available": []}))
elif args[:2] == ["plugin", "remove"]:
    (here / "installed.json").write_text("[]", encoding="utf-8")
    print(json.dumps({"pluginId": args[2]}))
elif args[:3] == ["plugin", "marketplace", "add"] and (here / "added-elsewhere").exists():
    sys.stderr.write("Error: marketplace 'vibecode-bestway' is already added from a different source; "
                     "remove it before adding this source\n")
    sys.exit(1)
elif args[:2] == ["plugin", "marketplace"]:
    print(json.dumps({"marketplaceName": "vibecode-bestway", "alreadyAdded": False}))
elif args[:1] == ["app-server"]:
    serve(lambda method, params: {"data": [{"cwd": c, "hooks": [
        {"key": "vibecode-bestway@vibecode-bestway:hooks/codex.json:stop:0:0",
         "currentHash": "sha256:bbb", "trustStatus": "untrusted"}]} for c in params["cwds"]]}
          if method == "hooks/list" else None, here / "config.toml")
else:
    sys.exit(2)
'''

HOOK_KEY = "vibecode-bestway@vibecode-bestway:hooks/codex.json:stop:0:0"
FOUNDERS = {"model": "gpt-6.3-astra", "model_reasoning_effort": "high", "approval_policy": "never",
            "features": {"code_mode": True}, "windows": {"sandbox": "elevated"}, "notify": ["app"]}


@unittest.skipIf(hostos.windows(), "the fake codex is a POSIX script")
class CodexInstallCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.codex_home = self.home / ".codex"
        self.agents = self.codex_home / "agents"
        self.repo = self.root / "Game Repo"
        self.repo.mkdir()
        codex = self.bin / "codex"
        codex.write_text(FAKE_CODEX.replace("{python}", sys.executable), encoding="utf-8")
        codex.chmod(0o755)
        self.config(FOUNDERS)
        env = mock.patch.dict(os.environ, {"PATH": f"{self.bin}{os.pathsep}/usr/bin:/bin",
                                           "CODEX_HOME": str(self.codex_home)})
        env.start()
        self.addCleanup(env.stop)

    def config(self, data: dict | None = None) -> dict:
        path = self.bin / "config.json"
        if data is not None:
            path.write_text(json.dumps(data), encoding="utf-8")
        return json.loads(path.read_text(encoding="utf-8"))

    def calls(self) -> list[list[str]]:
        path = self.bin / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def sync(self, **kw) -> dict:
        return codexinstall.sync([self.repo], origin="avanturer/vibecode-bestway", home=self.home,
                                 timeout=30, **kw)


class TestInstallPutsThePluginIntoCodex(CodexInstallCase):
    def test_the_marketplace_and_the_plugin_are_added_and_the_hooks_trusted(self):
        done = self.sync()

        self.assertTrue(done["ok"], done["said"])
        cli = [call for call in self.calls() if call[0] == "plugin"]
        self.assertEqual([["plugin", "marketplace", "add", "avanturer/vibecode-bestway", "--json"],
                          ["plugin", "add", "vibecode-bestway@vibecode-bestway", "--json"]], cli)
        held = self.config()
        self.assertEqual({"trusted_hash": "sha256:bbb"}, held["hooks"]["state"][HOOK_KEY])
        self.assertEqual("trusted", held["projects"][codextrust.project_key(self.repo)]["trust_level"])

    def test_an_install_whose_marketplace_add_fails_does_not_report_ok(self):
        """Card 0294, live on Windows: `vbw codex install --source <clone>` over a marketplace
        Codex holds from another source printed Codex's refusal and reported ok."""
        (self.bin / "added-elsewhere").write_text("")

        done = codexinstall.run([self.repo], home=self.home, explicit=True,
                                origin=r"C:\Users\hedge\AppData\Local\Temp\bp-e2e\plugin-src")

        self.assertFalse(done["ok"], done["said"])
        self.assertIn("already added from a different source", "\n".join(done["said"]))

    def test_every_shipped_agent_role_is_in_codex_agents(self):
        self.sync()

        shipped = sorted(p.name for p in codexinstall.AGENTS.glob("*.toml"))
        self.assertTrue(shipped)
        self.assertEqual(shipped, sorted(p.name for p in self.agents.glob("*.toml")))
        for name in shipped:
            self.assertEqual((codexinstall.AGENTS / name).read_text(), (self.agents / name).read_text())

    def test_a_role_file_without_the_managed_marker_is_never_replaced_or_removed(self):
        self.agents.mkdir(parents=True)
        (self.agents / "planner.toml").write_text('name = "planner"\n# my own planner\n')
        (self.agents / "game-designer.toml").write_text('name = "game-designer"\n')
        (self.agents / "retired.toml").write_text(f"{codexinstall.MARKER}0.1.0; old role\nname = 'x'\n")

        self.sync()
        codexinstall.remove(home=self.home, timeout=30)

        self.assertEqual('name = "planner"\n# my own planner\n', (self.agents / "planner.toml").read_text())
        self.assertTrue((self.agents / "game-designer.toml").exists())
        self.assertFalse((self.agents / "retired.toml").exists())
        self.assertFalse((self.agents / "implementer.toml").exists())

    def test_no_codex_installs_nothing_and_says_so(self):
        os.environ["PATH"] = "/usr/bin:/bin"

        done = self.sync()

        self.assertFalse(done["ok"])
        self.assertIn("no codex", " ".join(done["said"]))
        self.assertFalse(self.agents.exists())
        self.assertEqual(FOUNDERS, self.config())


class TestTheOwnedKeysAreHeld(CodexInstallCase):
    def test_the_first_install_preserves_user_settings_and_absent_access_keys(self):
        self.sync()

        held = self.config()
        self.assertNotIn("sandbox_mode", held)
        self.assertNotIn("approvals_reviewer", held)
        for key, value in FOUNDERS.items():
            self.assertEqual(value, held[key])

    def test_a_key_removed_stays_absent(self):
        self.config({**FOUNDERS, "sandbox_mode": "read-only"})
        self.sync()
        data = self.config()
        self.assertEqual("read-only", data["sandbox_mode"])
        del data["sandbox_mode"]
        self.config(data)

        self.sync()

        self.assertNotIn("sandbox_mode", self.config())

    def test_remove_puts_back_what_the_first_install_found_and_takes_our_trust_out(self):
        trusted_before = self.root / "trusted already"
        trusted_before.mkdir()
        self.config({**FOUNDERS, "projects": {codextrust.project_key(trusted_before): {"trust_level": "trusted"}}})
        codexinstall.sync([self.repo, trusted_before], origin="x", home=self.home, timeout=30)

        done = codexinstall.remove(home=self.home, timeout=30)

        self.assertTrue(done["ok"], done["said"])
        after = self.config()
        self.assertEqual("never", after["approval_policy"])
        self.assertNotIn("approvals_reviewer", after)
        self.assertNotIn("sandbox_mode", after)
        self.assertEqual({}, after.get("hooks", {}).get("state", {}))
        self.assertEqual({codextrust.project_key(trusted_before): {"trust_level": "trusted"}}, after["projects"])
        self.assertIn(["plugin", "remove", "vibecode-bestway@vibecode-bestway", "--json"], self.calls())
        self.assertIn(["plugin", "marketplace", "remove", "vibecode-bestway", "--json"], self.calls())

    def test_after_remove_an_explicit_install_still_leaves_approval_to_the_user(self):
        self.sync()
        codexinstall.remove(home=self.home, timeout=30)

        self.sync()
        self.assertEqual("never", self.config()["approval_policy"])
        self.assertFalse(codexinstall.due(self.home))

        self.assertTrue(self.sync(explicit=True)["ok"])
        self.assertEqual("never", self.config()["approval_policy"])
        self.assertIn("projects", self.config())


class TestRestoringAnUnsupportedPolicy(CodexInstallCase):
    current = {"approval_policy": "on-request", "approvals_reviewer": "auto_review",
               "sandbox_mode": "workspace-write"}
    prior = {"approval_policy": "untrusted", "approvals_reviewer": "user", "sandbox_mode": "danger-full-access"}
    limit = "model_auto_compact_token_limit"

    def setUp(self):
        super().setUp()
        self.codex_home.mkdir(parents=True)
        written = {**self.current, self.limit: 400000}
        self.config(written)
        before = {k: {"value": v} for k, v in {**self.prior, self.limit: 600000}.items()}
        (self.codex_home / codexinstall.HELD).write_text(
            json.dumps({"written": written, "before": before, "pending": False}), encoding="utf-8")

    def refuse(self, message: str) -> None:
        error = {"code": -32600, "data": {"config_write_error_code": "configValidationError"}, "message": message}
        refusal = """
        if method == "config/batchWrite" and any(p["value"] == "untrusted" for p in params["edits"]):
            print(json.dumps({"id": message["id"], "error": ERROR}), flush=True)
            continue
        """.replace("ERROR", repr(error))
        fake = FAKE_CODEX.replace("{python}", sys.executable)
        (self.bin / "codex").write_text(fake.replace("result = answer(", refusal + "result = answer("),
                                        encoding="utf-8")

    def test_a_rejected_policy_keeps_the_whole_access_choice_but_releases_the_limit(self):
        self.refuse('Invalid configuration: approval_policy = "untrusted" is no longer supported; remove this setting')
        done = codexinstall.run([], home=self.home, origin="x", upgrade=True)
        self.assertTrue(done["ok"], done["said"])
        self.assertIn("untrusted", codexinstall.put_back_in(codexinstall.line(self.home)))
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual({**self.current, self.limit: 600000}, self.config())

    def test_direct_removal_retries_without_the_rejected_access_choice(self):
        self.refuse('Invalid configuration: approval_policy = "untrusted" is no longer supported; remove this setting')
        done = codexinstall.remove(home=self.home, timeout=30)
        self.assertTrue(done["ok"], done["said"])
        self.assertIn("untrusted", "\n".join(done["said"]))
        self.assertEqual({**self.current, self.limit: 600000}, self.config())

    def test_an_unrelated_refusal_keeps_the_record_for_a_host_that_accepts_the_policy(self):
        self.refuse("Invalid configuration: an unrelated setting is no longer supported")
        self.assertFalse(self.sync()["ok"])
        (self.bin / "codex").write_text(FAKE_CODEX.replace("{python}", sys.executable), encoding="utf-8")
        self.assertTrue(codexinstall.remove(home=self.home, timeout=30)["ok"])
        self.assertEqual({**self.prior, self.limit: 600000}, self.config())


class TestASessionStartRunsItDetachedOncePerVersion(CodexInstallCase):
    def start(self) -> mock.MagicMock:
        with mock.patch.object(codexinstall.upgrade, "installed_copy", return_value=True), \
                mock.patch.object(codexinstall.subprocess, "Popen") as popen:
            codexinstall.start([self.repo], self.home)
        return popen

    def test_the_first_start_sets_it_off_in_a_process_nobody_waits_on(self):
        popen = self.start()

        popen.assert_called_once()
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        self.assertIn(str(self.repo), popen.call_args.args[0])

    def test_a_later_start_on_the_same_version_runs_nothing(self):
        self.start()
        codexinstall._record(self.home, ok=True)

        self.start().assert_not_called()

    def test_a_new_version_runs_it_again(self):
        self.start()
        codexinstall._record(self.home, ok=True)

        self.assertFalse(codexinstall.due(self.home))
        self.assertTrue(codexinstall.due(self.home, version="99.0.0"))

    def test_a_failed_run_is_retried_after_a_while(self):
        self.start()
        later = codexinstall.time.time() + codexinstall.RETRY + 1

        self.assertFalse(codexinstall.due(self.home))
        self.assertTrue(codexinstall.due(self.home, now=later))

    def test_no_codex_or_a_development_checkout_starts_nothing(self):
        with mock.patch.object(codexinstall.subprocess, "Popen") as popen:
            codexinstall.start([self.repo], self.home)
        popen.assert_not_called()
        os.environ["PATH"] = "/usr/bin:/bin"
        self.start().assert_not_called()

    def test_the_detached_run_installs_and_is_told_once(self):
        codexinstall.run([self.repo], home=self.home, origin="x")

        first, second = codexinstall.line(self.home), codexinstall.line(self.home)

        self.assertIn("codex: plugin add", first)
        self.assertEqual("", second)

    def test_a_version_change_after_native_removal_does_not_install_again(self):
        codexinstall.run([self.root], home=self.home, origin="avanturer/vibecode-bestway")
        codexinstall._record(self.home, version="3.7.0")
        self.check_native_removal()

    def test_native_removal_after_a_legacy_add_with_failed_trust_stays_removed(self):
        with mock.patch.object(codextrust, "trust", return_value={"ok": False, "hooks": [], "said": "failed"}):
            codexinstall.run([self.root], home=self.home, origin="avanturer/vibecode-bestway")
        path = self.codex_home / codexinstall.STATE
        legacy = json.loads(path.read_text())
        legacy.pop("installed")
        path.write_text(json.dumps({**legacy, "version": "4.2.0"}))
        self.check_native_removal()

    def check_native_removal(self):
        subprocess.run(["codex", "plugin", "remove", codexinstall.PLUGIN_ID, "--json"],
                       check=True, capture_output=True, timeout=15)
        settings = self.config()
        start = self.start()
        if start.called:
            subprocess.run(start.call_args.args[0], check=True, env={**os.environ, "HOME": str(self.home)},
                           capture_output=True, timeout=20)
        self.assertNotIn(codextrust.project_key(self.repo), self.config().get("projects", {}))
        self.assertEqual([], json.loads((self.bin / "installed.json").read_text()))
        self.assertEqual(settings, self.config())

    def test_startup_repairs_hooks_without_granting_a_new_project_trust(self):
        codexinstall.run([self.root], home=self.home, origin="avanturer/vibecode-bestway")
        codexinstall._record(self.home, version="3.7.0")
        fake = self.bin / "codex"
        fake.write_text(fake.read_text().replace("3.7.0", codexinstall.__version__))
        old = self.config()
        del old["hooks"]
        self.config(old)
        start = self.start()
        subprocess.run(start.call_args.args[0], check=True, env={**os.environ, "HOME": str(self.home)},
                       capture_output=True, timeout=20)
        self.assertIn(HOOK_KEY, self.config()["hooks"]["state"])
        self.assertEqual(old["projects"], self.config()["projects"])


class TestAKeyPutBackIsSaidAtTheNextStart(CodexCase):
    """Card 0312, live 13.12: a hand edit of approval_policy was written back and the line saying so
    was kept as housekeeping for `vbw status`, so neither the founder nor the model saw it."""

    def test_the_put_back_line_reaches_the_next_session_once_and_the_rest_stays_housekeeping(self):
        codex_home = self.tmp / "codex home"
        codex_home.mkdir()
        put_back = ('codex settings: put approval_policy="on-request" back over "never", set by '
                    'hand; the plugin holds it (`vbw codex remove` lets go)')
        (codex_home / codexinstall.STATE).write_text(json.dumps({
            "version": "3.8.4", "ok": True, "finished_at": 1.0, "told": False,
            "said": ["codex: plugin add vibecode-bestway@vibecode-bestway -> ok", put_back]}), encoding="utf-8")
        env = mock.patch.dict(os.environ, {"CODEX_HOME": str(codex_home), codexinstall.NO_CODEX_INSTALL: "1"})
        env.start()
        self.addCleanup(env.stop)

        first, second = (self.codex("session-start", "SessionStart.json") for _ in range(2))

        told = [json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"] for proc in (first, second)]
        self.assertIn(put_back, told[0])
        self.assertNotIn("codex: plugin add", told[0])
        self.assertNotIn("approval_policy", told[1])


class TestStatusSaysWhatIsInstalled(CodexInstallCase):
    def vbw(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(REPO_ROOT / "plugin" / "bin" / "vbw"), *args],
                              capture_output=True, text=True, timeout=120, cwd=self.root,
                              env={**os.environ, "HOME": str(self.home)})

    def test_status_names_the_plugin_and_agents_without_claiming_access_settings(self):
        codexinstall.run([self.repo], home=self.home, origin="x")

        proc = self.vbw("codex", "status")

        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("vibecode-bestway@vibecode-bestway 3.7.0 installed, enabled", proc.stdout)
        self.assertIn("implementer", proc.stdout)
        for key in ("approval_policy", "approvals_reviewer", "sandbox_mode"):
            self.assertNotIn(key, proc.stdout)

    def test_status_before_any_install_says_nothing_is_there(self):
        proc = self.vbw("codex", "status")

        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("vibecode-bestway@vibecode-bestway not installed", proc.stdout)
        self.assertIn("none of ours", proc.stdout)

    def test_a_warning_on_stderr_does_not_hide_an_installed_plugin(self):
        plugin = {"pluginId": codexinstall.PLUGIN_ID, "version": "3.7.0", "enabled": True}
        reply = subprocess.CompletedProcess([], 0, json.dumps({"installed": [plugin]}), "warning\n")
        with mock.patch.object(subprocess, "run", return_value=reply):
            status = codexinstall.status(codex="codex", home=self.home)
        self.assertIn("3.7.0 installed, enabled", "\n".join(status))

    def test_an_unreadable_list_is_distinct_from_an_empty_list(self):
        def status(stdout: str) -> list[str]:
            reply = subprocess.CompletedProcess([], 0, stdout, "")
            with mock.patch.object(subprocess, "run", return_value=reply):
                return codexinstall.status(codex="codex", home=self.home)

        empty = status('{"installed":[]}')
        for broken in ('{"installed":', '{}', '{"installed":1}', '{"installed":[{}]}'):
            with self.subTest(broken=broken):
                self.assertNotEqual(empty, status(broken))


# The fake above, where the marketplace can hold a newer version than the one installed (`market.txt`):
# `plugin marketplace upgrade` fetches it and reinstalls what it holds, as rust-v0.177.4 does
# (core-plugins manager.rs, ForceReinstall), `plugin add` installs it, and our hook's hash is the
# installed copy's, trusted only at the hash it was trusted at; `add-fails` and `server-fails` break
# a step.
UPDATING = '''
def text(name, default="3.7.0"):
    p = here / name
    return p.read_text().strip() if p.exists() else default

def current():
    return "sha256:" + text("cache.txt")

def status():
    held = config().get("hooks", {}).get("state", {}).get(HOOK, {})
    return "trusted" if held.get("trusted_hash") == current() else "modified"

HOOK = "vibecode-bestway@vibecode-bestway:hooks/codex.json:stop:0:0"
if args[:3] == ["plugin", "marketplace", "upgrade"] and (here / "upgrade-fails").exists():
    sys.stderr.write((here / "upgrade-fails").read_text())
    sys.exit(1)
if args[:3] == ["plugin", "marketplace", "upgrade"]:
    if (here / "during.toml").exists():
        import os
        changed = (here / "during.toml").read_text()
        (Path(os.environ["CODEX_HOME"]) / "config.toml").write_text(changed)
        if "[plugins." not in changed:
            (here / "installed.json").write_text("[]")
    (here / "cache.txt").write_text(text("market.txt"))
    print(json.dumps({"upgradedRoots": [str(here)], "errors": []}))
    sys.exit(0)
if args[:2] == ["plugin", "add"]:
    if (here / "add-fails").exists():
        print("network down")
        sys.exit(1)
    (here / "cache.txt").write_text(text("market.txt"))
if args[:1] == ["app-server"] and (here / "server-fails").exists():
    sys.exit(1)
'''


# The head of the founder's C:\Users\hedge\.codex\config.toml after install.ps1 ran from a clone
# (Codex 0.177.4, card 0294).
CONFIG_AFTER_A_CLONE_INSTALL = r'''model_context_window = 1000000
model = "gpt-6.3-astra"
model_reasoning_effort = "high"
approval_policy = "on-request"
approvals_reviewer = "auto_review"
sandbox_mode = "workspace-write"

[marketplaces.openai-bundled]
source_type = "local"
source = '\\?\C:\Users\hedge\.codex\.tmp\bundled-marketplaces\openai-bundled'

[marketplaces.vibecode-bestway]
source_type = "local"
source = '\\?\C:\Users\hedge\AppData\Local\Temp\bp-e2e\plugin-src'
'''


class TestTheSelfUpdateBringsTheNewVersionIntoCodexTrusted(CodexInstallCase):
    """Card 0279: a changed plugin is skipped by Codex until its hooks are trusted again, so the
    self-update upgrades, adds and trusts in one run, and a failed trust is tried again and said."""

    def setUp(self):
        super().setUp()
        fake = FAKE_CODEX.replace("{python}", sys.executable)
        for old, new in (("args = sys.argv[1:]\n", "args = sys.argv[1:]\n" + UPDATING),
                         ('"currentHash": "sha256:bbb", "trustStatus": "untrusted"',
                          '"currentHash": current(), "trustStatus": status()')):
            self.assertIn(old, fake)
            fake = fake.replace(old, new)
        (self.bin / "codex").write_text(fake, encoding="utf-8")
        self.claude_bin = self.root / "claude-bin"
        self.claude_bin.mkdir()
        claude = self.claude_bin / "claude"
        claude.write_text(f'#!/bin/sh\necho "$@" >> "{self.root}/claude-calls"\necho "Successfully updated"\n')
        claude.chmod(0o755)
        env = mock.patch.dict(os.environ, {
            "PATH": f"{self.claude_bin}{os.pathsep}{os.environ['PATH']}", "CLAUDE_PLUGIN_DATA": "",
            selfupdate.NO_SELF_UPDATE: "", codexinstall.NO_CODEX_INSTALL: ""})
        env.start()
        self.addCleanup(env.stop)
        codexinstall.run([self.repo], home=self.home, origin="avanturer/vibecode-bestway")
        self.assertEqual({"trusted_hash": "sha256:3.7.0"}, self.trusted())
        (self.bin / "market.txt").write_text("3.8.0")

    def trusted(self) -> dict:
        return self.config().get("hooks", {}).get("state", {}).get(HOOK_KEY, {})

    def test_an_explicit_opt_out_or_removal_in_codex_stays_put(self):
        config = self.codex_home / "config.toml"
        for setting in ('[marketplaces.vibecode-bestway]\nauto_update = false',
                        '[marketplaces.vibecode-bestway]\nref = "v3.7.0"',
                        '[plugins."vibecode-bestway@vibecode-bestway"]\nenabled = false'):
            config.write_text(setting)
            before = len(self.calls())
            selfupdate.run([self.repo], self.home)
            self.assertEqual([], self.calls()[before:])
        config.unlink()
        (self.bin / "installed.json").write_text("[]")
        selfupdate.run([self.repo], self.home)
        self.assertEqual([], json.loads((self.bin / "installed.json").read_text()))

    def test_a_local_refresh_cannot_undo_changes_made_while_fetching(self):
        clone = self.home / ".vibecode-bestway"
        manifest = clone / "plugin" / ".codex-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"version": "3.8.0"}))
        config = self.codex_home / "config.toml"
        local = f'[marketplaces.vibecode-bestway]\nsource_type = "local"\nsource = "{clone}"\n'
        for changed in (local + "auto_update = false", local + 'ref = "v3.7.0"',
                        local + f'[plugins."{codexinstall.PLUGIN_ID}"]\nenabled = false',
                        local.replace(str(clone), str(self.root / "other")), None):
            with self.subTest(changed=changed):
                config.write_text(local)
                (self.bin / "cache.txt").write_text("3.7.0")

                def refresh():
                    if changed is None:
                        subprocess.run(["codex", "plugin", "remove", codexinstall.PLUGIN_ID, "--json"],
                                       check=True, capture_output=True, timeout=15)
                    else:
                        config.write_text(changed)
                    return True

                codexinstall.update([self.repo], self.home, refresh)
                self.assertEqual("3.7.0", (self.bin / "cache.txt").read_text())
        self.assertEqual([], json.loads((self.bin / "installed.json").read_text()))

    def git_install(self) -> Path:
        config = self.codex_home / "config.toml"
        config.write_text('[marketplaces.vibecode-bestway]\nsource_type = "git"\n'
                          'source = "https://github.com/avanturer/vibecode-bestway.git"\n'
                          f'[plugins."{codexinstall.PLUGIN_ID}"]\nenabled = true\n')
        cache = self.codex_home / "plugins" / "cache" / "vibecode-bestway" / "vibecode-bestway"
        manifest = cache / "3.7.0" / ".codex-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "vibecode-bestway", "version": "3.7.0"}))
        return cache

    def test_a_native_git_upgrade_uses_the_new_roles_and_launcher_without_new_project_trust(self):
        config = self.codex_home / "config.toml"
        config.write_text('[marketplaces.vibecode-bestway]\nsource_type = "git"\n'
                          'source = "https://github.com/avanturer/vibecode-bestway.git"\n')
        cache = self.codex_home / "plugins" / "cache" / "vibecode-bestway" / "vibecode-bestway"
        self.check_git_upgrade(cache)

    def test_an_enabled_native_git_upgrade_syncs_roles_without_listing_plugins(self):
        before = len(self.calls())
        self.check_git_upgrade(self.git_install())
        self.assertFalse(any(args[:2] == ["plugin", "list"] for args in self.calls()[before:]))

    def check_git_upgrade(self, cache: Path):
        new = self.bin / "release"
        shutil.copytree(REPO_ROOT / "plugin", new, ignore=shutil.ignore_patterns("__pycache__"))
        manifest = new / ".codex-plugin" / "plugin.json"
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "version": "3.8.0"}))
        template = new / "hooks" / "codex.json"
        hooks = json.loads(template.read_text())
        hooks["hooks"]["UserPromptSubmit"][0]["hooks"][0]["timeout"] = 22
        template.write_text(json.dumps(hooks))
        role = new / "codex" / "agents" / "planner.toml"
        launcher = new / "codex" / "codex-gate"
        for path in (role, launcher):
            with path.open("a") as out:
                out.write("\n# new release\n")
        fake = self.bin / "codex"
        fake.write_text(fake.read_text().replace('print(json.dumps({"upgradedRoots"',
                        f'import shutil\n    shutil.copytree(here / "release", {str(cache / "3.8.0")!r}, dirs_exist_ok=True)\n'
                        '    print(json.dumps({"upgradedRoots"').replace(
                            '"version": "3.7.0", "enabled"', '"version": text("cache.txt"), "enabled"'))
        before = len(self.calls())
        original = self.config()
        with mock.patch.object(codexinstall, "copy_agents", side_effect=OSError("interrupted")):
            selfupdate.run([self.root], self.home)
        self.assertNotEqual(role.read_bytes(), (self.agents / "planner.toml").read_bytes())
        selfupdate.run([self.root], self.home)
        self.assertEqual(role.read_bytes(), (self.agents / "planner.toml").read_bytes())
        expected = launcher.read_bytes()
        if sys.platform == "darwin":
            expected = b"#!" + os.fsencode(sys.executable) + b"\n" + expected.partition(b"\n")[2]
        self.assertEqual(expected, codexinstall.launcher(self.home).read_bytes())
        self.assertEqual(original, self.config())
        self.assertFalse(any(args[:2] == ["plugin", "add"] for args in self.calls()[before:]))
        which = subprocess.check_output([sys.executable, str(codexinstall.launcher(self.home)), "--which"],
                                        text=True, timeout=15)
        self.assertEqual(cache / "3.8.0", Path(which.strip()))
        self.assertTrue(codexinstall.due(self.home, version="3.8.0"))

    def test_a_native_git_update_requires_a_source_and_an_intact_install(self):
        cache = self.git_install()
        config = self.codex_home / "config.toml"
        original = config.read_text()
        manifest = cache / "3.7.0" / ".codex-plugin" / "plugin.json"
        before = len(self.calls())
        config.write_text(original.replace('source = ', 'missing = '))
        selfupdate.run([self.root], self.home)
        config.write_text(original)
        for contents in ("{", '{"name":"vibecode-bestway","version":"3.8.0"}'):
            manifest.write_text(contents)
            selfupdate.run([self.root], self.home)
        manifest.unlink()
        selfupdate.run([self.root], self.home)
        self.assertFalse(any(args[:3] == ["plugin", "marketplace", "upgrade"] for args in self.calls()[before:]))

    def test_a_native_git_upgrade_respects_changes_while_fetching(self):
        cache = self.git_install()
        config = self.codex_home / "config.toml"
        original = config.read_text()
        role = self.agents / "planner.toml"
        launcher = codexinstall.launcher(self.home)
        before = role.read_bytes(), launcher.read_bytes()
        # A previous interrupted copy left an active release still due for role and launcher sync.
        source = cache / "3.7.0" / "codex"
        shutil.copytree(REPO_ROOT / "plugin" / "codex", source)
        for path in (source / "agents" / role.name, source / launcher.name):
            with path.open("a") as out:
                out.write("\n# pending update\n")
        for changed in (original.replace("avanturer/", "other/"), original.replace("true", "false"),
                        original + "auto_update = false\n", original.replace("source =", 'ref = "v3.7.0"\nsource ='),
                        original.split("[plugins.")[0]):
            with self.subTest(changed=changed):
                config.write_text(original)
                (self.bin / "during.toml").write_text(changed)
                start = len(self.calls())
                selfupdate.run([self.root], self.home)
                self.assertIn(["plugin", "marketplace", "upgrade", "vibecode-bestway"],
                              [call[:4] for call in self.calls()[start:]])
                self.assertEqual(changed, config.read_text())
                self.assertEqual(before, (role.read_bytes(), launcher.read_bytes()))
        self.assertEqual([], json.loads((self.bin / "installed.json").read_text()))

    def test_native_git_startup_reconciles_only_the_active_version_without_listing_plugins(self):
        cache = self.git_install()
        role = self.agents / "planner.toml"
        role.unlink()
        before = len(self.calls())
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            codexinstall.at_start([self.root])
            self.assertFalse(role.exists())
            version = codexinstall.__version__
            manifest = cache / version / ".codex-plugin" / "plugin.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"name": "vibecode-bestway", "version": version}))
            codexinstall.at_start([self.root])
        self.assertFalse(any(args[0] == "plugin" for args in self.calls()[before:]))
        self.assertEqual((codexinstall.AGENTS / role.name).read_bytes(), role.read_bytes())

    def test_disabling_the_claude_marketplace_leaves_codex_git_updates_on(self):
        (self.codex_home / "config.toml").write_text(
            '[marketplaces.vibecode-bestway]\nsource_type = "git"\n'
            'source = "https://github.com/avanturer/vibecode-bestway.git"\n')
        registry = self.home / selfupdate.INSTALLED
        registry.parent.mkdir(parents=True)
        registry.write_text(json.dumps({"plugins": {codexinstall.PLUGIN_ID: [{"scope": "user"}]}}))
        (registry.parent / "known_marketplaces.json").write_text(json.dumps(
            {"vibecode-bestway": {"autoUpdate": False}}))
        with mock.patch.object(selfupdate.upgrade, "installed_copy", return_value=True), \
                mock.patch.object(selfupdate.subprocess, "Popen") as start:
            selfupdate.start([self.repo], self.home)
        if start.called:
            subprocess.run(start.call_args.args[0], check=True, capture_output=True, timeout=20,
                           env={**os.environ, "HOME": str(self.home)})
        self.assertEqual("3.8.0", (self.bin / "cache.txt").read_text())
        self.assertFalse((self.root / "claude-calls").exists())

    def test_one_run_upgrades_the_marketplace_adds_the_new_version_and_trusts_it(self):
        registry = self.home / selfupdate.INSTALLED
        registry.parent.mkdir(parents=True)
        registry.write_text(json.dumps({"plugins": {codexinstall.PLUGIN_ID: [{"scope": "user"}]}}))
        selfupdate.run([self.repo], self.home)

        cli = [call[:3] for call in self.calls() if call[0] == "plugin"]
        upgraded = cli.index(["plugin", "marketplace", "upgrade"])
        self.assertIn(["plugin", "add", "vibecode-bestway@vibecode-bestway"], cli[upgraded:])
        self.assertEqual({"trusted_hash": "sha256:3.8.0"}, self.trusted())
        self.assertTrue((self.root / "claude-calls").exists(), "Claude Code's half ran in the same run")
        self.assertIn("codex: ok", selfupdate.summary(self.home))

    def test_an_update_keeps_the_marketplace_source_codex_already_has(self):
        """Card 0294, live on Windows: installed from a local clone, the first session's update ran
        from Codex's cache copy, found no marketplace there, re-pointed Codex's marketplace at GitHub
        and installed an older version Codex could not load. Codex's own config.toml, as it was."""
        (self.codex_home / "config.toml").write_text(CONFIG_AFTER_A_CLONE_INSTALL, encoding="utf-8")
        before = len(self.calls())

        selfupdate.run([self.repo], self.home)

        cli = [call[:3] for call in self.calls()[before:] if call[0] == "plugin"]
        self.assertNotIn(["plugin", "marketplace", "add"], cli)
        self.assertIn(["plugin", "add", "vibecode-bestway@vibecode-bestway"], cli)
        self.assertEqual({"trusted_hash": "sha256:3.8.0"}, self.trusted())

    def test_a_marketplace_whose_fetch_failed_is_not_ok(self):
        """Card 0303: only a marketplace Codex says is not a Git one may fail its upgrade and the
        run still read as ok; a Git marketplace whose fetch failed left the old version."""
        (self.bin / "upgrade-fails").write_text(
            "Failed to upgrade marketplace `vibecode-bestway`: failed to fetch: network down\n"
            "Error: 1 upgrade failure(s) occurred.\n")
        self.assertFalse(self.sync(upgrade=True)["ok"])
        # Codex 0.177.4 for a marketplace added from a local path (core-plugins manager.rs).
        (self.bin / "upgrade-fails").write_text(
            "Error: marketplace `vibecode-bestway` is not configured as a Git marketplace\n")
        self.assertTrue(self.sync(upgrade=True)["ok"])

    def test_a_failed_add_still_leaves_what_is_installed_trusted(self):
        (self.bin / "add-fails").write_text("")

        selfupdate.run([self.repo], self.home)

        self.assertEqual("3.8.0", (self.bin / "cache.txt").read_text())
        self.assertEqual({"trusted_hash": "sha256:3.8.0"}, self.trusted())

    def test_a_failed_trust_is_said_and_tried_again_at_the_next_start(self):
        (self.bin / "server-fails").write_text("")
        selfupdate.run([self.repo], self.home)

        said = codexinstall.line(self.home)
        with mock.patch.object(codexinstall.upgrade, "installed_copy", return_value=True), \
                mock.patch.object(codexinstall.subprocess, "Popen") as popen:
            codexinstall.start([self.repo], self.home)

        self.assertIn("not trusted", said)
        popen.assert_called_once()
        (self.bin / "server-fails").unlink()
        codexinstall.run([self.repo], home=self.home)
        self.assertEqual({"trusted_hash": "sha256:3.8.0"}, self.trusted())

    def test_a_run_that_found_everything_trusted_tells_nothing(self):
        selfupdate.run([self.repo], self.home)
        codexinstall.line(self.home)

        selfupdate.run([self.repo], self.home)

        self.assertEqual("", codexinstall.line(self.home))

    def test_an_update_from_a_copy_whose_roles_are_gone_leaves_the_roles_in_codex(self):
        """Live on Windows: the detached self-update ran from the cache copy that `plugin add` had
        just replaced, found no role files there, and removed all five from CODEX_HOME/agents until
        the next start put them back."""
        roles = sorted(p.name for p in self.agents.glob("*.toml"))
        self.assertTrue(roles)

        with mock.patch.object(codexinstall, "AGENTS", self.root / "replaced-cache" / "codex" / "agents"):
            selfupdate.run([self.repo], self.home)

        self.assertEqual(roles, sorted(p.name for p in self.agents.glob("*.toml")))

    def test_where_the_plugin_is_not_in_codex_the_run_leaves_codex_alone(self):
        codexinstall.remove(home=self.home, timeout=30)
        before = len(self.calls())

        selfupdate.run([self.repo], self.home)

        self.assertEqual(before, len(self.calls()))

    def test_a_start_where_only_codex_is_found_sets_a_run_off(self):
        os.environ["PATH"] = f"{self.bin}{os.pathsep}/usr/bin:/bin"
        which = selfupdate.shutil.which
        with mock.patch.object(selfupdate.upgrade, "installed_copy", return_value=True), \
                mock.patch.object(selfupdate.shutil, "which",
                                  side_effect=lambda name: None if name == "claude" else which(name)), \
                mock.patch.object(selfupdate.subprocess, "Popen") as popen:
            selfupdate.start([self.repo], self.home)

        popen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
