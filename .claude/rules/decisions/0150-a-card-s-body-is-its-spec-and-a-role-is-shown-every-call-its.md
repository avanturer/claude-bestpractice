---
title: A card's body is its spec, and a role is shown every call its definition names
paths: plugin/agents,plugin/bin/claude-bp-plan,plugin/bin/subagent-brief
date: 2026-11-30
---

## Decision
**The planner's spec lives only on the card**: written with `claude-bp-plan update <card> --note -`
from stdin (a quoted heredoc), read with `claude-bp-plan show <card>`, which every agent's brief
names. `add --body -` and `park --note -` read stdin too; empty stdin is refused before a write.
**A definition names only tools in its own tools line, and commands and flags whose `--help`
accepts them**; a role given LSP is shown the call by its input (`operation`, `filePath`, `line`,
`character`), callable directly or from a script, and reports the calls it made.
`tests/test_agent_definitions.py` holds every definition to that.

## Why
#447: nothing defined "the card's spec file", so one planner wrote `docs/specs/` and two sent a
14k spec as a shell argument, one three times. #446: 43 of 45 role runs were in Code Mode, where
nothing showed how to reach LSP and the founder's rule said to load it with a ToolSearch no
subagent has; none called it. Decision 0119 and `MAX_BODY_CHARS` already put the spec on the card.

## Rejected
- **A gate on `docs/specs/*`.** A filename cannot tell a spec from a curated document (0145).
- **Code Mode wording.** Decision 0116: one wording for both.

## Cost accepted
Whether a role uses LSP is still its own choice; its report says which calls it made.
