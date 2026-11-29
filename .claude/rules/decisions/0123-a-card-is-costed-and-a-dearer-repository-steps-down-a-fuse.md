---
title: A card is costed against the first twenty, and a dearer repository steps down a fuse that bugs step back
paths: plugin/lib/claude_bestpractice/fuse.py, plugin/lib/claude_bestpractice/plan.py, plugin/lib/claude_bestpractice/subagents.py, plugin/lib/claude_bestpractice/spend.py, plugin/bin/claude-bp, plugin/bin/session-start, plugin/skills/founder-defaults/SKILL.md
date: 2026-11-29
---

## Decision
**A card's cost is what its holders spent between `claim` and `done`**: each holder's own and its
subagents' transcripts, by harness id, a request split between the cards its session held then.
None where nothing is read, never 0. **The median of the first 20 costed cards is the baseline**;
before it the fuse is off and `claude-bp spend` says so. **At most once per 10 costed cards**, the
last 10's median past it by more than 20% steps a rung down the ladder, at or under it steps back.
Rung 1: the planner runs at `high` — the gate accepts it, and sends a planner call naming no effort
back for it; `xhigh` spelled out still passes. Rung 2: the second review pass is asked only on
auth, payments and migrations, in the skill alone: no mechanism runs a second pass. Tests, the
reviewer, the merge check and the migration gate never move. Revises 0118 for the planner alone.
**Escaped bugs**: fix and revert commits on a card's files within 14 days of its close, per day
of exposure; more after a step down than in the 10 cards before it steps back and never again.
**The board says a move once**, at the next start. One Tier B file, `fuse.json`, kept by a purge.

## Why
> Если дороже, спускается по лестнице … Лестница не трогает: тесты, ревьюера, проверку перед
> мержем, гейт миграций. Рядом считаются сбежавшие баги

Criteria: quality must not drop; spend must not grow. Opus at high scored 94% of xhigh's 98% for
1.4 against 3.4 times medium (0118): the first rung that saves without touching a check.

## Rejected
- **The cost on the card.** Cards are rewritten by every move; Tier B is shared by every tree,
  as the transcripts are this machine's. Tier A would commit one machine's spend.
- **Accepting `high` and saying it only on the board.** Sessions after that start never see it.
- **A repair costing cards claimed before.** Their claim moment is gone; a later stamp would cost
  them low and step the ladder over cheap-looking work.
- **Equal windows for the bug rate.** Judged at the tenth card, the newest has had none.

## Cost accepted
A card closed before the merge that lands it counts that merge's `fix:` commit. A young group's
rate reads high, so the fuse steps back sooner than it must. Cards in flight at the upgrade go
uncosted.
