---
title: What a start keeps only for status is worked out when status reads it
paths: plugin/bin/session-start,plugin/bin/claude-bp,plugin/lib/claude_bestpractice/board.py,plugin/lib/claude_bestpractice/worktree.py,plugin/lib/claude_bestpractice/migrate.py
date: 2026-12-05
---

## Decision
**The trees nobody is in (`worktree.removable_line`) and a session's scratch TODO file
(`migrate.line`) are worked out by `board.live_housekeeping`, which `claude-bp status` calls when
it runs, and never at a session start.** The rest of the start's housekeeping is still kept by the
start (`board.keep_for_status`) and read back by `board.saved_housekeeping`; status prints the
saved notices and the lines worked out now each under its own `HOUSEKEEPING` heading (card 0161). Which
trees are named (0054) and which TODO files count as a session's (0143) do not change; only when
they are worked out. Revises 0054's "the check reads each candidate tree, once per start", made
while the line was still injected; follows 0160, which took both lines out of what a start says.

## Why
> проверь работающий чат юкассы в wsl и последний чат в fuddy папке в wsl на наличие багов плагина обновления плагина рабоыт главной сессии субагентов ошибок и вообще всего

fuddy, 05.12 (card 0158): SessionStart 18.5 s after an update, 7.7-8.4 s warm; 4-5 s in November.
`migrate.line` opened every transcript of the repository (607 files, 3.82 GB: 4.3 s warm, 20.4 s
from disk) at every start, because a hand-kept `TODO-*.md` is never adopted; `needs_a_decision`
ran about twelve git commands per linked tree, 640 a start over 50 trees, 75% of a profiled start.
Both paid for lines no session is shown.

## Rejected
- **A cache keyed on each tree's HEAD and the trunk, and on the TODO file's blob.** A tree's
  uncommitted work (`git status`) is part of the verdict and is no oid, so a start still reads
  every tree, and a cache is one more Tier B file to reset.
- **Dropping the two lines.** `claude-bp status` is where the founder finds the trees to remove and
  the adopt command; nothing else names them.

## Cost accepted
`claude-bp status` pays what the start paid, about twelve git commands a tree and a read of the
transcripts while such a TODO file stands, each time it runs. Status prints what the last start kept
and what it works out under headings of their own, and leaves out a copy of either line that a start
before this decision kept (card 0161); the next start rewrites the kept notices whole.
