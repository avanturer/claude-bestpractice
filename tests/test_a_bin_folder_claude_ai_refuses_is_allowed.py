"""The manifests check lets through the one warning about bin/ that claude.ai has, and no other (card 0127).

Claude Code 2.1.336 added a `claude plugin validate` warning for every plugin with files in
`bin/`: claude.ai's catalog refuses such a plugin, though Claude Code loads it. `--strict` turns
it into a failure, so `make manifests`, check-fast, check and the pre-push failed on every branch.
This plugin is not published to claude.ai, and `bin/` is how Claude Code puts its commands on
PATH, so it stays (decision 0177). The warning carries `"code": null`, so it is matched whole,
path and message, as the CLI prints it: `bin: claude.ai refuses ... run them by path.`.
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

    def check(self, answer: str, code: int, lenient: int = 0,
              gone_after_strict: bool = False) -> subprocess.CompletedProcess:
        """The tool, against a `claude` that answers every validate with `answer`: exiting `code`
        under --strict, and `lenient` without it; or, `gone_after_strict`, not there any more
        once it has answered --strict."""
        stub = self.tmp / "bin" / "claude"
        vanish = 'rm -f -- "$0"; ' if gone_after_strict else ""
        stub.write_text(
            "#!/bin/sh\n"
            'if [ "$1" = --version ]; then echo "2.1.336 (Claude Code)"; exit 0; fi\n'
            f"cat <<'ANSWER'\n{answer}\nANSWER\n"
            f'case " $* " in *" --strict "*) {vanish}exit {code};; esac\n'
            f"exit {lenient}\n"
        )
        stub.chmod(0o755)
        path = os.pathsep.join((str(self.tmp / "bin"), "/usr/bin", "/bin"))
        return subprocess.run([sys.executable, str(TOOL)], capture_output=True, text=True,
                              timeout=120, env={**os.environ, "PATH": path})

    def beside_the_bin_warning(self, lenient: int, **extra: object) -> subprocess.CompletedProcess:
        """A report with the bin/ warning, and `extra` beside it; the CLI exits `lenient` without
        --strict."""
        answer = json.loads(report([BIN_WARNING]))
        for key, value in extra.items():
            answer[key] = value if key != "manifest" else {**answer["manifest"], **value}
        return self.check(json.dumps(answer), 1, lenient=lenient)

    def refused_beside_the_bin_warning(self, **extra: object) -> subprocess.CompletedProcess:
        """`extra` beside the bin/ warning, which the CLI also fails without --strict."""
        return self.beside_the_bin_warning(1, **extra)

    def warned_beside_the_bin_warning(self, **extra: object) -> subprocess.CompletedProcess:
        """`extra` beside the bin/ warning, a warning: the CLI accepts it without --strict."""
        return self.beside_the_bin_warning(0, **extra)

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


    def test_a_reworded_bin_warning_still_fails(self):
        """The day Claude Code stops loading bin/, the words change and the check says so."""
        reworded = {**BIN_WARNING, "message": BIN_MESSAGE.replace(
            "though Claude Code loads it.", "and Claude Code no longer loads it.")}
        proc = self.check(report([reworded]), 1)
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("no longer loads it", proc.stderr)

    def test_an_error_given_as_a_bare_string_beside_it_still_fails(self):
        proc = self.refused_beside_the_bin_warning(
            manifest={"errors": ['name "claude-x" is reserved']})
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("rejects", proc.stderr)

    def test_a_top_level_error_beside_it_still_fails(self):
        proc = self.refused_beside_the_bin_warning(error="plugin name is reserved")
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("rejects", proc.stderr)

    def test_a_warning_given_as_a_bare_string_beside_it_still_fails(self):
        """--strict fails on it alone, and without --strict the CLI accepts the target."""
        proc = self.warned_beside_the_bin_warning(
            manifest={"warnings": ["description: No description provided"]})
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("description: No description provided", proc.stderr)

    def test_a_top_level_warnings_list_beside_it_still_fails(self):
        proc = self.warned_beside_the_bin_warning(
            warnings=["description: No description provided"])
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("description: No description provided", proc.stderr)

    def test_a_bare_string_warning_in_the_same_part_still_fails(self):
        answer = report([BIN_WARNING, "bin/setup is not executable"])
        proc = self.check(answer, 1, lenient=0)
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("bin/setup is not executable", proc.stderr)

    def test_the_run_without_strict_that_cannot_run_fails(self):
        """The CLI answered --strict about the first target, the marketplace, with the bin/ warning
        alone, then was gone: nothing accepted that target, so it fails there, saying why. Every
        later target fails at its --strict run, so the line has to name the first one."""
        proc = self.check(report([BIN_WARNING]), 1, gone_after_strict=True)
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("manifests: .: `claude plugin validate` could not run", proc.stderr)

    def test_the_bin_warning_alone_fails_when_the_cli_fails_it_without_strict_too(self):
        """Whatever else made it fail, read or not: --strict only adds the warnings."""
        proc = self.check(report([BIN_WARNING]), 1, lenient=1)
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("rejects", proc.stderr)


if __name__ == "__main__":
    unittest.main()
