---
title: A freeze holds its own card's tests, and they may be amended until the code begins
paths: plugin/lib/claude_bestpractice/freeze.py, plugin/bin/pre-tool, plugin/agents/planner.md
date: 2026-11-30
---

## Decision
**A freeze holds the tests its card's planner wrote**: the named tests, else the test files
changed since the baseline, and the helpers and fixtures in test directories changed since then;
every runner file and runner section as before. Not every file under the test directories.
**Until a product file changes after the freeze, committed or not, the card's frozen tests may be
amended and frozen again without `+refreeze`**, still only over tests that fail. Once one has,
only `+refreeze` changes them, as decision 0121 says. A freeze recorded before this keeps the word.
This revises 0121's scope and its "before that only `+refreeze`".

## Why
> так же почини все новые issue что ба такого и рядом не было больше проблем в любом проекте

The planner's freeze for one card held all 23 files under `tests/`, another open card's among
them, and when the reviewer sent its tests back before any code, the planner could not put the
amended ones in: the loop planner, reviewer, planner stopped on the founder at its first turn (#435).

## Rejected
- **The amend window for the planner alone.** No hook knows the writing agent's role for sure;
  the Stop gate's refusal over a moved freeze holds the rest once code exists.
- **Freezing only the named tests.** A planner that names none would freeze nothing.

## Cost accepted
Any role may amend the tests before the first product change. A product change reverted reopens
the window. A fixture from before the baseline that the tests read is no longer frozen.
