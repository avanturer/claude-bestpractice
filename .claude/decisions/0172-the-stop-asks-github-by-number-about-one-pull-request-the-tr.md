---
title: The Stop asks GitHub by number about one pull request the trunk left open, and a head is read in any shell shape
paths: plugin/lib/claude_bestpractice/pullrequest.py, plugin/lib/claude_bestpractice/shellcmd.py, plugin/lib/claude_bestpractice/migrate.py, plugin/bin/evidence-gate
date: 2026-12-02
---

## Decision
**A `--head` written on `gh pr create` is the head in any shell shape** (`( )`, `{ }`, `if`,
`for`, `case`; `owner:branch` is the branch), read by `shellcmd.commands_in_any_shape`. With no
`--head`, a line holding a subshell, a `case` or a function is filed nowhere and notes no opening;
`{ }`, `if` and loops are read in order, their reserved words off the front.
**After `reconcile`, the Stop asks GitHub `gh pr view <n>` about one open numbered record**: the
one asked longest ago (`pull-requests-asked.json`); the branch the Stop stands on only once
`origin` has let go of its head. A call that times out silences the asking for 15 minutes. Only
MERGED settles it, and takes it out of the founder's `+merge` pool. A session start, the status
line and `claude-bp` never ask. **Repair 0075**: one `gh pr list --state open`; a record kept as
merged whose number GitHub lists open goes back to OPEN under GitHub's head, and the rows filed
under the wrong branch for that pull request are dropped (its number, and the number-0 opening row
sharing its `opened_at`), so that branch has its earlier record again.
Pending, never marked done, until it has asked (a clone with no remote is done at once).

## Why
#477 opened as `(cd <tree> && gh pr create --head fix/… …)` was filed under the session's branch,
which main held, and settled merged; the founder's `+merge` never named it. #471 reached main
through a release branch's merge naming no number, with this clone's branch on a sibling commit:
nothing local could settle it, and every refusal said the word "still names #471" (card 0124).

## Rejected
- **Asking by head** (`gh pr list --head`, `gh pr view <branch>`): a branch outlives its pull
  request, and GitHub answers about the last one on it.
- **Asking every open record each Stop**: one call is the budget; the rotation reaches each.
- **Reading a `cd` inside `( )` as moving what follows**: it moves nothing after the group.

## Cost accepted
One `gh` call on a Stop while another branch has an open numbered record. The branch a Stop
stands on, while the remote still has it, is left to Stops elsewhere: asking it there spent a call
on every Stop of the work it hands off. Until a merged record exists, repair 0075 stays pending and
each start reads the pull-request log.
