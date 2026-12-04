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


class TestLeaveAloneDecisionsThatDoNotRead(MainAndTree):
    """Review of card 0155: `read_json`'s default read a trailing comma as no decisions, and the
    founder's untracked file was deleted with nothing joined."""

    def test_an_unreadable_file_stays_in_the_main_checkout_and_is_named(self):
        bad = '{"docs/a.md": {"why": "curated by hand"},}\n'
        self.write(IGNORED, bad)
        done = migrate.carry(resolve(self.tree))
        self.assertEqual(bad, (self.repo / IGNORED).read_text(encoding="utf-8"))
        self.assertFalse((self.tree / IGNORED).exists())
        self.assertIn(migrate.IGNORED, "\n".join(migrate.carry_report(done)))
        self.assertEqual("", migrate.carry_line(resolve(self.tree)))

    def test_the_copy_the_quarantine_set_aside_is_no_record_to_carry(self):
        """Matched by `adoption-ignored.json*`, it named the command at every start for good."""
        self.write(f"{IGNORED}.broken", "{oops\n")
        self.assertEqual("", migrate.carry_line(resolve(self.tree)))
        migrate.carry(resolve(self.tree))
        self.assertTrue((self.repo / f"{IGNORED}.broken").exists())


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
