---
title: The main session reads four images a founder message, then sends screenshot sweeps to the Haiku looker
paths: plugin/bin/pre-tool,plugin/bin/prompt-capture,plugin/lib/claude_bestpractice/ownwork.py,plugin/agents/looker.md
date: 2026-12-05
---

## Decision
**The main session is the integrator (0178): between two founder messages it reads at most
`look_budget` images (4) itself; the 5th on is refused, naming `bestpractice:looker` and saying
to SendMessage the same looker next round.** `pre-tool`, events with no `agent_id`/`agent_type`,
one Tier B file (`ownwork.FILE`) by harness session id; `prompt-capture` opens a window at each
founder message (a message typed mid-turn is read from the transcript only when about to refuse).
`Read` joins the PreToolUse matcher; the top of `pre-tool` answers every subagent Read and every
non-image Read (suffix in any case, or PNG/JPEG/GIF/WEBP bytes) before its library loads. Refused
by `hookio.deny_tool`; fails open; `look_budget 0` is off. The looker (card 0215):
`model: haiku`, tools Read, Bash, Glob, one line per defect, never images; its description is
eight words, what the always-on cap had left (`make budget` 399/400). No repair: absent state
counts from zero; a window holding the dropped code-file fields goes in a week.

## Why
Audit 05.12: the two producing main sessions read 155 and 57 images (~54% of one's context
growth); a start line changed nothing (6/6 A/B), a refusal on the call was obeyed 6/6. Told only
"an agent that views them", the A/B's Sonnet main sent each sweep to three fresh general-purpose
agents on Opus: $4.68 a run against $1.97 without the budget, $3.20 of it the agents'. The same
work on Haiku 5.5 ($0.10/$0.50 per MTok) is about $0.11; one looker continued writes its cache once.

## Dropped: the refuse-once at the 10th code file (`own_code_files`)
Its A/B (Sonnet, a 14-module task): without it the main wrote 29-30 files itself, green, $0.83;
with it, one run was refused on its first write (a count bug) and wrote everything through Bash,
the other was refused once, re-sent 28 writes itself and added an Opus reviewer, $2.07. A refusal
the session can repeat does not make it delegate. No hard cap either: integration and the
founder's taste loop are the main session's own writes.

## Rejected
- **A start or per-turn line**: measured to change nothing, and always-on tokens.
- **Leaving the agent to the session**: it picked general-purpose on Opus.
- **An `if` on the handler**: shared by every tool of the entry; a glob misses `.PNG`.

## Cost accepted
A plain Read starts `pre-tool`: 0.04 s against 0.10 s for the full gate. One more agent listed.
