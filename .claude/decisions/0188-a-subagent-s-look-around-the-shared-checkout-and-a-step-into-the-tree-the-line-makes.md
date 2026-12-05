---
title: A subagent's look around the shared checkout and a step into the tree the line makes are not refused
paths: plugin/bin/pre-tool,plugin/lib/claude_bestpractice/gitpolicy.py
date: 2026-12-05
---

## Decision
**The cd gate (`gitpolicy.strands_the_shell`, "this would leave the shell in …") refuses only a
line that really leaves a shell in the shared checkout.** Two changes, card 0205:

- **A subagent's call.** Claude Code resets an agent's shell directory between Bash calls: its Bash
  tool skips recording where a command ended when the call carries an agent id (2.1.337, `en=!!agentId`
  before the cwd update), and every agent's prompt says "Agent threads always have their cwd reset
  between bash calls". So a subagent's line that only reads (`shellcmd.only_reads`, or `find` with
  no action) passes after `cd <main>`. Anything else it runs there stays refused, with its own
  reason ("this line acts in …, which is the shared checkout"), since `touch`, `git add -A` and
  `git commit -am` after the `cd` meet no other rule (decision 0167).
- **A tree the line makes.** `git worktree add <path> … && cd <path>` is a step into a linked
  worktree (`gitpolicy.trees_made`), which git cannot list before the line runs. It was named the
  shared checkout.

The session's own shell is unchanged: a line that ENDS in the shared checkout is refused, and a
`cd` that comes back or sits in a subshell passes, as before (decision 0167).

## Why
Seen in one project on 05.12: three review agents refused `cd <main> && find … 'review-5-*'`, and
a session refused six times after `git worktree add <main>/.claude/worktrees/s2-fast … && cd
<main>/.claude/worktrees/s2-fast`, its new tree called the shared checkout.

## Measured on 2.1.337, not changed here
- A session Claude Code isolates (`--worktree`, EnterWorktree) is refused `git worktree add` into
  the shared checkout's directory by Claude Code itself; where it is not isolated, no Claude Code
  rule strands a shell in a sibling tree. Letting the made tree through strands nothing.
- A shell an isolated session leaves in an EXISTING sibling worktree inside one of its working
  directories is refused by Claude Code on every later call ("is in a different worktree"), the
  `cd` back included. The nested-tree exemption (2.1.302's measurement) predates that; it is left
  for its own card.

## Rejected
- **Exempting a subagent's line whole.** Its writes after `cd <main>` went through: the stranding
  rule was the only one refusing them.
