"""Card 0319: Codex goes on running the gates after the rename, and nothing of 3.8.5 runs beside them.

Codex runs every gate through one launcher in the plugin's data directory, named by user hooks in
`<CODEX_HOME>/hooks.json` (decision 0208); 3.8.5 put it in `plugins/data/bestpractice-claude-bestpractice/`
and marked the agent roles it wrote `# managed by bestpractice`. Under the new name the launcher finds the
copy Codex loads under `plugins/cache/vibecode-bestway/vibecode-bestway/`, a sync replaces the gates the
old launcher ran (the founder's own hooks stay), and roles the old name wrote are known as ours.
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

from helpers import REPO_ROOT

from vibecode_bestway import hostos

NEW = "vibecode-bestway"
OLD_DATA = Path("plugins") / "data" / "bestpractice-claude-bestpractice"
NEW_DATA = Path("plugins") / "data" / f"{NEW}-{NEW}"


class CodexHome(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="vibecode-bestway-test-"))
        self.addCleanup(hostos.remove_tree, self.home)
        self.codex = self.home / ".codex"
        self.codex.mkdir()
        env = {key: value for key, value in os.environ.items() if key != "CODEX_HOME"}
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)


class TestTheLauncherRunsTheCopyUnderTheNewName(CodexHome):
    def test_it_names_and_runs_the_version_codex_loads(self):
        data = self.codex / NEW_DATA
        data.mkdir(parents=True)
        shutil.copy(REPO_ROOT / "plugin" / "codex" / "codex-gate", data / "codex-gate")
        version = self.codex / "plugins" / "cache" / NEW / NEW / "4.0.0"
        (version / "bin").mkdir(parents=True)
        (version / "bin" / "session-start").write_text("print('the 4.0.0 gate ran')\n", encoding="utf-8")
        (version / ".codex-plugin").mkdir()
        (version / ".codex-plugin" / "plugin.json").write_text(json.dumps({"name": NEW, "hooks": {}}), encoding="utf-8")

        which = subprocess.run([sys.executable, str(data / "codex-gate"), "--which"], capture_output=True, text=True,
                               timeout=60, stdin=subprocess.DEVNULL)
        ran = subprocess.run([sys.executable, str(data / "codex-gate"), "session-start"], capture_output=True,
                             text=True, timeout=60, stdin=subprocess.DEVNULL)

        self.assertEqual((0, str(version)), (which.returncode, which.stdout.strip()), which.stderr)
        self.assertIn("the 4.0.0 gate ran", ran.stdout)


class TestASyncTakesOverTheOldLaunchersGates(CodexHome):
    def test_the_old_gates_go_the_new_ones_come_and_the_founders_stay(self):
        from vibecode_bestway import codexinstall

        old = self.codex / OLD_DATA / "codex-gate"
        hooks = {"hooks": {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [{"type": "command", "command": f'"{old}" pre-tool --host=codex',
                                               "commandWindows": f'& "{old}.cmd" pre-tool --host=codex',
                                               "timeout": 15}]},
                {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo the founders own"}]}],
            "SessionStart": [{"hooks": [{"type": "command", "command": f'"{old}" session-start --host=codex',
                                         "commandWindows": f'& "{old}.cmd" session-start --host=codex'}]}]}}
        (self.codex / "hooks.json").write_text(json.dumps(hooks), encoding="utf-8")

        ok, said = codexinstall.write_user_hooks(self.home, codexinstall._shipped())

        self.assertTrue(ok, said)
        written = json.loads((self.codex / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        commands = [handler.get("command", "") for groups in written.values() for group in groups
                    for handler in group["hooks"]]
        self.assertEqual([], [command for command in commands if str(OLD_DATA.as_posix()) in command.replace("\\", "/")])
        self.assertIn("echo the founders own", commands)
        self.assertTrue((self.codex / NEW_DATA / "codex-gate").is_file())
        starts = [command for command in commands if " session-start --host=codex" in command]
        self.assertEqual(1, len(starts), starts)
        self.assertIn(str(NEW_DATA.as_posix()), starts[0].replace("\\", "/"))


class TestARoleTheOldNameWroteIsOurs(CodexHome):
    def test_it_is_replaced_and_a_role_of_the_founders_is_kept(self):
        from vibecode_bestway import codexinstall

        agents = self.codex / "agents"
        agents.mkdir()
        (agents / "implementer.toml").write_text(
            "# managed by bestpractice 3.8.5; generated from plugin/agents/implementer.md\nname = \"old\"\n",
            encoding="utf-8")
        (agents / "mine.toml").write_text("# my own role\nname = \"mine\"\n", encoding="utf-8")

        codexinstall.copy_agents(self.home)

        shipped = (REPO_ROOT / "plugin" / "codex" / "agents" / "implementer.toml").read_text(encoding="utf-8")
        self.assertTrue(shipped.startswith(f"# managed by {NEW} "), shipped.splitlines()[0])
        self.assertEqual(shipped, (agents / "implementer.toml").read_text(encoding="utf-8"))
        self.assertEqual("# my own role\nname = \"mine\"\n", (agents / "mine.toml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
