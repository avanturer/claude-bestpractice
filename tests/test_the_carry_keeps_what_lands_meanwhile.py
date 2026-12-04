"""What lands in the main checkout while `claude-bp carry` works is kept (card 0155).

The leave-alone decisions are renamed aside before they are read, so a `--ignore` landing
meanwhile writes a fresh file; an aside a broken run left is taken by the next carry. The config is
read again right before it is put back, so a `claude-bp set` landing meanwhile stays.
"""

from __future__ import annotations

import json
from unittest import mock

from helpers import RepoCase, git

from claude_bestpractice import migrate
from claude_bestpractice.gitctx import resolve

TIER_A = ".claude/claude-bestpractice"
IGNORED = f"{TIER_A}/{migrate.IGNORED}"
CONFIG = f"{TIER_A}/config.json"


class MainAndTree(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.write(CONFIG, json.dumps({"protect_trunk": False, "loop_detect": True}) + "\n")
        self.commit("config")
        self.tree = self.add_worktree("topic")


class TestAnAsideABrokenRunLeft(MainAndTree):
    def test_the_next_carry_joins_it_and_removes_it(self):
        aside = self.write(f"{IGNORED}.carry-99999",
                           json.dumps({"docs/a.md": {"at": "x", "why": "kept"}}) + "\n")
        done = migrate.carry(resolve(self.tree))
        self.assertFalse(aside.exists())
        merged = json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))
        self.assertEqual(["docs/a.md"], sorted(merged))
        self.assertIn(IGNORED, git(["diff", "--cached", "--name-only"], self.tree).splitlines())
        self.assertIn("commit them in your next pull request", "\n".join(migrate.carry_report(done)))


class TestASetLandingMeanwhile(MainAndTree):
    def test_the_config_is_not_put_back_over_bytes_changed_since_judged(self):
        judged = json.dumps({"protect_trunk": False}).encode()
        committed = (self.repo / CONFIG).read_bytes()
        newer = json.dumps({"protect_trunk": False, "leases_enabled": False}) + "\n"
        self.write(CONFIG, newer)
        with mock.patch.object(migrate, "_config_put_back", return_value=(judged, committed)):
            said = migrate._put_back_config(self.repo)
        self.assertEqual(newer, (self.repo / CONFIG).read_text(encoding="utf-8"))
        self.assertEqual("founder's", said)
