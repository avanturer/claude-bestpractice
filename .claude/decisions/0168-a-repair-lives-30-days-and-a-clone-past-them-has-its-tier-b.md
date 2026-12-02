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
Tier B reset before its repairs run: what those repairs fixed goes, nothing else. A ledger with no run on record is a fresh clone, left alone.
`RESET_BEFORE` moves forward whenever such a repair goes. At v2.29.0 the cut took 0007, 0009, 0016,
0018, 0024, 0028, 0029, 0035, 0036, 0042 and 0043. 0037 (`founder.begin`) stays: it begins the log
of the founder's words at a clone's first start, and without it a `+merge` said before the first
gate read the log is lost.

## What a reset takes
Only `migrate._FIXED_BY_GONE_REPAIRS`: `defects.jsonl` (0009), `compaction-notes-demanded.json`
(0016), `verifying.nonce` and `verifying/` (0028, 0042), `green/` (0029, 0043). What an interrupted reindex
set aside (0018) is put back by `store.restore_carried`, since it can be the only copy. The rest stays: it holds the founder's words (`pre-push-declined`, `switch-requests.json`), a merge's
accepted patch and stack base (`pull-requests.jsonl`), sessions, leases, trees, freezes and
reviews. What 0007, 0024, 0035 and 0036 fixed inside kept files stays: a wrong number is learned
again and an item expires.

## Why
`migrate.py` grew without limit: 68 repairs, 3,190 lines, and tests to match. Tier B is ephemeral
by the glossary. A reset brings a clone that skipped a month to the shape the current code writes,
which is the job the deleted repairs did one defect at a time.

## Rejected
- **10 releases:** that is 3 to 5 days here.
- **Emptying Tier B but a kept list:** the first version did, and lost the founder's declined
  push gate, unspent `+merge` and a merge's accepted patch. A list of what goes cannot miss those.
- **A missing ledger read as the oldest:** every new clone would reset what its first start wrote.

## Cost accepted
After a reset the clone's suites run again. A clone that
ran repairs after the date on an older copy is not reset. Every repair it missed shipped by
2026-11-01.
