"""check-fast runs the strict manifests check (card 0123).

PR #476 carried a TS2367 in plugin/hooks/vibecode-bestway.ts after a review round, and the pre-push
`make check-fast` passed: the hooks module is typechecked only inside
`claude plugin validate --strict`, which `make manifests` runs and check-fast did not. CI has no
`claude`, so nothing before the merge asked. Where no `claude` is on PATH the target says
"not checked" and exits 0, so check-fast stays green on such a machine.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _prerequisites(target: str) -> list[str]:
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    return re.search(rf"^{re.escape(target)}:(.*)$", text, re.M).group(1).split()


class TestCheckFastRunsTheManifestsCheck(unittest.TestCase):

    def test_manifests_is_a_prerequisite_of_check_fast(self) -> None:
        # check-fast runs its steps under the lock of one heavy check a tree (card 0185).
        self.assertIn("manifests", _prerequisites("check-fast-steps"))

    @unittest.skipIf(shutil.which("make") is None, "no make here")
    def test_without_claude_on_path_it_says_not_checked_and_passes(self) -> None:
        path = os.pathsep.join(
            d for d in os.environ.get("PATH", "").split(os.pathsep)
            if d and not (Path(d) / "claude").exists())
        out = subprocess.run(
            [shutil.which("make"), "-s", "manifests", f"PY={sys.executable}"], cwd=str(ROOT),
            env={**os.environ, "PATH": path}, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn("not checked", out.stdout)

    def test_a_codex_manifest_left_at_the_old_version_is_refused_with_no_claude_asked(self) -> None:
        """Codex caches an install by its manifest's version (card 0273): a release that bumps
        Claude Code's manifest alone never reaches Codex, and CI has no `claude` to ask."""
        path = os.pathsep.join(
            d for d in os.environ.get("PATH", "").split(os.pathsep)
            if d and not (Path(d) / "claude").exists())
        for codex_version, refused in (("1.0.0", True), ("1.1.0", False)):
            with self.subTest(codex=codex_version), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "tools").mkdir()
                shutil.copy(ROOT / "tools" / "check_manifests.py", root / "tools")
                for host, version in ((".claude-plugin", "1.1.0"), (".codex-plugin", codex_version)):
                    (root / "plugin" / host).mkdir(parents=True)
                    (root / "plugin" / host / "plugin.json").write_text(
                        f'{{"name": "vibecode-bestway", "version": "{version}"}}', encoding="utf-8")
                out = subprocess.run(
                    [sys.executable, str(root / "tools" / "check_manifests.py")], cwd=tmp,
                    env={**os.environ, "PATH": path}, capture_output=True, text=True, timeout=60)
                self.assertEqual(int(refused), out.returncode, out.stdout + out.stderr)
                if refused:
                    self.assertIn(".codex-plugin/plugin.json", out.stderr)


if __name__ == "__main__":
    unittest.main()
