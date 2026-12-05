"""Two live copies: the status line the newer one draws is the one shown (card 0164, review of 0154).

`limits.command` runs the last copy its shell glob finds, and a glob sorts `2.29.10` before
`2.29.9`, so with both unpacked and neither left behind it runs 2.29.9's status line. That copy
hands over to the newest (`upgrade.handover`, decision 0102), so the line shown is 2.29.10's.
Nothing tested the handover on this path.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import BIN
from test_the_status_line_survives_an_update import PAYLOAD, clean_env

from claude_bestpractice import limits, upgrade

NEWER_SAYS = "drawn by 2.29.10"


class TwoLiveCopies(unittest.TestCase):
    def test_the_older_copy_the_glob_picks_hands_the_line_to_the_newer(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "Jane Doe"
            plugin_dir = home / ".claude" / "plugins" / "cache" / "claude-bestpractice" / "bestpractice"
            for version in ("2.29.9", "2.29.10"):
                shutil.copytree(BIN.parent, plugin_dir / version,
                                ignore=shutil.ignore_patterns("__pycache__"))
            # The newer copy's status line, run by the handover through the interpreter.
            (plugin_dir / "2.29.10" / "bin" / limits.SCRIPT).write_text(
                f"import sys\nsys.stdin.read()\nprint({NEWER_SAYS!r})\n", encoding="utf-8")
            command = limits.command(plugin_dir / "2.29.9" / "bin" / limits.SCRIPT)
            env = {key: value for key, value in clean_env(home).items()
                   if key != upgrade.NO_HANDOVER}

            picked = subprocess.run(["sh", "-c", command.replace('exec "$s"', 'echo "$s"')],
                                    capture_output=True, text=True, cwd=tmp, env=env, timeout=60)
            self.assertEqual(str(plugin_dir / "2.29.9" / "bin" / limits.SCRIPT),
                             picked.stdout.strip(), "the glob no longer picks the older copy")

            shown = subprocess.run(["sh", "-c", command], input=PAYLOAD, capture_output=True,
                                   text=True, cwd=tmp, env=env, timeout=60)
            self.assertEqual(0, shown.returncode, shown.stderr)
            self.assertEqual(NEWER_SAYS, shown.stdout.strip(), shown.stderr)


if __name__ == "__main__":
    unittest.main()
