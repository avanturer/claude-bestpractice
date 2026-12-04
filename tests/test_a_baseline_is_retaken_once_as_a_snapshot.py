"""Card 0135: a record whose baseline is no snapshot of the tree is given one, once.

A version before 2.29.7 adopted a record with a bare commit for its baseline, and every file the
tree held then read as the session's work. `SessionRecord.snapshot` says a baseline is a
snapshot; `sessions.own_record` retakes one where it is missing, and never again after, and a
reaped record's snapshot is remembered with its baseline for the resume that recovers it.
"""

from __future__ import annotations

from helpers import RepoCase, session_record_for

from claude_bestpractice import sessions, store
from claude_bestpractice.gitctx import changed_files


class TestABaselineIsRetakenOnceAsASnapshot(RepoCase):
    def test_a_record_without_a_snapshot_is_given_one_and_keeps_it(self):
        ctx = self.ctx()
        self.write("scratch/left.py", "LEFT = 1\n")
        rec = session_record_for(ctx, "old")
        rec.baseline_commit = ctx.head
        sessions.register(ctx, rec)
        self.assertEqual(["scratch/left.py"], changed_files(ctx, rec.baseline_commit), "fixture")

        retaken = sessions.own_record(ctx, "old")

        self.assertTrue(retaken.snapshot)
        self.assertEqual([], changed_files(ctx, retaken.baseline_commit))
        self.write("scratch/mine.py", "MINE = 1\n")
        again = sessions.own_record(ctx, "old")
        self.assertEqual(retaken.baseline_commit, again.baseline_commit)
        self.assertEqual(["scratch/mine.py"], changed_files(ctx, again.baseline_commit))

    def test_a_reaped_records_snapshot_is_remembered_with_its_baseline(self):
        ctx = self.ctx()
        rec = session_record_for(ctx, "crashed", pid=999_999_999)
        rec.snapshot = True
        sessions.register(ctx, rec)
        sessions.reap(ctx)
        rows = store.read_jsonl(store.tier_b(ctx, sessions.REAPED_LOG))
        self.assertEqual([True], [row.get("snapshot") for row in rows
                                  if row.get("session_id") == "crashed"])
