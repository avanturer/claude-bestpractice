---
title: One implementer owns a result across modules and plans its technical work
paths: plugin/output-styles/orchestrator.md, plugin/skills/founder-defaults/SKILL.md, plugin/agents/*.md, plugin/bin/session-start, plugin/bin/subagent-brief
date: 2026-12-15
---

## Decision
Card 0330 supersedes the ownership and planner triggers in 0172, 0197 and 0198.
Both hosts and profiles use one implementer across modules for technical planning,
reproduction, diagnosis, tests, fixes and local verification. Split only if each result
can ship and be accepted independently, writes cannot conflict and there is no shared
exclusive resource. Use a planner only for explicitly requested independent planning or
project requirements for a separate spec or independent acceptance tests.

The lead defines acceptance, resolves decisions and checks integration. Answer progress
from known state and flag uncertainty. Batch reads and wait for events or required checks.
Refresh Git after changes and at integration, worktree lists on membership changes.
Check only relevant gaps, conflicts, stale facts or missed notices. Researchers flag
blockers and decision changes early, then give one concise sourced answer with limits.
Return clarifications to the author while context helps. Independent work starts fresh.

Claude Code applies the style directly. Codex gets it through SessionStart even outside
Git. Respect permissions and retain Git isolation in repositories. Without a test runner
use a permitted build or reproducible user check. Unavailable required checks stay
unverified. Independent review, merge gates and model settings stand.

## Why
One fix crossed planner and implementer branches with eleven files in common. A path
name says little about the need for independent planning. A hook test also reproduced
Codex losing all lead guidance outside Git on startup, resume and compaction.

## Rejected
Keyword routing and background polling would add mechanisms to a decision the lead
can make from the request and current evidence.

## Cost accepted
The owner may need more context for a cross-module change. Savings remain unmeasured.
