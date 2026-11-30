---
title: Explore runs on Sonnet, each role compacts at its own ceiling, and the implementer runs its own suites
paths: plugin/hooks/bestpractice.ts,plugin/agents,plugin/bin/subagent-brief,plugin/skills/founder-defaults/SKILL.md
date: 2026-12-01
---

## Decision
**A built-in Explore spawn that names no model runs on Sonnet**, set by the hooks module's
`agent.spawn` (`EXPLORE_MODEL`), nested ones included; a model named on the call is kept, and the
founder's `subagent_min_model` floor still lifts it. An Explore the founder defined in
`.claude/agents` is left to its own definition's model: the event's `provider` is `engine` only
for the built-in (`project`/`user` for theirs, measured on 2.1.333), and its `model` is the call's
alone, so a model set there would replace the definition's. Plan, forks and other agents are
unchanged.
**Each role compacts at its own ceiling**: planner, implementer and independent-reviewer carry
`autoCompactWindow: 300000`, web-researcher `200000`, as integers (a role without one inherits the
session's 600,000). **The implementer runs the tests its files reach**; the session that integrates
runs the full check once, and the Stop gate runs its suite anyway. **Every agent's brief opens with
one unfenced line on when and to whom to delegate** (`DELEGATION`), inside `BRIEF_CHAR_BUDGET`.
`make check-fast` runs the hooks module's tests (`test-mod`).

## Why
Measured on two chats of this machine (prices from the Claude API's list): a payments chat spent
$283, 54% of it in 62 agents. Seven nested Explore ran on Opus, inheriting it from the
general-purpose agents that started them; `CLAUDE_CODE_SUBAGENT_MODEL` does not move a built-in
Explore (code.claude.com sub-agents docs, and measured). One implementer ran 714 turns up to 563k of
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
for on Opus by name still runs on Opus. General-purpose agents still run on the env's Opus.
