---
title: The lead implements a dedicated outcome and delegates separate work from its selected base
paths: plugin/output-styles/orchestrator.md, plugin/skills/founder-defaults/SKILL.md, plugin/agents/*.md, plugin/bin/session-start, plugin/bin/subagent-brief, plugin/bin/worktree-create, plugin/lib/vibecode_bestway/worktree.py
supersedes: 0210
date: 2026-12-15
---

## Decision
Card 0332 changes ownership in 0210 for both hosts and profiles. In a dedicated chat
the lead owns one outcome in its isolated tree through planning, reproduction, diagnosis,
failing test, fixes, checks and commit. Keep follow-ups with that owner across modules.
Use one isolated implementer per result when coordinating other outcomes, protecting
unrelated work or required by the user or project. Split only separately verifiable and
deliverable results without write conflicts or a shared exclusive resource.

Agree on the exact base before edits. A linked parent already selected its commit,
including detached HEAD. Only the main checkout refreshes from the remote. Lite still
carries its snapshot. The lead integrates commits from concise evidence, runs the
project check once and verifies the user path. A fresh reviewer checks behaviour
changes even when the lead implemented them. Respect explicit solo requests and gates.

Keep the other rules of 0210, including planner triggers, cheap research, terse status
and event waits. Model, effort, permissions, isolation and mandatory checks stand.

## Why
A separate implementer repeated work in a single-outcome chat. Starting an agent
from a linked tree also replaced its pinned base with a newer remote commit and
forced a manual transfer. Both hosts reproduced that switch.

## Rejected
Routing by keywords or size misses whether the chat has other work to preserve.
Always using local HEAD would regress fresh starts from a lagging main checkout.

## Cost accepted
The lead carries implementation context. Measure total cost through independent
review and verification on matching tasks before claiming savings.
