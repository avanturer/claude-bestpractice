"""Decision 0203: the output digest is gone, and what it left goes with it.

No Bash result is rewritten (the hooks module's side is `plugin/tests/bestpractice.test.ts`). An
older hooks module that still asks `claude-bp-mod digest` gets `{}`, which leaves the call as it
was. A config.json that sets `compress_output` loads with no complaint. Repair
`0086-drop-the-kept-outputs` removes the whole outputs the digest kept under Tier A `out/` in
every tree of the clone, and nothing git tracks there.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase, git

from claude_bestpractice import config, migrate, store

REPAIR = "0086-drop-the-kept-outputs"
OUT = f"{store.TIER_A_DIRNAME}/out"


class TestTheKeptOutputsAreRemoved(RepoCase):
    def kept_output(self, tree) -> None:
        kept = tree / OUT / "20261210-101500-1a2b3c4d.log"
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text("4000 passed in 9.1s\n", encoding="utf-8")

    def repair(self) -> str:
        return migrate._REPAIRS[REPAIR][1](self.ctx())

    def test_every_tree_loses_its_kept_outputs_once(self):
        tree = self.add_worktree("feat-a")
        for root in (self.repo, tree):
            self.kept_output(root)

        said = self.repair()

        self.assertIn("2 tree(s)", said)
        for root in (self.repo, tree):
            with self.subTest(root=root.name):
                self.assertFalse((root / OUT).exists())
        self.assertEqual("", self.repair())

    def test_what_git_tracks_under_it_stays(self):
        tracked = self.write(f"{OUT}/README.md", "the founder's own\n")
        self.commit("a file of the founder's under out/")
        self.kept_output(self.repo)

        self.repair()

        self.assertTrue(tracked.is_file())
        self.assertEqual("", git(["status", "--porcelain"], self.repo).strip())


class TestTheSwitchIsRetired(RepoCase):
    def test_a_config_that_sets_it_loads_with_no_complaint(self):
        self.configure(compress_output=False, lint_on_edit=False)

        cfg, complaints = config.load_checked(self.ctx())

        self.assertEqual([], complaints)
        self.assertFalse(cfg.lint_on_edit)
        self.assertNotIn("compress_output", cfg.to_dict())

    def test_saying_it_switches_nothing(self):
        self.assertEqual({}, config.switches_in("compress_output off"))


class TestAnOlderModuleThatAsksForADigest(RepoCase):
    def test_it_is_answered_with_nothing_to_change(self):
        long_run = "tests/test_a.py::test_case PASSED\n" * 4000
        said = {}
        for asked, request in (("digest", {"command": "pytest -v", "stdout": long_run, "session": "s1"}),
                               ("settings", {})):
            ran = subprocess.run([sys.executable, str(BIN / "claude-bp-mod"), asked], cwd=str(self.repo),
                                 input=json.dumps({**request, "cwd": str(self.repo)}),
                                 capture_output=True, text=True, timeout=60, check=True)
            said[asked] = json.loads(ran.stdout or "{}")
        self.assertEqual({}, said["digest"])
        self.assertNotIn("compress_output", said["settings"])


if __name__ == "__main__":
    unittest.main()
