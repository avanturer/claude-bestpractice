---
title: The plugin puts no cap on what the main session reads or writes itself
paths: plugin/bin/pre-tool
date: 2026-12-06
---

## Decision
**The main session is the single writer and integrator (0178). The plugin does not limit how many
images it views, how many files it writes, which tools it has, or how long the reports it reads
are, and adds no line asking it to delegate.** It hands off what fills its context without needing
its judgement (search, bulk reading, card code, review, the web) because its briefs and agents say
so (0153), not because a gate refuses.

## Why
Audit of four finished main sessions (05.12; ЮKassa presentation and design, Fable, the
integrating chat): context growth came from everything at once — the session's own thinking and
scripts 15-34%, tool output 10-20%, subagent reports 2-28%, harness reminders ~12%, code it wrote
4-16%, the plugin's own text 1-2%. Images were 44% in one session and under 7% in three. All four
finished; compaction at 600k (0117) is the backstop. Converged practice (Anthropic, Cognition,
Cursor, Roo, Amp): writes single-threaded, reading handed off; nobody caps images.

## Rejected
- **An image budget (4 a founder message) with a Haiku looker** (PR #530, closed unmerged): it
  worked in a 3+3 A/B (images 26-30 → 4, cost unchanged, no workaround) but removes 5% of growth
  across the four sessions, 1% of cost, for a hook on every Read and the last always-on tokens.
- **A refuse-once at the 10th code file**: the A/B session wrote through Bash or re-sent the write.
- **A start or per-turn "delegate" line for the main session**: ignored in 6/6 runs.
- **A main thread without Write/Edit** (`--agent`): it writes through Bash; hand-offs cost 2.6-5.9x.
- **Capping subagent reports**: they are what the integrator reads.
- **Trimming the plugin's own text**: 1-2% of growth.

## Reopen only if
A finished session shows one sink above ~25% of its growth that a refusal at one call removes,
and that sink recurs across sessions, and a 3-run A/B shows no workaround and no higher cost.
