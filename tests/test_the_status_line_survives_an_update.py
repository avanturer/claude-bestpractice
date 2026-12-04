"""Card 0154, issue #492: the status line the plugin installs survives a plugin update.

`claude-bp statusline --install` wrote the path of the copy it ran from, and the CLI unpacks each
version into its own directory, `~/.claude/plugins/cache/<marketplace>/bestpractice/<version>/`.
Nothing rewrote the command when a newer version came, and once the CLI's cleanup deleted the old
directory the status line showed nothing, silently, and with it went the only route by which a
session learns what the account has left. So the command names the plugin's directory and runs
the newest live copy found there at each call; and a status line of ours an earlier version pinned
to its version directory is rewritten so at the next session start, even when that directory is
already gone.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import BIN, RepoCase

from claude_bestpractice import hostos, limits

PAYLOAD = json.dumps({"model": {"display_name": "Opus"}})


def clean_env(home: Path) -> dict:
    env = {key: value for key, value in os.environ.items()
           if key not in ("CLAUDE_BESTPRACTICE_LOADED_FROM", "CLAUDE_PLUGIN_ROOT")}
    return {**env, "HOME": str(home)}


def show(command: str, home: Path, cwd: Path) -> subprocess.CompletedProcess:
    """The status line as Claude Code runs it: through a shell, the payload on stdin."""
    return subprocess.run(["sh", "-c", command], input=PAYLOAD, capture_output=True, text=True,
                          cwd=cwd, env=clean_env(home), timeout=60)


def fake_copy(plugin_dir: Path, version: str, orphaned: bool = False) -> Path:
    """A version directory whose status line says which version it is."""
    script = plugin_dir / version / "bin" / "claude-bp-statusline"
    script.parent.mkdir(parents=True)
    script.write_text(f"#!/bin/sh\necho {version}\n", encoding="utf-8")
    script.chmod(0o755)
    if orphaned:
        (plugin_dir / version / ".orphaned_at").write_text("1", encoding="utf-8")
    return script


class TheInstalledCommandNamesNoVersion(unittest.TestCase):
    """What `--install` writes from a copy the CLI unpacked keeps working after an update."""

    def test_an_update_and_the_old_copys_cleanup_leave_it_showing(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "Jane Doe"
            plugin_dir = home / ".claude" / "plugins" / "cache" / "claude-bestpractice" / "bestpractice"
            old = plugin_dir / "2.29.9"
            shutil.copytree(BIN.parent, old, ignore=shutil.ignore_patterns("__pycache__"))
            installed = subprocess.run(
                [sys.executable, str(old / "bin" / "claude-bp"), "statusline", "--install"],
                capture_output=True, text=True, cwd=tmp, env=clean_env(home), timeout=120)
            self.assertEqual(0, installed.returncode, installed.stdout + installed.stderr)
            command = json.loads((home / ".claude" / "settings.json").read_text(
                encoding="utf-8"))["statusLine"]["command"]
            self.assertNotIn("2.29.9", command)

            shown = show(command, home, Path(tmp))
            self.assertEqual("Opus", shown.stdout.strip(), shown.stderr)

            # The update unpacks the next version beside it; the cleanup deletes this one.
            shutil.copytree(old, plugin_dir / "2.29.10")
            hostos.remove_tree(old, ignore_errors=False)
            shown = show(command, home, Path(tmp))
            self.assertEqual(0, shown.returncode, shown.stderr)
            self.assertEqual("Opus", shown.stdout.strip(), shown.stderr)

    def test_a_copy_the_cli_left_behind_is_not_the_one_run(self):
        """A downgrade marks the newer copy orphaned: running it would undo the founder's choice."""
        with tempfile.TemporaryDirectory() as tmp:
            plugin_dir = Path(tmp) / "bestpractice"
            current = fake_copy(plugin_dir, "2.29.8")
            fake_copy(plugin_dir, "2.29.9", orphaned=True)
            command = limits.command(current)
            self.assertNotIn("2.29.8", command)
            self.assertEqual("2.29.8", show(command, Path(tmp), Path(tmp)).stdout.strip())

    def test_a_checkout_is_named_as_it_is(self):
        """`install.sh` runs from a git checkout, which no update deletes; this one is cloned
        into a directory named as the plugin, so only its `plugin/` tells it from a version."""
        script = Path("/home/Jane Doe/src/bestpractice/plugin/bin/claude-bp-statusline")
        self.assertEqual(shlex.quote(str(script)), limits.command(script))


class AStatusLinePinnedToAVersionIsUnpinned(RepoCase):
    """The repair: ours, written by an earlier version as the path into its version directory."""

    def setUp(self) -> None:
        super().setUp()
        self.home = self.tmp / "Jane Doe"
        (self.home / ".claude").mkdir(parents=True)
        self.plugin_dir = (self.home / ".claude" / "plugins" / "cache" / "claude-bestpractice"
                           / "bestpractice")
        fake_copy(self.plugin_dir, "2.29.10")
        self.settings = self.home / ".claude" / "settings.json"

    def start_with(self, command: str) -> str:
        """A session start over a status line of `command`; what is configured after it."""
        self.settings.write_text(json.dumps({
            "statusLine": {"type": "command", "command": command},
            "autoMode": {"allow": ["a rule they wrote"]}}))
        proc = self.run_hook(
            "session-start",
            {"session_id": "s1", "hook_event_name": "SessionStart", "source": "startup"},
            env=clean_env(self.home),
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        settings = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(["a rule they wrote"], settings["autoMode"]["allow"])
        return settings["statusLine"]["command"]

    def gone(self) -> str:
        """The path 2.29.9 wrote, its directory already deleted by the CLI's cleanup."""
        return str(self.plugin_dir / "2.29.9" / "bin" / "claude-bp-statusline")

    def test_the_next_session_start_unpins_it_after_its_copy_is_gone(self):
        command = self.start_with(shlex.quote(self.gone()))
        self.assertNotIn("2.29.9", command)
        self.assertEqual("2.29.10", show(command, self.home, self.tmp).stdout.strip())
        self.assertEqual("", limits.unpin(self.home), "a second run has nothing left to fix")

    def test_one_written_before_paths_were_quoted_is_unpinned_too(self):
        command = self.start_with(self.gone())
        self.assertNotIn("2.29.9", command)
        self.assertEqual("2.29.10", show(command, self.home, self.tmp).stdout.strip())

    def test_their_own_status_line_is_left_alone(self):
        theirs = str(self.plugin_dir / "2.29.9" / "bin" / "my-bar.sh")
        self.assertEqual(theirs, self.start_with(theirs))

    def test_one_from_a_checkout_is_left_alone(self):
        checkout = shlex.quote(str(self.tmp / "src" / "plugin" / "bin" / "claude-bp-statusline"))
        self.assertEqual(checkout, self.start_with(checkout))


if __name__ == "__main__":
    unittest.main()
