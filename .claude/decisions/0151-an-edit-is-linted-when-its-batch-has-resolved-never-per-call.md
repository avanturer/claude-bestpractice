---
title: An edit is linted when its batch has resolved, never per call
paths: plugin/lib/claude_bestpractice/editcheck.py,plugin/bin/pr-opened,plugin/hooks/hooks.json
date: 2026-11-30
---

## Decision
**PostToolUse only records the lines each Edit, Write or MultiEdit wrote**, moved through later
edits of the same file (since decision 0164 read from the batch's diff, `editcheck.lines_written`). **PostToolBatch runs the project's linter once per
edited file, on the file as the batch left it**, and reports the findings on those lines once.
Only that handler may run a linter (an ast sweep in `tests/test_an_edit_is_linted.py`). Revises
decision 0112's moment, not its reader or its lines.

## Why
#448: a script's `edit(path, [[old, new], …])` is one Edit per pair, each written and hooked
before the next. Linted at PostToolUse it reported F401, F821 and E501 the finished file did not
have, once per pair; nothing in that payload says more pairs are coming. Claude Code 2.1.332 fires
PostToolBatch once every call of a batch has resolved, a script's calls included (captured).

## Rejected
- **Rebuilding the file from old and new strings.** Anchors are ambiguous.
- **Grouping reports by an id, or branching on `repl_` ids.** None exists; decision 0116.

## Cost accepted
The twelfth of twelve hook entries, and one process per batch. A Claude Code without
PostToolBatch gets no edit lint.
