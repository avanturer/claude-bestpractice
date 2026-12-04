---
title: Writer roles are isolated by their definition; the session integrates before the next role
paths: plugin/agents/implementer.md, plugin/agents/planner.md, plugin/agents/independent-reviewer.md, plugin/skills/founder-defaults/SKILL.md
date: 2026-12-04
---

## Decision
**`implementer.md` and `planner.md` carry `isolation: worktree` in their frontmatter.** Claude
Code 2.1.336 reads it from a plugin agent's definition and spawns with the call's `isolation`,
else the definition's, so a call cannot turn it off; a call that passes `cwd` conflicts with it,
and the founder-defaults skill says not to pass one. The `independent-reviewer` stays in the
session's tree. **The session that started a role integrates before the next one:** the planner
commits its tests on its branch and reports the branch and its head; the session merges that
branch into its own tree before spawning the implementer, whose tree is cut from the session's
HEAD, and merges the implementer's branch before sending the reviewer, which reviews that tree's
diff (the subagent brief computes the diff id from the reviewer's tree). A `claude-bp-plan` write
runs as a command of its own, or reads its body from a file. The reviewer runs the test files of
the modules the diff touches and those that import them; the whole suite only on a release's
final review. In this repository an implementer runs `make lint slop shipped` before handing
back (`.claude/rules/implementer-checks.md`).

## Why
02.12 18:34 to 03.12 02:01 (Moscow) twelve writer agents were sent without `isolation: "worktree"`
on the call: pinned to the starting session's tree, they worked in /tmp; card 0050's implementer
could not commit, card 0113's work was lost to a reboot. `planner.md` never said to commit, so an
isolated implementer could not see the planner's tests. Twice a ledger write chained after `cd`
or before `git -C` was refused by Claude Code's own worktree check, and the session reported card
0030 closed when it was not. 12 of 68 reviewers ran the whole suite, delta reviews included: over
60 minutes duplicated. Card 0113's frozen test failed on its own driver's argv and could never
pass. Two blocking findings (0121's unbumped version, 0124's slop) were two-second checks nobody
ran once implementers stopped pushing (decision 0173).

## Rejected
- **The brief alone**: twelve briefs in one night left `isolation` out.
- **Isolating the reviewer**: its tree would be cut from the session's HEAD, and the diff id it
  reports must be the one the merge takes.
- **A gate refusing an un-isolated writer spawn**: the definition already decides it, with no
  process per call.

## Cost accepted
Every planner and implementer pays a worktree creation, and the session pays a merge before each
next role. A project's own agent named `implementer` is not isolated by this.
