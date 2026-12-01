---
title: A session's CLI is the one Claude Code names, and its registry says which conversation it holds
paths: plugin/lib/claude_bestpractice/claude_process.py, plugin/lib/claude_bestpractice/sessions.py, plugin/lib/claude_bestpractice/worktree.py, plugin/lib/claude_bestpractice/hookio.py, plugin/bin/claude-bp-doctor
date: 2026-11-30
---

## Decision
**A hook's CLI is the one Claude Code names in `CLAUDE_PID`, while it is still above the hook**
(`claude_process.cli_of_this_process`); no process is told by its name, in `resolve_owner`, the
sweep of a removed tree or the Stop gate's `claude -p` question. **Claude Code's registry,
`<config dir>/sessions/<pid>.json`, says which conversation a CLI holds and whether a process is
one**, read only where `procStart` is that pid's start time now and `pidDomain`, if any, is this
namespace. A record whose CLI is listed under another conversation is dead to every gate (revises
0028, which asked `claude agents --json` at a start; names are still asked there). A record
naming no CLI listed under its conversation takes the writing hook's CLI (widens 0093; 0091 holds
for a record whose own CLI still runs it). A removed tree spares a CLI the registry lists (0059).
`claude-bp doctor` fails when a running CLI's file lacks `sessionId` or `procStart`, or, run in a
session, when the CLI named to it is not listed under this conversation. With no `/proc` or no
`CLAUDE_PID`, the pid is the hook's parent with PARENT trust, as on macOS; with no registry, a pid's
absence from it says nothing.

## Why
> в целом в плагине не должно быть костыля

On 2.1.332 an `exec -a claude` wrapper was the owner, and a CLI started by its real path was
passed over, so a `claude -p` the chat ran was stamped with the chat. Every hook carries
`CLAUDE_PID`; on this machine its one running CLI's 18 records were all stamped with it.

## Rejected
- **The nearest process above with a registry file naming the hook's session.** Claude Code
  writes and rewrites the file without waiting, so a SessionStart can precede it, and a CLI it
  does not list sent the walk on to the next one above.
- **The name walk where there is no registry.** It is the crutch: `exec -a claude` owns there too.
- **Retiring the tree registry or the resumed-past rule.** The registry lists an old CLI left
  running and the resumed one under one conversation; only the resume says which is the chat.

## Cost accepted
A Claude Code older than `CLAUDE_PID` reads as one with no `/proc`. A CLI the registry omits in a
removed tree is stopped unless a session's tool started it. No repair: an old stamp is replaced by
its session's next hook, and a gone session's record is read against the registry at the next reap.
