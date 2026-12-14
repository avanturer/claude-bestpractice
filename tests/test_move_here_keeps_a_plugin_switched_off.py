"""`vbw move-here` keeps a plugin the founder switched off in a tree's project settings switched off.

`vbw move-install` installs at project scope through Claude Code, which writes the new id as `true` into
the tracked settings beside the founder's `false` under an old id. The plugin reads `false` under any
of its ids as off (`config.PLUGIN_KEYS`); the move keeps one id, so it must keep the `false`.
"""

from __future__ import annotations

import json
import subprocess
import sys

from helpers import BIN, RepoCase, git
from vibecode_bestway import config, formerly

OLD_KEY = f"{formerly.PLUGIN}@{formerly.MARKETPLACE}"


class TestAFalseUnderAnOldIdOutlivesTheMove(RepoCase):
    def moved(self, switches: dict) -> dict:
        self.write(".claude/settings.json", json.dumps({"enabledPlugins": switches}))
        self.commit("project settings with both ids")
        proc = subprocess.run([sys.executable, str(BIN / "vbw"), "move-here"], cwd=str(self.repo),
                              capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn(".claude/settings.json", git(["diff", "--cached", "--name-only"], self.repo))
        settings = json.loads((self.repo / ".claude" / "settings.json").read_text(encoding="utf-8"))
        return settings["enabledPlugins"]

    def test_the_founders_false_beats_the_true_an_install_wrote(self):
        switches = self.moved({OLD_KEY: False, config.PLUGIN_KEY: True, "other@elsewhere": True})
        self.assertEqual({config.PLUGIN_KEY: False, "other@elsewhere": True}, switches)

    def test_a_false_under_the_new_id_stays_false(self):
        switches = self.moved({OLD_KEY: True, config.PLUGIN_KEY: False})
        self.assertEqual({config.PLUGIN_KEY: False}, switches)
