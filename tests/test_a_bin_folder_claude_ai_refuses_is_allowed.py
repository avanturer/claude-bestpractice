"""The manifests check lets through the one warning about bin/ that claude.ai has, and no other (card 0127).

Claude Code 2.1.336 added a `claude plugin validate` warning for every plugin with files in
`bin/`: claude.ai's catalog refuses such a plugin, though Claude Code loads it. `--strict` turns
it into a failure, so `make manifests`, check-fast, check and the pre-push failed on every branch.
This plugin is not published to claude.ai, and `bin/` is how Claude Code puts its commands on
PATH, so it stays (decision 0177). The warning carries `"code": null`, so it is matched by its
path and the opening of its message, as the CLI prints it: `bin: claude.ai refuses ...`.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import REPO_ROOT

TOOL = REPO_ROOT / "tools" / "check_manifests.py"

# Captured from `claude plugin validate --strict --json plugin` on Claude Code 2.1.336, 04.12.2026,
# exit 1: the entry for plugin/bin in `contents`, trimmed of the empty lists around it.
BIN_MESSAGE = ("claude.ai refuses a plugin with files in its bin/ folder, though Claude Code loads "
               "it. To publish there, move the files to another folder and run them by path.")
BIN_WARNING = {"path": "bin", "message": BIN_MESSAGE, "code": None}

# Another warning the same CLI words, which --strict must still refuse.
OTHER_WARNING = {"path": "description", "message": "No description provided", "code": None}


def report(warnings: list[dict], errors: list[dict] | None = None) -> str:
    """The shape 2.1.336 prints: the manifest, then each part of the plugin it read."""
    return json.dumps({
        "success": False, "strict": True,
        "manifest": {"file": "plugin/.claude-plugin/plugin.json", "type": "plugin",
                     "errors": [], "warnings": [], "notes": []},
        "contents": [
            {"file": "plugin/hooks/hooks.json", "type": "hooks", "errors": [], "warnings": []},
            {"file": "plugin/bin", "type": "plugin", "errors": errors or [], "warnings": warnings},
        ],
    })


class TestABinFolderClaudeAiRefusesIsAllowed(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="claude-bestpractice-bin-warning-"))
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.tmp)], check=False))
        (self.tmp / "bin").mkdir()

    def check(self, answer: str, code: int) -> subprocess.CompletedProcess:
        """The tool, against a `claude` that answers every validate with `answer`."""
        stub = self.tmp / "bin" / "claude"
        stub.write_text(
            "#!/bin/sh\n"
            'if [ "$1" = --version ]; then echo "2.1.336 (Claude Code)"; exit 0; fi\n'
            f"cat <<'ANSWER'\n{answer}\nANSWER\n"
            f"exit {code}\n"
        )
        stub.chmod(0o755)
        path = os.pathsep.join((str(self.tmp / "bin"), "/usr/bin", "/bin"))
        return subprocess.run([sys.executable, str(TOOL)], capture_output=True, text=True,
                              timeout=120, env={**os.environ, "PATH": path})

    def test_the_bin_warning_alone_passes_and_the_pass_line_says_why(self):
        proc = self.check(report([BIN_WARNING]), 1)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        lines = proc.stdout.strip().splitlines()
        self.assertEqual(1, len(lines), proc.stdout)
        self.assertIn("accepts all", lines[0])
        self.assertIn("claude.ai refuses a plugin with files in its bin/ folder", lines[0])
        self.assertIn("allowed", lines[0])
        self.assertIn("0177", lines[0])

    def test_another_warning_beside_it_still_fails(self):
        proc = self.check(report([BIN_WARNING, OTHER_WARNING]), 1)
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("description: No description provided", proc.stderr)
        self.assertIn("rejects", proc.stderr)

    def test_the_same_words_as_an_error_still_fail(self):
        """Claude Code loads the plugin today; the day it refuses bin/, the check says so."""
        proc = self.check(report([], errors=[BIN_WARNING]), 1)
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn(f"bin: {BIN_MESSAGE}", proc.stderr)

    def test_another_warning_about_bin_still_fails(self):
        other = {"path": "bin", "message": "bin/setup is not executable", "code": None}
        proc = self.check(report([other]), 1)
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("bin: bin/setup is not executable", proc.stderr)

    def test_the_bin_words_under_another_path_still_fail(self):
        moved = {**BIN_WARNING, "path": "scripts"}
        proc = self.check(report([moved]), 1)
        self.assertEqual(1, proc.returncode, proc.stdout)


if __name__ == "__main__":
    unittest.main()
