---
title: A later review round is a new reviewer; the same one only answers about its verdict
paths: plugin/lib/claude_bestpractice/mergecheck.py,plugin/lib/claude_bestpractice/subagents.py,plugin/agents/independent-reviewer.md,plugin/skills/founder-defaults/SKILL.md
date: 2026-12-02
---

## Decision
**Every review round after the first is a new `independent-reviewer`** in the pull request's
tree, on what changed since, its brief handing it the earlier findings (`_since_the_last_review`,
`DELTA_REVIEW`). The same agent gets only a question about the verdict it just gave: a warm
cache, about 23k, and no round of review. Refusals (`mergecheck._how_to_review`) say "spawn a new
one". Revises 0161 in two places: "The next round goes to the same reviewer, continued" and
"Rejected: A new reviewer for every round (0154)". 0154's "Rejected: resuming" holds again.
`subagents._agent_given`, which named a reviewer continued after an `Agent` call, goes. Kept: a
notification counted by its `<task-id>` and `STARTED` by diff, which hear a reviewer spawned from
a script, where the transcript holds no `Agent` call; and the review by delta, kept by branch, not
by agent. No repair: no state changes shape.

## Why
Measured over this repository and the founder's others: a cold continuation cost 318–360k a round
against 235–292k for a new reviewer on the delta, and peaked at 165k against 86k. Started past
200k of context, the continuation cost more in 6 of 6 rounds; it is cheaper only under about
75–120k, or warm, within about 4 minutes of its verdict. The main session sees neither the
subagent's context nor a pause that short (an implementer's push alone takes longer), so a rule
with a number has nothing to stand on. 10 of 13 later rounds were already run by a new agent, and
new ones found a blocking finding as often (21 of 46 against 5 of 13).

## Rejected
- **Continue while the reviewer's context is small.** The main session cannot see it.
- **A line in the role on reading less.** `independent-reviewer.md` already says code outside
  the delta's reach is not read for findings.

## Cost accepted
A new reviewer re-reads the code the delta reaches, and one in seven grows past 160k: the size a
continuation reaches as a rule.
