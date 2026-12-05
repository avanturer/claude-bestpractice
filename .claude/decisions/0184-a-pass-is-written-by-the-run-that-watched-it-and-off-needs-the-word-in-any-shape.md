---
title: A pass is written only by the process that ran the check, and `claude-bp-ci off` asks for the word in any line shape
paths: plugin/lib/claude_bestpractice/ci.py,plugin/bin/claude-bp-ci
date: 2026-12-05
---

## Decision
**No process reports a result.** The pre-push hook runs its check through `claude-bp-ci run --push`
(`ci.run(ctx, push=True)`): the plugin runs `push_check` in its own group under the machine's one
heavy run, reads the exit code, and writes the pass (stamped with the tree read as the run began,
none over uncommitted work) or the failed run, printing what it recorded. It never runs a command its
caller names. **`record-green` and `record-run` record nothing**, exit 1 and name `claude-bp-ci run`;
called by a hook of ours stamped with an older version, they replace it (`ci.refresh`, now an atomic
replace, since the shell running it reads it as it goes). Where the plugin's copy cannot run (probed
before the run with `one-at-a-time --`, never read off the check's status) the shell tiers run the
check and record nothing. **`claude-bp-ci off` under Claude Code** (`CLAUDECODE` or `CLAUDE_PID` set,
or a registered CLI above it) needs the founder's `pre_push off` and spends it; their terminal needs
none. `pre-tool`'s refusal of the plain spellings stays; no new reading of the line is added.
Applies 0013 and 0006 to every line shape; keeps 0063 and 0120.

## Why
> исправь все до полного конца и новые issue

Card 0159's reviews: `record-green` recorded what its caller said, and only `pre-tool` reading the
line stood in the way. Five rounds of patching that reader each met a shape it missed (a variable,
`bash -c`, `eval`, `xargs`, a Python subprocess, `BASH_ENV`, a hook of the session's own under
`core.hooksPath`). In fuddy on 12.11 at 13:36 мск a session ran `claude-bp-ci record-green "make ci"`
to put a pass on record for the merge; it was refused only for its plain spelling.

## Rejected
- **Process ancestry**: a session's own pre-push under `git -c core.hooksPath`, or the real hook run
  with `BASH_ENV`, puts git or the hook above a forged call.
- **A secret only the hook holds**: the hook file is readable. **A nonce from a begin verb**: anyone
  can call it.
- **Another round on `verbs_run`**: each round met the next shape.

## Cost accepted
- A hook written before this records nothing until its own push or a session start replaces it; that
  push's check runs again on the next push.
- The founder's IDE terminal sets `CLAUDECODE`, so `claude-bp-ci off` there needs `pre_push off`.
- Not closed, named: a session that strips Claude Code's variables and reparents itself away
  (`env -u CLAUDECODE -u CLAUDE_PID setsid -f claude-bp-ci off`); an old cached copy of the plugin run
  directly with `CLAUDE_BESTPRACTICE_NO_HANDOVER` set (or under a stale `LOADED_FROM`), whose
  `record-green` still records; a session writing Tier B with its own code (the state gate's,
  0084/0141); the environment changing a watched run (`MAKEFLAGS=-n`).
