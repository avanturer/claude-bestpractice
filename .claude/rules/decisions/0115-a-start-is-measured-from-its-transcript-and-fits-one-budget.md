---
title: A session's start is measured from its transcript, and what this plugin adds fits one budget
paths: plugin/lib/claude_bestpractice/startup.py, plugin/lib/claude_bestpractice/board.py, plugin/bin/session-start, plugin/bin/claude-bp, plugin/lib/claude_bestpractice/rulescope.py, plugin/lib/claude_bestpractice/skilluse.py
date: 2026-11-28
---

## Decision
**`claude-bp rules` itemises a session's first request from the newest transcript here**: the
total Claude Code was billed, then the SessionStart hooks, the skill listing, each MCP server's
instructions, the instruction files, the agent and deferred-tool listings and the system prompt,
each in tokens from bytes, and the rest. It names **the listed skills nobody here read since the
count began**, by whose they are with the switch that is the founder's, and **the MCP servers
no session here called in 30 days**, with `deniedMcpServers`. Past `SCOPE_RULES_AT` it names the
largest sections of the largest always-on files. Counted, never acted on (decision 0080).

**A session start adds at most `board.SESSION_START_BYTES` (1,000 tokens), fence included**,
the restored checkpoint after a compaction apart. The lines about this start and this session
are said whenever they hold; the board fits what they leave, dropping whole parts in turn
(what was tried, the open items, the plan) and naming where each is read. The housekeeping
notices take turns in the rest, the one shown longest ago first; those left off are counted on
the board and printed by `claude-bp status`.

**A skill the newest session was listed is loadable** though no disk this reads has it.
**A pull request the board's OPEN PULL REQUESTS line names is not named again as idle.**

## Why
> понять если ли у нас тут неоптимальный, неавтоматизированная несовременная и менее качественная
> чем могла быть трата начального контекста

Measured on the founder's product repository: an 85,000-token first request, of which the plugin
counted under a third. Its own session-start lines were 8.2 KB, about 2,300 tokens: a character
cap on the board alone, which reads Cyrillic at half its bytes, and twenty lines after it with
none. One pull request was named twice; `update-config`, in every session's listing, was called
gone; `rules` said nothing about a layer at five times `SCOPE_RULES_AT` (#392-#397).

## Rejected
- **Per-project enabling of packs.** Decision 0101's reason stands; the unread list names the
  founder's switch instead.
- **Disabling unread skills or servers.** The founder's call, on the number.
- **Cutting the notices to fit.** A sentence cut off names no remedy; a whole one waits its turn.
- **Asking Claude Code for the request's parts.** No API gives a hook or a command the listing.

## Cost accepted
The itemisation reads an undocumented transcript format and says which parts it found none of.
A notice can wait a few starts for its turn.
