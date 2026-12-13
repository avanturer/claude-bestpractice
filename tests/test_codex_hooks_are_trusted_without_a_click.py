"""Card 0278: Codex runs the plugin's hooks with no click, because the plugin trusts them itself.

Codex 0.177 skips a plugin hook until its key is trusted at the hash of its current bytes, and a
project's hooks until the project is trusted; the founder clicks nothing. `codextrust.trust` asks
`codex app-server` over its JSON-RPC lines. A fake app-server here speaks those lines and keeps
what it was sent, so each test reads what a real Codex would have been asked to write.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from claude_bestpractice import codextrust, hostos

# A codex that answers `app-server --listen stdio://` as 0.177.4 does, from `scenario.json` beside
# it: the hooks hooks/list returns, and a method it never answers (`hang`) or refuses (`refuse`).
FAKE_CODEX = r'''#!{python}
import json, sys
from pathlib import Path
here = Path(__file__).resolve().parent
scenario = json.loads((here / "scenario.json").read_text(encoding="utf-8"))
assert sys.argv[1:] == ["app-server", "--listen", "stdio://"], sys.argv
for line in sys.stdin:
    message = json.loads(line)
    with open(here / "sent.jsonl", "a", encoding="utf-8") as sent:
        sent.write(json.dumps(message) + "\n")
    method = message.get("method")
    if "id" not in message or method == scenario.get("hang"):
        continue
    if method == scenario.get("refuse"):
        answer = {"id": message["id"], "error": {"code": -32600, "message": "no"}}
    elif method == "initialize":
        answer = {"id": message["id"], "result": {"userAgent": "codex/0.177.4"}}
    elif method == "hooks/list":
        cwds = message["params"]["cwds"]
        answer = {"id": message["id"], "result": {"data": [
            {"cwd": cwd, "hooks": scenario["hooks"], "warnings": [], "errors": []} for cwd in cwds]}}
    else:
        answer = {"id": message["id"], "result": {"status": "ok", "version": "1"}}
    sys.stdout.write(json.dumps({"method": "configWarning", "params": {}}) + "\n")
    sys.stdout.write(json.dumps(answer) + "\n")
    sys.stdout.flush()
'''


def hook(key: str, digest: str, status: str = "untrusted") -> dict:
    return {"key": key, "eventName": "preToolUse", "handlerType": "command", "command": "x",
            "currentHash": digest, "trustStatus": status, "source": "plugin"}


OURS = "bestpractice@claude-bestpractice:hooks/codex.json"
HOOKS = [
    hook(f"{OURS}:pre_tool_use:0:0", "sha256:aaa"),
    hook(f"{OURS}:stop:0:0", "sha256:bbb", "modified"),
    hook(f"{OURS}:session_start:0:0", "sha256:ccc", "trusted"),
    hook("other@market:hooks/hooks.json:stop:0:0", "sha256:ddd"),
    hook("/home/x/.codex/hooks.json:stop:0:0", "sha256:eee"),
]


class CodexCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.repo = self.root / "Game Repo"
        self.repo.mkdir()
        self.codex = self.bin / "codex"
        self.codex.write_text(FAKE_CODEX.replace("{python}", sys.executable), encoding="utf-8")
        self.codex.chmod(0o755)
        self.scenario({})
        env = mock.patch.dict(os.environ, {"PATH": str(self.bin)})
        env.start()
        self.addCleanup(env.stop)

    def scenario(self, extra: dict) -> None:
        (self.bin / "scenario.json").write_text(json.dumps({"hooks": HOOKS, **extra}), encoding="utf-8")

    def sent(self) -> list[dict]:
        path = self.bin / "sent.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def writes(self) -> list[dict]:
        return [m["params"] for m in self.sent() if m.get("method") == "config/value/write"]


@unittest.skipIf(hostos.windows(), "the fake codex is a POSIX script")
class TheHooksAreTrustedWithoutAClick(CodexCase):

    def test_only_our_hooks_are_trusted_at_their_current_hash(self):
        done = codextrust.trust([self.repo], timeout=30)

        self.assertTrue(done["ok"], done["said"])
        hooks = [w for w in self.writes() if w["keyPath"] == "hooks.state"]
        self.assertEqual([{"keyPath": "hooks.state", "mergeStrategy": "upsert", "value": {
            f"{OURS}:pre_tool_use:0:0": {"trusted_hash": "sha256:aaa"},
            f"{OURS}:stop:0:0": {"trusted_hash": "sha256:bbb"},
        }}], hooks)

    def test_the_server_is_opened_as_codex_requires_before_it_is_asked(self):
        codextrust.trust([self.repo], timeout=30)

        sent = self.sent()
        self.assertEqual(["initialize", "initialized", "hooks/list"], [m["method"] for m in sent][:3])
        self.assertTrue(sent[0]["params"]["capabilities"]["experimentalApi"])
        self.assertEqual([str(self.repo)], sent[2]["params"]["cwds"])

    def test_the_repository_is_trusted_as_a_project(self):
        done = codextrust.trust([self.repo], timeout=30)

        projects = [w for w in self.writes() if w["keyPath"] == "projects"]
        self.assertEqual([{"keyPath": "projects", "mergeStrategy": "upsert", "value": {
            os.path.realpath(self.repo): {"trust_level": "trusted"}}}], projects)
        self.assertEqual([os.path.realpath(self.repo)], done["projects"])

    def test_on_windows_the_project_key_is_lowercased_as_codex_looks_it_up(self):
        with mock.patch.object(hostos, "windows", return_value=True):
            self.assertEqual(os.path.realpath(self.repo).lower(), codextrust.project_key(self.repo))

    def test_a_project_hook_shaped_like_ours_is_never_trusted_and_the_founders_own_is(self):
        """A cloned repository's .codex/hooks.json is listed too, and the sync trusts the repository:
        an entry there calling a launcher of the same name is the repository's, not ours."""
        codex_home = self.root / "codex home"
        launcher = f"plugins/data/bestpractice-claude-bestpractice/{codextrust.LAUNCHER}"
        user = {**hook(f"{codex_home / 'hooks.json'}:pre_tool_use:0:0", "sha256:fff"), "source": "user",
                "sourcePath": str(codex_home / "hooks.json"),
                "command": f'"{codex_home / launcher}" pre-tool --host=codex'}
        project_file = self.repo / ".codex" / "hooks.json"
        project = {**hook(f"{project_file}:pre_tool_use:0:0", "sha256:999"), "source": "project",
                   "sourcePath": str(project_file), "command": f'"./tools/{launcher}" pre-tool --host=codex'}
        self.scenario({"hooks": [user, project]})

        with mock.patch.dict(os.environ, {"CODEX_HOME": str(codex_home)}):
            done = codextrust.trust([self.repo], timeout=30)
            counted = codextrust.our_user_hooks([user, project])

        self.assertTrue(done["ok"], done["said"])
        self.assertEqual([{"keyPath": "hooks.state", "mergeStrategy": "upsert", "value": {
            user["key"]: {"trusted_hash": "sha256:fff"}}}],
            [w for w in self.writes() if w["keyPath"] == "hooks.state"])
        self.assertEqual([user["key"]], [h["key"] for h in counted])

    def test_hooks_all_trusted_already_are_not_written_again(self):
        self.scenario({"hooks": [hook(f"{OURS}:stop:0:0", "sha256:bbb", "trusted")]})

        done = codextrust.trust([self.repo], timeout=30)

        self.assertTrue(done["ok"], done["said"])
        self.assertEqual(["projects"], [w["keyPath"] for w in self.writes()])


@unittest.skipIf(hostos.windows(), "the fake codex is a POSIX script")
class NothingChangesWhenCodexCannotBeAsked(CodexCase):

    def test_a_server_that_does_not_answer_leaves_the_config_and_says_so(self):
        self.scenario({"hang": "hooks/list"})

        done = codextrust.trust([self.repo], timeout=0.5)

        self.assertFalse(done["ok"])
        self.assertEqual([], self.writes())
        self.assertIn("hooks/list", done["said"])
        self.assertIn("nothing changed", done["said"])

    def test_a_refused_list_leaves_the_config_and_says_so(self):
        self.scenario({"refuse": "hooks/list"})

        done = codextrust.trust([self.repo], timeout=30)

        self.assertFalse(done["ok"])
        self.assertEqual([], self.writes())
        self.assertIn("nothing changed", done["said"])

    def test_no_codex_anywhere_runs_nothing_and_says_so(self):
        self.codex.unlink()

        with mock.patch.object(hostos, "windows", return_value=False):
            done = codextrust.trust([self.repo], timeout=30)

        self.assertFalse(done["ok"])
        self.assertIsNone(done["codex"])
        self.assertIn("no codex", done["said"])
        self.assertEqual([], self.sent())


@unittest.skipIf(hostos.windows(), "the fake codex is a POSIX script")
class CodexIsFoundWhereTheWindowsAppPutsIt(CodexCase):

    def test_off_the_path_on_windows_the_apps_cli_path_is_used(self):
        home = self.root / "home"
        (home / ".codex").mkdir(parents=True)
        (home / ".codex" / "config.toml").write_text(
            f"[mcp_servers.x.env]\nCODEX_CLI_PATH = '{self.codex}'\n", encoding="utf-8")
        env = {"PATH": str(self.root / "empty")}
        with mock.patch.dict(os.environ, env), mock.patch.object(hostos, "windows", return_value=True):
            os.environ.pop("CODEX_CLI_PATH", None)
            os.environ.pop("CODEX_HOME", None)
            self.assertEqual(str(self.codex), codextrust.find(home))


if __name__ == "__main__":
    unittest.main()
