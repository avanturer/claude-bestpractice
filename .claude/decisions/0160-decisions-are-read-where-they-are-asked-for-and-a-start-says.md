---
title: Decisions are read where they are asked for, and a start says only what changes the work
paths: plugin/lib/claude_bestpractice/knowledge.py,plugin/bin/session-start,plugin/lib/claude_bestpractice/board.py,plugin/lib/claude_bestpractice/verbatim.py,plugin/lib/claude_bestpractice/mergecheck.py,plugin/bin/checkpoint
date: 2026-12-01
---

## Decision
**Records live in `.claude/decisions/`** (`knowledge.DECISIONS_DIR`), outside the rules Claude Code
loads beside the files a `paths:` names. Every reader reads `.claude/rules/decisions/` too while
branches still add there, a transition: that reading goes in the first release 30 days after v2.29.0. **Nothing moves them for the founder**: while a tree holds one there, its
session start names the exact move (`knowledge.MOVE_RECORDS`: `git mv` and `claude-bp-knowledge
index`), for the session to run in its own tree and commit in its next pull request. A repair that
did it needed guards for the main checkout, other sessions, a rebase under way and the trunk.
`claude-bp-knowledge validate` refuses a record under `.claude/rules/decisions/`; the budget leaves
path-scoped rules out as before (#375). The index stays in the rules. `paths:` stays: **the
independent reviewer's brief names each record covering a changed file** (`mergecheck._decisions_on`).
**A session start says only the board, its mode, a config or settings file that does not parse, its
own card back, what only the founder can settle (once per clone: a record git cannot see is lost
work), the tree it must work in, the reload advice and RESTORED** (paths only, 15 at most). Everything else is kept for `claude-bp
status` (`board.keep_for_status`), never injected; no rotation, no "N left off". **An agent's brief
leaves out the founder's messages of two words or fewer.** Revises 0115 (the notices no longer take
turns in the start's budget), 0114 and 0007 where they name the decisions directory.

## Why
> чтобы плагин больше не засорялся мусором и перегрузами без явной необходимости

One read of `plugin/bin/pre-tool` loaded 55 records, ~33k tokens; an agent carried 20-58k. The
start added 2-2.5k tokens of housekeeping at every start and compaction; briefs quoted «статус»
ten times and «+merge» six of 36.

## Rejected
- **Records left under the rules with narrower `paths:`.** Still loaded into whoever reads the file.
- **Notices in turns at the start (0115).** Still pulled the model toward tidying.
- **A list of no-task words.** A count of words needs no list to keep.

## Cost accepted
A session does not see why a decision was made unless it reads the record; the reviewer and the
index do. Housekeeping is seen only in `claude-bp status`. A two-word message that was a task
(«fix login») is not quoted to agents.
