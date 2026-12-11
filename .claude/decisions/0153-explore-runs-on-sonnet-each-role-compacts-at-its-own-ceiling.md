---
title: Explore runs on Sonnet, each role compacts at its own ceiling, and the implementer runs its own suites
paths: plugin/hooks/bestpractice.ts,plugin/agents,plugin/bin/subagent-brief,plugin/skills/founder-defaults/SKILL.md
date: 2026-12-01
---

## Decision
**A built-in Explore or general-purpose spawn that names no model runs on Sonnet** (general-purpose
since v2.29.0), set by the hooks module's `agent.spawn` (`ON_SONNET`), nested ones included; a model named on the call is kept, and the
founder's `subagent_min_model` floor still lifts it. Their own `.claude/agents` Explore keeps its
definition's model (`provider` is `engine` only for the built-in, 2.1.333). Others unchanged.
**Each role compacts at its own ceiling**: planner, implementer and independent-reviewer carry
`autoCompactWindow: 300000`, web-researcher too since v3.4.0 (was `200000`: 19 researcher compactions at 151–201k, 11 after
the research was done, 27 citations vs 41 uncompacted, n.s.), as integers (a role
without one inherits the session's 400,000). **The implementer runs the tests its files reach**; the session that integrates
runs the full check once, and the Stop gate runs its suite anyway. **Every agent's brief opens with
one unfenced line on when and to whom to delegate** (`DELEGATION`), inside `BRIEF_CHAR_BUDGET`.
`make check-fast` runs the hooks module's tests (`test-mod`).

## Why
Measured on two chats of this machine (prices from the Claude API's list): a payments chat spent
$283, 54% of it in 62 agents. Seven nested Explore ran on Opus, inheriting it from the
general-purpose agents that started them. `CLAUDE_CODE_SUBAGENT_MODEL` decides an unnamed general-purpose
agent (re-measured 02.12, card 0114), not Explore or Plan, which keep the parent's model (sub-agents
docs); since 2.1.251 a model the call names outranks it, so the hook's `sonnet` holds for both. One implementer ran 714 turns up to 563k of
context, about 14% of all agent spend, under the session's 600k ceiling. A subagent's cache lives five
minutes, and a 6-minute full suite in each of seven implementers gave the same answer seven times.
The skill already said all of this; nested agents never read it. Measured live on 2.1.333: the
module's model reaches a nested Explore; `autoCompactWindow` in a definition compacts it there
(Sonnet kept working through three compactions, Haiku stopped in four of five, so no Haiku role);
the brief reaches agents three deep.

## Rejected
- **A user-level `Explore.md`.** Works, but loads every CLAUDE.md unless `omitClaudeMd`, and is a
  file in the founder's home this plugin would have to own, record and roll back.
- **A line telling a turn it already spawned readers.** Seven Explore calls leave in one response;
  a PreToolUse line arrives after the batch is decided.
- **Haiku for Explore.** Explore did doc and dead-code audits that need judgement; Sonnet halves
  the price and keeps it.
- **Cutting the planner to `high` or the role chain.** It is what keeps tests from being bent.

## Cost accepted
A compacted role loses detail of what it read and may read it again. An Explore the session asks
for on Opus by name still runs on Opus, and so does a general-purpose.
