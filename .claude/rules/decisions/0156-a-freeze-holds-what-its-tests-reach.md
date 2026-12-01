---
title: A freeze holds what its tests reach
paths: plugin/lib/claude_bestpractice/freeze.py,plugin/lib/claude_bestpractice/migrate.py
date: 2026-12-01
---

## Decision
**A freeze holds its acceptance tests, every helper or fixture they import or name** (followed
through other helpers), **the conftests pytest loads for them, and the runner files and sections**
(`freeze.reached`, `freeze._frozen_set`). Read statically: Python by `ast`, resolved as Python would
find the module, plus strings naming a file; other languages by quoted paths. A reached file is held
whether or not it changed since the baseline; a file nothing reaches is never held, wherever it is
and whoever writes it. The command lists every held file, helpers apart. Revises 0126 and 0148,
which held every helper in a test directory changed since the baseline. Repair 0069 lets standing
freezes go of helpers their tests do not reach, never adds a file, and leaves a freeze whose held
files moved as it is.

## Why
#455: card A's explicit freeze held card B's untracked helper, which another planner was writing,
and a closed card's helper; writes to both were refused as frozen for A.

## Rejected
- **Holding only the named files.** A helper the tests import can bend them just the same.
- **Dropping a helper another card's freeze also holds.** Each card's tests would be open to it.

## Cost accepted
A file reached only through a path built at run time is held only if named.
