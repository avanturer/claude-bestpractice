---
title: A step into the shared checkout is not refused, as Claude Code puts the shell back
paths: plugin/bin/pre-tool,plugin/lib/claude_bestpractice/gitpolicy.py
date: 2026-12-02
---

## Decision
**`pre-tool` no longer refuses a Bash line that leaves the shell in the main checkout**
(`gitpolicy.strands_the_shell`, "this would leave the shell in …", #174). A write there is still
refused by the worktree rule, and a subshell `(cd <main> && …)` is still read as what it runs there
(0017). `make refusals` (`tools/refusals.py`) is the measure for the next gate like it: refusals per
rule over two weeks, and the shares retried as written or answered by the founder.

## Why
Checked live once on Claude Code 2.1.333: `claude -p --worktree probe` in a scratch repository,
hooks of this plugin off, four Bash calls.
- `cd <main> && cat README; pwd` printed `probe`, `<main>`, then "Shell cwd was reset to
  <main>/.claude/worktrees/probe".
- The next `pwd` printed `<main>/.claude/worktrees/probe`. `echo probe > probe.txt` wrote into the
  tree, and `<main>/probe.txt` did not exist.
- `cd <main> && git status` was refused by Claude Code itself: "This session is isolated in the
  worktree …, but this command changes directory to the shared checkout … before running git".
So the shell is never stranded, and 49 refusals in two weeks guarded nothing (`make refusals`).

## Rejected
- **Keeping it for an older Claude Code.** The plugin follows the current harness, and the
  refusal costs a turn on every read.

## Cost accepted
A Claude Code that stops putting the shell back strands a session again; the next `make
refusals` will not show it, since nothing refuses it.
