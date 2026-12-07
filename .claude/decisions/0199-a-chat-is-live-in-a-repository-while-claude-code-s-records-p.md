---
title: A chat is live in a repository while Claude Code's records put its project, its shell or a running agent's there
paths: plugin/lib/claude_bestpractice/sessions.py,plugin/lib/claude_bestpractice/hookio.py,plugin/lib/claude_bestpractice/hostos.py
date: 2026-12-07
---

## Decision
A record of repository X that every earlier test finds live is **not live** (`sessions._gone_elsewhere`, last in
`is_live`) when all three hold: the registry entry of its CLI holding this chat names no project within X's
trees (`git worktree list`); the newest line of the chat's main transcript (`<config>/projects/*/<chat>.jsonl`,
newest copy by mtime, last 1 MiB only, `hookio.last_place`) whose `cwd` lies in a repository was written after
the record's heartbeat and names a place outside X's trees; no agent of the chat whose `agent-<id>.meta.json`
lacks `"finished": true` has the newest in-repository `cwd` of its transcript within X's trees. Paths compare
through `hostos.within` (Windows rules for Windows paths). Not live then means everywhere `is_live` is read:
board, roster, `inbox.broadcast`, leases, cards, and `reap`, which takes it like a dead record (reap log,
record, leases, `plan.release`). `sessions.adopt` gives a chat that comes back what the reap took: baseline and
instruction from the reap log, cards through `plan.reclaim` (card 0231).

## Why
On 07.12 a claude-bestpractice chat got fuddy's merge notice for #1364: its hooks had registered it in fuddy
when its shell was there, and its live CLI kept that record live for as long as it ran. The founder: «что за
привязка зачем она». The transcript's `cwd` follows a `cd` and EnterWorktree; the registry `cwd` (the project)
follows only EnterWorktree, so it keeps a chat of X that only looks elsewhere with a `cd`. Agents start with the
chat's shell and work there until done. Only a positive word takes a chat out: no transcript, no line naming a
repository, a shell outside every repository, a record newer than the line, or git listing no trees leave the
record judged as before. No new field and no migrate step: the next reap in each repository is the repair.

## Rejected
- **A heartbeat timeout**: a chat quiet for hours in X is X's (criterion 5); the founder asks for no timeout.
- **The project alone**: a chat started in its own repository works in X with its shell; it would leave X.
- **Dropping agents (rule b)**: an agent with its shell in X places its calls in X; dropping it frees leases of a
  session that edits X. Cost: the chat leaves X when such an agent finishes, not at once (card A3).
- **Reading the whole transcript**: hooks run on every tool call; 1 MiB is what `_last_worked_in` already reads.
- **Keeping the record dormant instead of reaping**: a second liveness state for every reader; the reap log and
  `plan.reclaim` already carry a returning chat's baseline and card.
- **`claude agents --json` or /proc cwd**: the first is a session-start-only call, the second Linux only and the
  registry's value.
