---
title: A repair lives 30 days, and a clone past them has its Tier B reset
paths: plugin/lib/claude_bestpractice/migrate.py,.claude/rules/product.md,plugin/bin/setup
date: 2026-12-02
---

## Decision
**A repair lives 30 days from the release that shipped its current revision** (the first tag holding it). Then it
goes, with its tests, when either (a) it touches Tier B alone, or (b) setup reproduces it: a test builds the clone the
repair was written for, with a repair ledger like ecup's (three repairs, last on 2026-08-13), runs the `setup` hook
and nothing else, and finds the state the repair leaves. Any other stays.

(a) A clone whose last repair in `migrations.json` ran before `migrate.RESET_BEFORE` (the release of 0048, the oldest
Tier B repair kept) has its Tier B reset before its repairs run; a ledger with no run on record is a fresh clone, left
alone. `RESET_BEFORE` moves forward whenever such a repair goes. At v2.29.0 the cut took 0007, 0009, 0016, 0018,
0024, 0028, 0029, 0035, 0036, 0042 and 0043. 0037 (`founder.begin`) stayed: without it a `+merge` said before the
first gate read the log of the founder's words is lost; card 0247 moved it into `settle`. A reset takes only `migrate._FIXED_BY_GONE_REPAIRS`; what an
interrupted reindex set aside (0018) is put back by `store.restore_carried`. Everything else stays: the founder's words
(`pre-push-declined`, `switch-requests.json`), `pull-requests.jsonl`, sessions, leases, trees, freezes, reviews.

(b) Card 0243: `setup` runs `migrate.settle`, which reaches the end state of 0005, 0013, 0014, 0015, 0017, 0019,
0020, 0021, 0022 and 0023 (trees under `.claude/worktrees/`, the ledger out of git and its copies caught up, records
of trees removed by hand gone, a config set aside put back, the push gate only where git runs it and never chained to
itself, no empty quarantine block). Setup fires only on `--init`, so a session start runs `settle` once on a clone
whose ledger lacks `setup-settled`, full and lite, no ledger included. Card 0247 added 0037: `settle` begins the log
of the founder's words, so a fresh clone's first start still begins it before any gate reads it.

(c) Card 0247: a repair also goes once every clone on the founder's machine has it on record at its current revision,
or runs it and it finds nothing to do there. Then no clone is left in the state it was written for, and a clone made
later never reaches that state. A clone where a real run would be risky is measured on a byte-for-byte copy, with the
start's own `migrate.repair`. On 2026-12-12 the seven clones with a `migrations.json` (claude-bestpractice, fuddy,
father_buisness, Polyplastic_HR_AI, dovodchik, ecup_2026_track3_release, mtc_media_direct) all had 0001 to 0003; five
had 0011 to 0041 on record. ecup ran its twelve missing repairs for real, and each found nothing. mtc_media_direct ran
its eleven on a copy, and each found nothing there either. A real run there is the founder's to start: `settle`
(card 0243) stages the deletion of its 11 committed cards. So 0001, 0002, 0003, 0011, 0012, 0025, 0026, 0031, 0032,
0033, 0034, 0038, 0040 and 0041 went, with what only they called: `plan.name_the_pauser`, `plan.follow_across_trees`,
`witness.configured_apart` and `limits.requote`.

## Why
`migrate.py` grew without limit: 68 repairs, 3,190 lines, and tests to match; at v3.2.0 25 repairs were past 30 days
and kept for good. A reset, or setup, brings a clone that skipped a month to the shape the current code writes, which
is the job the deleted repairs did one defect at a time.

## Rejected
- **10 releases:** that is 3 to 5 days here.
- **Emptying Tier B but a kept list:** lost a declined push gate, an unspent `+merge`, a merge's accepted patch.
- **A missing ledger read as the oldest:** every new clone would reset what its first start wrote.

## Cost accepted
After a reset the clone's suites run again. A clone that ran repairs after the date on an older copy is not reset.
Under (c), a clone outside the founder's machine, or one restored from a backup older than its runs, gets none of
those repairs; the readers default what they fixed.
