---
title: Writer roles are isolated by their definition; the session integrates before the next role
paths: plugin/agents/implementer.md, plugin/agents/planner.md, plugin/agents/independent-reviewer.md, plugin/skills/founder-defaults/SKILL.md, plugin/lib/claude_bestpractice/freeze.py, plugin/lib/claude_bestpractice/evidence.py, plugin/bin/evidence-gate, plugin/bin/claude-bp
date: 2026-12-04
---

## Decision
**`implementer.md` and `planner.md` carry `isolation: worktree`.** Claude Code 2.1.336 spawns with
the call's `isolation`, else the definition's; a call passing `cwd` conflicts with it, so the skill
says pass none. The reviewer stays in the session's tree. **The session integrates before the next
role:** the planner commits its tests and reports branch and head; the session merges that branch
as soon as it reports, before the review of its tests and the implementer (cut from the session's
HEAD), and the implementer's before the reviewer, whose brief takes the diff id from its tree.
A `claude-bp-plan` write runs alone or reads a file. The reviewer runs the touched modules' tests
and their importers; the whole suite only on a release's final review. Here an implementer runs
`make lint slop shipped` before handing back (`.claude/rules/implementer-checks.md`).
**A freeze follows its card across trees**: records stay per tree and card (0165); a session reads
its tree's and, from any tree, the newest of each card it holds (`freeze.applying(ctx, session_id)`)
for `claude-bp freeze` and the Stop's card tests (extends 0159). A freeze also ends when a merged
branch holds its branch's tip and its tests (`freeze.merged`, `_taken_by`, never the trunk's tip):
a planner's branch has no pull request of its own (extends 0165).

## Why
02.12 18:34-03.12 02:01 (Moscow) twelve writer agents ran without `isolation` on the call, pinned to
the session's tree: 0050's implementer could not commit, 0113's work was lost to a reboot. Twice a
ledger write chained after `cd` or before `git -C` was refused by Claude Code, unnoticed. 12 of 68
reviewers ran the whole suite (60+ min). 0113's frozen test failed on its driver's argv. One card's
version and 0124's slop reached review once implementers stopped pushing (0173). In two trees the
implementer was told "nothing is frozen in this tree", and a planner's freeze would never end.

## Rejected
- **The brief alone**: twelve briefs in one night left `isolation` out.
- **Isolating the reviewer**: the diff id it reports must be the one the merge takes.
- **Reading every tree's freezes**: another session's card would run as this one's.
- **Copying the record into the implementer's tree**: two records of one card to keep and end.

## Cost accepted
A worktree per writer and a merge before each next role. A session holding a card reads every
freeze file of the clone at its Stop. A freeze whose branch is gone before a branch that took it
merged lives until its card is withdrawn.
