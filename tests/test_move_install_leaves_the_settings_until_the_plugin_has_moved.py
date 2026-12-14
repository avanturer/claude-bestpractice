"""`vbw move-install` leaves every settings file and the held record as they are when Claude Code
did not get the plugin under the new name.

Re-keyed before the new install is there, the switches would name a plugin that is not installed and
drop the ones the running 3.x copy reads, so it would be switched off; the status line would point
into a cache that is not there; and a run again would find nothing left to carry, so a `false` the
founder set would be lost under the `true` an install writes. So a run that stops early (no
`claude`, a marketplace that cannot be added) writes none of them and exits 1, saying what to do.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import BIN
from test_this_machine_moves_to_the_vibecode_bestway_marketplace import AMachine3x, write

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


if __name__ == "__main__":
    unittest.main()
