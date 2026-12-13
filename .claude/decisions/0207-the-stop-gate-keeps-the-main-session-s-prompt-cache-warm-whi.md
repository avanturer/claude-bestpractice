---
title: The Stop gate keeps the main session's prompt cache warm while its agents work
paths: plugin/bin/evidence-gate-after-the-turn, plugin/lib/claude_bestpractice/keepalive.py
date: 2026-12-13
---

## Decision
**A Stop the gate lets end with exit 0, while an agent of the chat still runs over a context of 150k or more,
waits and wakes the session at 55 minutes** (`keepalive.hold`, from `evidence-gate-after-the-turn` only):
gate exit 0, the lite `quick.silent()` path and the gate's silent exits; an exit of 2 passes unchanged. It
sleeps in 60-second steps until the Stop's time + 55 min, then exits 2 with one fixed line: "Prompt-cache
keep-alive: N agents still running. Do nothing — no tool calls; one short line in <the founder's language>,
end the turn." It exits 0 at once, silently, when `founder.Listener(after_the_turn=True)` hears the founder
or the session (which also retires an older wait of the same chat, so one live wait per chat), when the chat's
CLI (`claude_process.cli_of_this_process`) is gone, or when under 60 s of the window is left at the start.
Not under Codex, not where `hookio._the_cli_waits()` (`claude -p`), not where `config.enforcing` is false,
not after 4 wakes in a row: Tier B `keepalive/<chat>` counts them, and a Stop whose turn began with anything
but a wake (read off the transcript's tail) starts the count again. No new hook entry, nothing in `codex.json`.

**Not a daemon** (product.md): a hook process Claude Code started, bounded by the hook's own timeout (3600 s),
that ends on any activity in the chat and with the chat's CLI. Nothing runs between chats or outlives one.

## Why
The Real City chat (13.12.2026): the main session waited on background agents for over an hour four times;
Claude Code's idle compaction fired in none of them (once, with no agents running), and each wake re-wrote
~400k tokens of prompt cache, ~$6.5 a time, $26 in all, 30% of the main session's spend. One request read at
~55 minutes refreshes the 1-hour cache for ~$0.1-0.34. Four wakes in a row cover about four hours for under
$1.5, where a cold re-write costs $6.5.

Lite is the default (0204), so the cheap checks (agents, context off the transcript's last 4 MiB) are in `quick`.

## Open
- The entry's `statusMessage` ("claude-bestpractice: verifying"): Claude Code 2.1.346 describes it as the
  spinner text while the hook runs. Whether a background (`asyncRewake`) hook's spinner shows after the turn,
  and so for the whole wait, was not measured. If it does, the founder sees "verifying" for up to 55 minutes.
- Claude Code has its own wake limit for background hooks, value unknown; four in a row is meant to stay under.
- The gate's exit-0 body (a board line) is dropped when the wait ends with 2: Claude Code reads only stderr there.

## Rejected
- **A style line asking the session to schedule a wake-up**: advisory, and the style is at its token cap.
- **Compacting instead**: idle compaction did not fire in these waits; a forced one loses context, a read costs cents.
- **A new hook entry or a separate process**: the budget is 12, and a process outside a hook is a daemon.
