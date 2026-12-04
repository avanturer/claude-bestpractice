"""`make test` runs the suite through the sharded runner; the one-process run is `make test-serial`.

Card 0142: `make test` was `python -m unittest discover`, one process, about twenty minutes on
04.12 (and `make check`, which runs it, 19-22), while `tools/run_tests.py` ran the same classes
across 24 shards in 109 s inside check-fast. The one-process run stays, because it is the only
place state leaking between tests shows (decision 0157): the release's `serial` job runs it
beside the tag, by its own target, so it does not turn sharded with `make test`.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import unittest

from helpers import REPO_ROOT


def recipe(target: str) -> str:
    """What `make -n` says `target` would run, here."""
    return subprocess.run(["make", "-n", "-s", target], cwd=str(REPO_ROOT), capture_output=True,
                          text=True, timeout=60).stdout


@unittest.skipIf(shutil.which("make") is None, "no make here")
class TestMakeTestRunsInShards(unittest.TestCase):

    def test_make_test_runs_the_sharded_runner_on_py(self):
        said = recipe("test")
        self.assertRegex(said, r"python3 -X utf8 tools/run_tests\.py(\s|$)")
        self.assertNotIn("unittest discover", said)
        self.assertNotIn("--part", said)

    def test_make_test_still_records_a_pass_on_its_tree(self):
        self.assertIn("suite-passed", recipe("test"))

    def test_the_one_process_run_has_a_target_of_its_own(self):
        said = recipe("test-serial")
        self.assertIn("-m unittest discover -s tests -t tests", said)
        self.assertNotIn("tools/run_tests.py", said)

    def test_the_releases_serial_job_runs_the_one_process_target(self):
        workflow = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        runs = re.findall(r"^\s+run: (make test\S*)", workflow, re.M)
        self.assertIn("make test-serial", runs)


if __name__ == "__main__":
    unittest.main()
