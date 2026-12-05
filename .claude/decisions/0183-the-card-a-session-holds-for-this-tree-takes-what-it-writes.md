---
title: The card a session holds for this tree takes what it writes, and the founder is told at the turn's end
paths: plugin/bin/evidence-gate,plugin/lib/claude_bestpractice/plan.py,plugin/lib/claude_bestpractice/migrate.py
date: 2026-12-05
---

## Decision
**What a session writes that no card of its own names goes on the one card it holds for this tree's
branch; where none is, the one held for the trunk or for no branch (claimed in the main checkout,
#131); where not exactly one answers, on no card, and none is filed or taken** (`plan.answering`),
at the Stop (`_put_on_the_board`) and at each write (`plan.note_written`, `also_wrote`). **A file a
card waiting in `next` or `paused` names by its own path is that card's**: it goes on none the session
holds, and the waiting card is not touched (`plan.named_by_a_waiting_card`; a folder above it does
not count). Holding no card, decision 0144's chain is unchanged. **The line saying so is the Stop's
`systemMessage`** on the exits that let the turn end, never the session's inbox, which delivered it
as another session's message; a refusing Stop says nothing of it and keeps it on the session's record
for the next Stop that lets the turn end, which says it once. Repair 0080 drops such a line still
queued. Narrows 0144's "its card" and its "said in one line"; restores 0009 (the inbox carries facts
between sessions).

## Why
> исправь все до полного конца и новые issue

Issue #494: a chat's one card, claimed for its agent's branch, collected files its other tree wrote
that a waiting card named, and each arrived as a cross-session message, three turns in forty minutes.
This repository's integrating session put every agent's file on its first card of sixteen; 24 such
messages across four sessions since 30.11.

## Rejected
- **Keeping the line in the inbox under another wording**: any line there starts a turn.
- **Counting a folder a waiting card names**: fuddy's 231 waiting cards name `docs`, `mobile/app`;
  almost nothing would go on any card.
- **Guessing among several cards held for this branch**: the wrong one is what #494 reported.
- **Moving files already on a wrong card**: nothing tells a wrong one from a right one.

## Cost accepted
A session holding cards only for its agents' branches leaves what it writes itself on no card, as
the integrating session does with its version bump; `pre-tool`'s context line still names the first
card held.
