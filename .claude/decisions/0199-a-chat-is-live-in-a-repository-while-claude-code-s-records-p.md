---
title: A chat is live in a repository while Claude Code's records put its project, its shell or a running agent's there
paths: plugin/lib/claude_bestpractice/sessions.py,plugin/lib/claude_bestpractice/hookio.py,plugin/lib/claude_bestpractice/hostos.py
date: 2026-12-07
---

## Decision
A record of repository X that every earlier test finds live is **not live** (`sessions._gone_elsewhere`, last in
`is_live`) when all three hold: no registry entry holding this chat (found by its id, not the record's pid, which
macOS and an unconfirmed Windows CLI never confirm) names a project within X's trees (`git worktree list`); the
newest act of the chat (`hookio._an_act`: a tool call, a prompt, a Poll's delivery; never a call's result, hook
lines, model text or the turn's end, which follow an X call made by path from Y) in its main transcript (newest
copy, last 1 MiB, `hookio.last_place`) with a `cwd` in a repository is newer than the record's heartbeat and
outside X's trees; no agent whose `agent-<id>.meta.json` lacks `"finished": true` has its newest in-repository
`cwd` in X's trees. Paths compare through `hostos.within`. Not live everywhere `is_live` is read; `reap` takes
it as dead. `adopt` gives a returning chat its baseline, instruction and cards back (card 0231).

## Why
07.12: a claude-bestpractice chat got fuddy's #1364 merge notice; its record from its shell's visit to fuddy stood
live while its CLI ran. The founder: «что за привязка зачем она». A transcript `cwd` follows `cd` and EnterWorktree,
the registry `cwd` (project) only EnterWorktree: it keeps a chat of X that looks elsewhere with a `cd`. Only a positive word takes a chat out: no transcript, no line naming a
repository, a shell outside every repository, a record newer than the line, or git listing no trees leave the
record judged as before. No new field and no migrate step: the next reap in each repository is the repair.

## Rejected
- **A heartbeat timeout**: a chat quiet for hours in X is X's (criterion 5); the founder asks for no timeout.
- **The project alone**: a chat started in its own repository works in X with its shell; it would leave X.
- **Dropping agents (rule b)**: an agent with its shell in X places its calls in X; dropping it frees leases of a
  session that edits X. Cost: the chat leaves X when such an agent finishes, not at once (card A3).
- **Reading the whole transcript**: hooks run on every tool call; 1 MiB is what `_last_worked_in` already reads.
- **A dormant record instead of a reap**: a second liveness state for every reader.

## Forging
The transcript is found by the chat's id, so a session can write a fake newer copy. `last_place` returns a cwd and
a time, never text: the founder-word guard (0155, 0010) lets it off by name. A fake takes a chat out of X only with
its registry project outside X too and the fake line newer than its last call in X. Under full every call there
refreshes `heartbeat_at` (or re-adopts a reaped record), so it cannot write in X while off X's board. Under lite
pre-tool writes no record (0197): a forger stays off X's board while it writes, and lite takes no lease. Leases
freed while gone are not given back; pre-tool takes each again at the next write, unless another session holds it
by then. Baseline and cards come back (`adopt`).
