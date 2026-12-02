---
title: A step into the shared checkout stays refused, as Claude Code leaves the shell there
paths: plugin/bin/pre-tool,plugin/lib/claude_bestpractice/gitpolicy.py
date: 2026-12-02
---

## Decision
**`pre-tool` keeps refusing a Bash line that leaves the shell in the main checkout**
(`gitpolicy.strands_the_shell`, "this would leave the shell in …", #174), reads included. It was
removed in card 0108 on one probe and put back in the same card. `make refusals`
(`tools/refusals.py`) counts its refusals with every other rule's; a count is not a reason to
remove a refusal without checking the founder's own setup.

## Why
- Claude Code puts the shell back into the session's tree only when the new directory is outside
  every working directory of the session, `additionalDirectories` included (the cwd check in the
  2.1.334 binary). The founder's settings carry `additionalDirectories: ["/home/hedge/dev/startups"]`,
  which holds fuddy, so `cd <fuddy main> && cat package.json` from a fuddy tree leaves the shell
  in the main checkout, where every later call is refused, the `cd` back included.
- The probe that seemed to show otherwise (2.1.333, `claude -p --worktree probe`: "Shell cwd was
  reset to …/probe") ran in a scratch repository outside every additional directory, the one case
  where Claude Code does put the shell back.
- The rule also refuses what the step carries: `git commit -am`, `git add -A`, `touch`, `mkdir`,
  `chmod`, `npm install`, `make build` after `cd <main> &&`. Without it all of these went.

## Rejected
- **Refusing only when the main checkout is inside an additional directory.** The gate would read
  the session's settings at every Bash call, and a directory added mid-session (`/add-dir`) is in
  none of them.

## Cost accepted
A read in the main checkout costs a turn: about 49 refusals in two weeks. The refusal names the
subshell `(cd <main> && …)`, which leaves the shell where it is.
