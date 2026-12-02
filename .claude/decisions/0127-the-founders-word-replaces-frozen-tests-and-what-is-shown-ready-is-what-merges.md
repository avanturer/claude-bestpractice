---
title: The founder's word replaces frozen tests, and what is shown as ready is what merges
paths: plugin/lib/claude_bestpractice/freeze.py, plugin/lib/claude_bestpractice/pullrequest.py, plugin/lib/claude_bestpractice/sessions.py, plugin/bin/pre-tool
date: 2026-11-30
---

## Decision
**After `+refreeze`, the first write to the card's frozen tests goes through, lifts the freeze
and spends the word**; a freeze of that card then takes the amended tests even where they pass,
once product code exists. Without the word passing tests are refused, as 0121 says. This revises
0121's "only over tests that fail" and 0126's window for a freeze the founder's word replaced.
**The Stop hand-off and `claude-bp status` list the merge gate's own items** that git alone can
read off the diff (no independent review of it, CI or runner files changed), so a `+merge` said
after them covers them (0052). **A session's baseline moves forward when its branch changes**
onto work the remote trunk already holds, or off a baseline the branch does not contain.
**A read that only asks how something stands, five seconds after the call before it, is no
repeat.**

## Why
> так же у тебя есть чат с клод кодом в хакатоне юкассы все что он делал и как работал с плагином

In that chat the founder said `+refreeze`, then had to type `! claude-bp freeze --lift` after
auto mode refused it, and the 17 amended tests ended unfrozen; the hand-off said "passes every
check" and the merge then needed a second `+merge` for CI files it had not shown; the board kept
two merged pull requests open, the baseline listed the whole tree, and a CI poll was refused seven
times as a loop.

## Rejected
- **Lifting a freeze on the word alone, before a write.** The word is spent on the act it allows.
- **Running the whole merge gate at every Stop.** A GitHub round trip per turn; git alone answers
  the two items the founder decides.
- **A configurable poll gap.** One more knob for a number no session needs to choose.

## Cost accepted
A write the founder did not mean, made after their `+refreeze`, replaces the tests. A poll that
writes nothing but runs every five seconds forever is not stopped by the repeat detector.
