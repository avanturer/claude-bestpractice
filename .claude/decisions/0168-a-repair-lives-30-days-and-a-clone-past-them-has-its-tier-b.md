---
title: A repair lives 30 days, and a clone past them has its Tier B reset
paths: plugin/lib/claude_bestpractice/migrate.py,.claude/rules/product.md
date: 2026-12-02
---

## Decision
**A repair lives 30 days from the release that shipped its current revision** (the first tag
holding it). After that a repair that touches Tier B alone goes, with its tests. A repair of Tier A,
of the founder's files, of git or of trees stays. A clone whose last repair in `migrations.json`
ran before `migrate.RESET_BEFORE` (the release date of 0048, the oldest Tier B repair kept) has its
Tier B reset before its repairs run. A ledger with no run on record is a fresh clone, left alone.
`RESET_BEFORE` moves forward whenever such a repair goes. At v2.29.0 the cut took 0007, 0009, 0016,
0018, 0024, 0028, 0029, 0035, 0036, 0042 and 0043. 0037 (`founder.begin`) stays: it begins the log
of the founder's words at a clone's first start, and without it a `+merge` said before the first
gate read the log is lost.

## What a reset keeps
- Everything `store.purge_tier_b` keeps.
- `sessions/` and `leases.json`. A session registers only at its start (`sessions.touch` writes
  nothing without a record), and the reset runs during one session's start while its siblings are
  live. That session has already registered by then.
- `worktrees/`: the trees this plugin made, the only trees it removes.
- `freezes/`: the tests of cards in flight.
- `reviews/`: the verdicts a merge reads.
- `founder-words.jsonl`: the founder's words heard. `released-claims.json`: the cards a restarted
  session takes back.
- Every `*.lock`, including the lock this run holds.
- The card ledger is Tier A and is never in reach.

## Why
`migrate.py` grew without limit: 68 repairs, 3,190 lines, and tests to match. Tier B is ephemeral
by the glossary. A reset brings a clone that skipped a month to the shape the current code writes,
which is the job the deleted repairs did one defect at a time.

## Rejected
- **10 releases:** that is 3 to 5 days here.
- **`purge_tier_b` as the reset:** it drops live sessions and leases.
- **A missing ledger read as the oldest:** every new clone would reset what its first start wrote.

## Cost accepted
After a reset the clone's suites run again, and open pull requests are learned again. A clone that
ran repairs after the date on an older copy is not reset. Every repair it missed shipped by
2026-11-01.
