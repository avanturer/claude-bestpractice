---
title: A repair lives 30 days, and a clone past them has its Tier B reset
paths: plugin/lib/claude_bestpractice/migrate.py,.claude/rules/product.md,plugin/bin/setup
date: 2026-12-02
---

## Decision
**A repair lives 30 days from the release that shipped its current revision**, its first tag. Then it goes, with its
tests, when (a) it touches Tier B alone, (b) setup reproduces it: a test builds the clone the repair was written for,
with a repair ledger like ecup's (three repairs, last on 2026-08-13), runs the `setup` hook and nothing else, and finds
the state the repair leaves, or (c) every clone on the machine has run it. Any other stays.

(a) A clone whose last repair in `migrations.json` ran before `migrate.RESET_BEFORE` (the release of 0048, the oldest
Tier B repair kept) has its Tier B reset before its repairs run; a ledger with no run on record is a fresh clone, left
alone. `RESET_BEFORE` moves forward whenever such a repair goes. At v2.29.0 it took 0007 0009 0016 0018 0024 0028 0029
0035 0036 0042 0043. A reset takes only `migrate._FIXED_BY_GONE_REPAIRS`; what an interrupted reindex set aside (0018)
is put back by `store.restore_carried`. Everything else stays: the founder's words (`pre-push-declined`,
`switch-requests.json`), `pull-requests.jsonl`, sessions, leases, trees, freezes, reviews.

(b) Card 0243: `setup` runs `migrate.settle`, which reaches the end state of 0005, 0013, 0014, 0015, 0017, 0019, 0020,
0021, 0022 and 0023 (trees under `.claude/worktrees/`, the ledger out of git and its copies caught up, records of trees
removed by hand gone, a config set aside put back, the push gate only where git runs it and never chained to itself, no
empty quarantine block), and since card 0247 0037 (`founder.begin`, which keeps a `+merge` said before a gate read the
log). Setup fires only on `--init`, so a start runs `settle` once on a clone without `setup-settled`, full and lite.

(c) Card 0247: on record in every clone, or idle there under `migrate.repair` (on a copy where a real run is risky):
ecup ran its 12 for real; mtc_media_direct was checked only on a byte-for-byte copy, where its 11 ran (its real start
stages deleting its committed cards). Gone: 0001 0002 0003 0011 0012 0025 0026 0031 0032 0033 0034 0038 0040 0041.

## Why
`migrate.py` grew without limit: 68 repairs, 3,190 lines and tests to match, 25 kept past 30 days at v3.2.0.

## Rejected
- **10 releases:** that is 3 to 5 days here.
- **Emptying Tier B but a kept list:** lost a declined push gate, an unspent `+merge`, a merge's accepted patch.
- **A missing ledger read as the oldest:** every new clone would reset what its first start wrote.

## Cost accepted
After a reset the clone's suites run again. A clone that ran repairs after the date on an older copy is not reset.
Under (c) a clone that never ran the retired steps (a backup, another machine, one not opened since) keeps what they
fixed, and nothing in the plugin repairs it: after 0032 a pull that untracks cards deletes them from disk; 0038's
staged card deletions go into the next commit; 0026, 0041 and 0033 leave a red `failing-suite.json` (Tier A) no run
clears; 0025's checkpoints make `git worktree remove` refuse a tree; 0011's `doing` cards over shipped work stay open.
`RESET_BEFORE` does not reach these. The cure is by hand: `git checkout` the cards from the commit before, `git reset`
the deletions, delete the red record, move the checkpoint out, `claude-bp-plan done`. Accepted: one founder, and every
live clone was upgraded and checked, so such a clone is rare.
