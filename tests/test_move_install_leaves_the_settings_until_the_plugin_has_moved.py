"""`vbw move-install` leaves every settings file and the held record as they are when Claude Code
did not get the plugin under the new name.

Re-keyed before the new install is there, the switches would name a plugin that is not installed and
drop the ones the running 3.x copy reads, so it would be switched off; the status line would point
into a cache that is not there; and a run again would find nothing left to carry, so a `false` the
founder set would be lost under the `true` an install writes. So a run that stops early (no
`claude`, a marketplace that cannot be added, a scope that fails to install) writes none of them and
exits 1, saying what to do; and on the run after it, a `false` under an old id still beats the `true`
the installs that did go through wrote under the new one.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import BIN
from test_this_machine_moves_to_the_vibecode_bestway_marketplace import NEW_ID, NEW_LANDING, AMachine3x, read, write

from vibecode_bestway import formerly

PREFIXES = ("VIBECODE_BESTWAY_", formerly.environment_name("VIBECODE_BESTWAY_"))

REFUSING_CLAUDE = """#!{python}
import json, sys
with open({log!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps({{"tool": "claude", "argv": sys.argv[1:], "cwd": "."}}) + "\\n")
sys.exit(0 if sys.argv[1:2] == ["--version"] else 1)
"""


@unittest.skipIf(os.name == "nt", "the stand-ins are POSIX scripts")
class TestAMoveThatStopsEarlyWritesNoSettings(AMachine3x):
    def kept(self) -> dict[Path, bytes]:
        return {path: path.read_bytes() for path in (self.settings, self.local, self.held)}

    def assert_left_as_they_were(self, before: dict[Path, bytes], ran: subprocess.CompletedProcess) -> None:
        self.assertEqual(1, ran.returncode, ran.stdout + ran.stderr)
        self.assertEqual(before, {path: path.read_bytes() for path in before if path.is_file()})
        self.assertIn("run this again", ran.stdout)

    def test_a_marketplace_that_cannot_be_added_leaves_them(self):
        write(self.stubs / "claude", REFUSING_CLAUDE.format(python=sys.executable, log=str(self.log))).chmod(0o755)
        before = self.kept()

        ran = self.move()

        self.assert_left_as_they_were(before, ran)
        self.assertEqual([], [call for call in self.calls("claude") if call["argv"][:3] == ["plugin", "marketplace",
                                                                                              "remove"]])

    def test_no_claude_on_the_path_leaves_them(self):
        (self.stubs / "claude").unlink()
        tools = self.tmp / "tools"
        tools.mkdir()
        (tools / "git").symlink_to(shutil.which("git"))
        before = self.kept()

        env = {key: value for key, value in os.environ.items()
               if key not in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "CLAUDE_PLUGIN_ROOT", "CLAUDE_PLUGIN_DATA")
               and not key.startswith(PREFIXES)}
        env.update(HOME=str(self.home), PATH=f"{self.stubs}{os.pathsep}{tools}")
        ran = subprocess.run([sys.executable, str(BIN / "vbw"), "move-install"], cwd=str(self.tmp), env=env,
                             capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)

        self.assert_left_as_they_were(before, ran)


# Claude Code as it installs: `plugin install --scope project` refused while `fail-project` is in its
# folder; with `write-settings` there, each install it makes switches the plugin on in that scope's
# settings file, as the real one does; everything else as the stand-in the machine was given.
INSTALLING_CLAUDE = """#!{python}
import json, os, sys
from pathlib import Path
here = Path(__file__).resolve().parent
argv = sys.argv[1:]
if argv[:2] == ["plugin", "install"]:
    scope = argv[argv.index("--scope") + 1] if "--scope" in argv else "user"
    if scope == "project" and (here / "fail-project").exists():
        with open(here / "calls.jsonl", "a", encoding="utf-8") as log:
            log.write(json.dumps({{"tool": "claude", "argv": argv, "cwd": os.getcwd()}}) + "\\n")
        sys.exit(1)
    if (here / "write-settings").exists():
        home = Path(os.environ["HOME"])
        path = home / ".claude" / "settings.json" if scope == "user" else \\
            Path(os.getcwd()) / ".claude" / ("settings.local.json" if scope == "local" else "settings.json")
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {{}}
        data.setdefault("enabledPlugins", {{}})[argv[2]] = True
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
os.execv(sys.executable, [sys.executable, str(here / "claude-as-given"), *argv])
"""


@unittest.skipIf(os.name == "nt", "the stand-ins are POSIX scripts")
class TestAnInstallThatFails(AMachine3x):
    def setUp(self) -> None:
        super().setUp()
        (self.stubs / "claude").rename(self.stubs / "claude-as-given")
        write(self.stubs / "claude", INSTALLING_CLAUDE.format(python=sys.executable)).chmod(0o755)
        write(self.stubs / "fail-project", "")

    def test_a_scope_that_fails_to_install_leaves_the_settings_and_the_old_marketplace(self):
        before = {path: path.read_bytes() for path in (self.settings, self.local, self.held)}

        ran = self.move()

        self.assertEqual(1, ran.returncode, ran.stdout + ran.stderr)
        self.assertEqual(before, {path: path.read_bytes() for path in before if path.is_file()})
        self.assertEqual([], [call for call in self.calls("claude") if call["argv"][:3] == ["plugin", "marketplace",
                                                                                              "remove"]])

    def test_a_switch_off_survives_the_true_a_partial_install_wrote(self):
        write(self.stubs / "write-settings", "")
        self.assertEqual(1, self.move().returncode)
        (self.stubs / "fail-project").unlink()

        ran = self.move()

        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        self.assertEqual({"enabledPlugins": {NEW_ID: False}}, read(self.local))
        self.assertEqual({NEW_ID: True, NEW_LANDING: False, "other@elsewhere": True},
                         read(self.settings)["enabledPlugins"])


if __name__ == "__main__":
    unittest.main()
