"""A clone whose last repair ran before the oldest kept Tier B repair has its Tier B reset.

A repair lives 30 days from its release, and one that touches Tier B alone is then deleted
(decision 0168). A clone that skipped those releases never ran it, so its Tier B is emptied in
its place: what those repairs fixed goes, and the founder's words and the sessions' records stay.
"""

from __future__ import annotations

from helpers import RepoCase

from claude_bestpractice import migrate, sessions, store

DERIVED = ("defects.jsonl", "compaction-notes-demanded.json", "verifying.nonce",
           "green/main.json", "verifying/token")
# The founder's word on the push gate, an unspent `+merge`, a merge's accepted patch.
KEPT = ("pre-push-declined", "switch-requests.json", "pull-requests.jsonl", "open-items.jsonl", "inbox/peer.json", "verbatim/w.json", "numbers-decisions.json",
        "worktrees/tree.json", "freezes/0001.json", "reviews/r.json", "founder-words.jsonl",
        "released-claims.json", "leases.json", "released-claims.json.lock")


class TestAClonePastItsRepairsIsReset(RepoCase):
    def seed(self, last_ran: str) -> None:
        ctx = self.ctx()
        sessions.register(ctx, self.session_record("live"))
        for name in DERIVED + KEPT:
            store.write_json(store.tier_b(ctx, name), {"seeded": name})
        stranded = ctx.common_dir / f".{store.TIER_B_DIRNAME}.carry-x1" / "inbox" / "stranded.json"
        stranded.parent.mkdir(parents=True)
        stranded.write_text("{}", encoding="utf-8")
        if last_ran:
            store.write_json(store.tier_b(ctx, migrate.LEDGER),
                             {"0001-task-paths": {"at": last_ran, "revision": 1, "detail": ""}})

    def present(self, names) -> list[str]:
        return [name for name in names if store.tier_b(self.ctx(), name).exists()]

    def test_a_clone_last_repaired_before_the_line_loses_only_what_the_gone_repairs_fixed(self):
        self.seed("2026-10-01T00:00:00Z")
        said = migrate.repair(self.ctx())
        self.assertTrue(any(line.startswith("reset Tier B") for line in said), said)
        self.assertEqual([], self.present(DERIVED))
        self.assertEqual(list(KEPT), self.present(KEPT))
        self.assertTrue(store.tier_b(self.ctx(), "inbox", "stranded.json").exists(),
                        "what an interrupted reindex set aside is put back, not dropped")
        self.assertIsNotNone(sessions.get(self.ctx(), "live"), "a live session is not taken")
        self.assertIn("0001-task-paths", store.read_json(store.tier_b(self.ctx(), migrate.LEDGER)))

    def test_a_clone_repaired_since_the_line_is_left_as_it_is(self):
        self.seed(migrate.RESET_BEFORE + "T00:00:01Z")
        said = migrate.repair(self.ctx())
        self.assertFalse(any(line.startswith("reset Tier B") for line in said), said)
        self.assertEqual(list(DERIVED), self.present(DERIVED))

    def test_a_clone_with_no_repair_on_record_is_left_as_it_is(self):
        self.seed("")
        migrate.repair(self.ctx())
        self.assertEqual(list(DERIVED), self.present(DERIVED))

    def test_it_resets_once(self):
        self.seed("2026-10-01T00:00:00Z")
        migrate.repair(self.ctx())
        store.write_json(store.tier_b(self.ctx(), "defects.jsonl"), {"after": True})
        name = next(iter(migrate._REPAIRS))
        revision, step = migrate._REPAIRS[name]
        migrate._REPAIRS[name] = (revision + 1, step)
        try:
            said = migrate.repair(self.ctx())
        finally:
            migrate._REPAIRS[name] = (revision, step)
        self.assertFalse(any(line.startswith("reset Tier B") for line in said), said)
        self.assertEqual(["defects.jsonl"], self.present(["defects.jsonl"]))
