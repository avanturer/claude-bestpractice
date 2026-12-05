---
title: The main session reads four images a founder message, then sends screenshot sweeps to the Haiku looker
paths: plugin/bin/pre-tool,plugin/bin/prompt-capture,plugin/lib/claude_bestpractice/ownwork.py,plugin/agents/looker.md
date: 2026-12-05
---

## Decision
**Between two founder messages the main session reads at most `look_budget` images (4); the 5th
on is refused, naming `bestpractice:looker` and to SendMessage the same looker next round.**
`pre-tool` counts events with no `agent_id`/`agent_type` in one Tier B file (`ownwork.FILE`) by
session id; `prompt-capture` opens a window at each founder message. `Read` joins the PreToolUse
matcher; `pre-tool` answers subagent and non-image Reads (suffix any case, or image bytes) before
its library loads. Fails open; `look_budget 0` is off. The looker: `model: haiku`, Read/Bash/Glob,
a line per defect, never images; an eight-word description (`make budget` 399/400). No repair.

## Why
Audit 05.12: two producing main sessions read 155 and 57 images (44% of one's growth). A start
line changed nothing (6/6 A/B); a refusal on the call was obeyed. Left to choose, the session sent
sweeps to fresh Opus agents ($4.68 a run vs $1.97); with the looker the total stays at baseline.

## Dropped: the refuse-once at the 10th code file (`own_code_files`)
A/B (14 modules): without it 29-30 files by the main, $0.83; with it one run (refused at its first write, a count bug) wrote all through
Bash, the other re-sent 28 writes and added an Opus reviewer, $2.07.

## Rejected
A start or per-turn "delegate" line for the main session (changed nothing); the agent left to the session (it chose Opus); an `if` on
the handler (misses `.PNG`); a main thread without Write/Edit (`--agent`: its code is 4-16% of
growth, it writes through Bash, hand-offs cost 2.6-5.9x tokens); capping subagent reports (they
are what it reads); trimming the plugin's own text (1.1-1.8% of growth).

## The question is closed (05.12, three independent decision reviews agreed)
The main session is the single writer and integrator, not a dispatcher that never writes; it hands
off what fills its context without its judgement (search, bulk reading, card code, review, web,
screenshots). The plugin refuses at the call only where a measured sink has a cheaper text-returning
reader, the refusal is obeyed and the A/B total is not above baseline: today images alone (5% of
all growth in four finished sessions). Reopen only if a finished session shows one sink above ~25%
of growth that a refusal at one call removes, with a 3-run A/B showing no workaround or higher cost.

## Cost accepted
A plain Read starts `pre-tool`: 0.04 s against 0.10 s for the full gate. One more agent listed.
