---
title: A frozen test changed only in layout, comments or import order is frozen again after the code
paths: plugin/lib/claude_bestpractice/freeze.py,plugin/agents/planner.md
date: 2026-12-05
---

## Decision
Amends 0165. **`claude-bp freeze <card> <tests>` freezes a held test again, unrun**, where one
standing freeze of the card (any tree, `_standing`) holds every named file and each keeps what a
version a standing freeze holds asserts (`_asserts`): the same `ast` tree, with each run of
consecutive imports read as the set of (kind, module, name, alias, level) it imports, unless two
imports in the run bind one name to different things (`_binds_one_name_twice`, a star import
beside any other): then the last one decides what the test calls, and the run keeps its order. The record is
this tree's, carries the standing one's mode, baseline, verdict, ids and other files at their
blobs; only the named blobs change (`_frozen_again`). Any other change to a held test after the
code is refused, plain or `--refactor`, naming the file and the merge's `independent-reviewer`
(`_at_the_merge`), never `--refactor` or "Freeze before changing product code". Before the code
a change still runs and fails as before. Non-Python tests keep what they assert only unchanged.
No flag, no write refusal, no lint run; the merge's reading (`changed_tests`) is untouched and
reads the new blob as held. No repair: the record keeps its shape.

## Why
After the code a frozen test passes, so a plain freeze refused it and `--refactor` refused over
changed product code: a ruff I001 fix stayed off the freeze, and the merge asked a reviewer about
a change that asserts nothing new (#499).

## Rejected
- `+refreeze` or a founder's word: 0165 removed both; the syntax tree answers without a person.
- Running ruff at the freeze: a dependency, and the tests would still change after it.
- Any blob accepted after the code: a weakened assertion would pass the freeze unread.
