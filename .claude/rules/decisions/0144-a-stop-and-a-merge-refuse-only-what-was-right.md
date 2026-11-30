---
title: The Stop gate and the merge refuse only what was right when measured, and keep the board without a refusal
paths: plugin/bin/evidence-gate, plugin/bin/review-commit, plugin/lib/claude_bestpractice/mergecheck.py, plugin/lib/claude_bestpractice/pullrequest.py, plugin/lib/claude_bestpractice/delivery.py, plugin/lib/claude_bestpractice/options.py, plugin/lib/claude_bestpractice/reviewrules.py
date: 2026-11-30
---

## Decision
**Deleted, not switched:** the Stop refusals for a new dependency (`compare_dependencies`), scope
drift (`scope_drift_block`) and work no card names; 0014's second ask; "merge it now" over a
`+merge` on record. A new dependency is one line to the session, once per name, by its
manifest's grammar. **Files no card of the session names go on its card at the finish** (held,
else paused, else one `claim` would hand back, else the one the founder's message opened, else
one titled by their statement of work when `opens_a_card` reads it as work, held:
`plan.hold`); the turn ends, said in one line. **A runner missing from the
committed tree's checkout** (`_missing_runner`) is unverified, not red. **One merge list**
(`mergecheck.judge`, for the merge, the Stop's hand-off and the status line): the suite passed
on the head's tree (where the repository has a suite: `make check`, a declared command or a runner found; one with none has nothing to be green), code changed since `+merge`, `+migration` for data lost, an
`independent-reviewer` past 100 logic lines or on a risky path and its blocking verdict, CI and
runner files named before the word. Gone: red records, UNVERIFIED finishes, stopped runs,
uncommitted files, review findings and the dismiss command, migration-number clashes,
GitHub's head and checks, the base, notes. **The commit review reads product code only** and has
no `secret` class. Supersedes 0014's second half, 0036, 0055, 0074's test-only checks, 0052's
merge half and 0120's GitHub, base and notes. Repair 0065 clears what they left.

## Why
> а не думал ли ты что то прям отключить например баганное что невохможно универсально настроиь или селать это максимально простым и только для самого важного

Thirty days of this machine: 88 dependency refusals (one session 62), 18 drift and no-card,
7 "merge it now" all wrong, 3 committed-tree reds all `vitest: not found`, and 50 merge-list
blocks of which 3 were right: a destructive migration, a reviewer's block, CI files.

## Rejected
- **A switch per refusal.** A switch nobody turns is the refusal kept.
- **Removing the merge lane here.** `take_the_lane` is called from `pre-tool`.

## Cost accepted
An UNVERIFIED finish, a red record or uncommitted files no longer hold a merge: the head's
green does. A migration number taken twice is found at deploy. A card filed at the finish has
no `--done-when`. `pre-tool` still writes the record's `refusal`, which nothing reads.
