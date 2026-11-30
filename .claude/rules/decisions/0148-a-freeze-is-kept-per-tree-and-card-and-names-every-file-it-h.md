---
title: A freeze is kept per tree and card, and names every file it holds
paths: plugin/lib/claude_bestpractice/freeze.py,plugin/bin/pre-tool,plugin/bin/claude-bp,plugin/lib/claude_bestpractice/migrate.py
date: 2026-11-30
---

## Decision
**`claude-bp freeze` keeps one record per tree and card** (`freezes/<tree>-<card>.json`, built only
by `freeze.record_path`); no card's freeze reads or replaces another's. **An acceptance test belongs
to one card**: naming another open card's is refused naming it, and with none named the default
leaves other cards' tests out. Helpers and runner files may be held by several cards; a freeze
re-stamps them in every other card's freeze still amendable (no product code yet). **A write is
refused if any card holding the path refuses it**, naming those cards. **`+refreeze` lifts only the
cards holding the path written**, is spent once and says which. `--lift` takes a card when
several stand. **The output and `show` list every file held**, by kind. A card with no spec on it
yet is told so at freeze. Revises 0121's "for this tree and one card" and "one Tier B read per
write", and 0127's "the first write lifts the freeze". 0126's amend window stands, and is what
answers #444: tests reviewed before any product code are put in without the word.

## Why
#438, #445: three planners on one tree, three cards. The first froze; the other two were refused
over files nobody else held; after the founder's `+refreeze` the second's freeze silently
replaced the first, whose tests then took any write. "5 file(s) by hash" named one of five.

## Rejected
- **One per-tree file holding every card.** A read-modify-write two planners race on.
- **Freezing only after a recorded test review.** Fails open when the review is skipped.

## Cost accepted
Product code from any card closes every card's amend window in that tree. A session still on the
old code reads only `<tree>.json` until it upgrades. Repair 0067 moves existing freezes.
