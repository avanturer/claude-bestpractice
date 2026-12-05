"""check-fast runs the strict manifests check (card 0123).

PR #476 carried a TS2367 in plugin/hooks/bestpractice.ts after a review round, and the pre-push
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


if __name__ == "__main__":
    unittest.main()
