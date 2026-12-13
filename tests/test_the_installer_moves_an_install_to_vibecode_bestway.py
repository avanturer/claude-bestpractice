"""Card 0319: a machine that installed with install.sh under the old name re-runs it and is moved.

3.8.5's installer cloned into `~/.claude-bestpractice` and linked `claude-bp*` into `~/.local/bin`. The new
one keeps that clone (its local commits included) as `~/.vibecode-bestway`, links the `vbw*` commands, and
installs `vibecode-bestway@vibecode-bestway`; no link is left pointing into a folder that is gone.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import REPO_ROOT, git

from vibecode_bestway.hostos import remove_tree

INSTALLER = REPO_ROOT / "install.sh"
DOCTOR = "#!/usr/bin/env python3\nprint('All 1 checks passed.')\n"


@unittest.skipIf(os.name == "nt", "install.sh is the POSIX installer")
class TestAnInstallUnderTheOldNameIsMoved(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vibecode-bestway-test-"))
        self.addCleanup(remove_tree, self.tmp)
        self.home = self.tmp / "home"
        self.stubs = self.tmp / "stubs"
        self.stubs.mkdir(parents=True)
        self.log = self.tmp / "claude-calls.txt"
        stub = self.stubs / "claude"
        stub.write_text(f'#!/bin/sh\necho "$*" >> "{self.log}"\n'
                        '[ "$1" = --version ] && echo "2.1.400 (Claude Code)"\nexit 0\n')
        stub.chmod(0o755)
        work = self.tmp / "upstream-work"
        for name in ("vbw-doctor", "claude-bp-doctor"):
            path = work / "plugin" / "bin" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(DOCTOR)
            path.chmod(0o755)
        git(["init", "-q", "-b", "main"], work)
        self.identify(work)
        git(["add", "-A"], work)
        git(["commit", "-qm", "the plugin"], work)
        upstream = self.tmp / "upstream.git"
        git(["clone", "-q", "--bare", str(work), str(upstream)], self.tmp)
        self.old = self.home / ".claude-bestpractice"
        git(["clone", "-q", str(upstream), str(self.old)], self.tmp)
        self.identify(self.old)
        (self.old / "MINE").write_text("a change of the founder's own\n")
        git(["add", "MINE"], self.old)
        git(["commit", "-qm", "mine"], self.old)
        self.mine = git(["rev-parse", "HEAD"], self.old).strip()
        links = self.home / ".local" / "bin"
        links.mkdir(parents=True)
        (links / "claude-bp-doctor").symlink_to(self.old / "plugin" / "bin" / "claude-bp-doctor")

    @staticmethod
    def identify(repo: Path) -> None:
        for key, value in (("user.email", "t@example.com"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git(["config", key, value], repo)

    def test_the_clone_moves_with_its_commits_and_every_link_resolves(self):
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(("VIBECODE_BESTWAY_", "CLAUDE_BESTPRACTICE_"))}
        env.update(HOME=str(self.home), PATH=f"{self.stubs}{os.pathsep}{os.environ.get('PATH', '')}")
        ran = subprocess.run(["bash", str(INSTALLER)], capture_output=True, text=True, timeout=300, env=env,
                             stdin=subprocess.DEVNULL)

        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        new = self.home / ".vibecode-bestway"
        self.assertFalse(self.old.exists(), "the old install folder is still there")
        self.assertEqual("", git(["merge-base", "--is-ancestor", self.mine, "HEAD"], new).strip())
        self.assertTrue((new / "MINE").is_file())
        links = self.home / ".local" / "bin"
        self.assertTrue((links / "vbw-doctor").resolve().is_file())
        self.assertEqual([], [link.name for link in links.iterdir() if link.is_symlink() and not link.exists()])
        self.assertIn("plugin install vibecode-bestway@vibecode-bestway", self.log.read_text())


if __name__ == "__main__":
    unittest.main()
