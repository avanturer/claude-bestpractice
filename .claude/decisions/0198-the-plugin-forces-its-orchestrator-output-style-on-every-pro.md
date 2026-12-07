---
title: The plugin forces its Orchestrator output style on every project's main session
paths: plugin/output-styles/orchestrator.md
date: 2026-12-07
---

## Decision
**`plugin/output-styles/orchestrator.md` (name Orchestrator, `force-for-plugin: true`,
`keep-coding-instructions: true`) is the main session's output style in every project and both
profiles** (card 0232; revises decision 0189's rejected "start or per-turn delegate line" for this
mechanism only). It says the main session leads and integrates; a card first, the planner on an
unknown-cause bug or a risky path, the implementer for whatever goes into a commit, the independent
reviewer where the merge gate asks, `Explore` for searches, the web-researcher for the web. No
manifest entry: Claude Code finds `output-styles/` itself.

## Why
The founder, 07.12: the plugin must set the ЮKassa orchestration always and without exception.
A forced style is not a reminder (0189's line was ignored 6/6): its text is in the system prompt of
every request, it survives compaction, and subagents do not get it, so they spawn none of their own.
A/B 07.12, dovodchik card 0011: without it the main session wrote all the code (0 agents, 0 of 1);
with it 3 of 3 handed the code to the implementer or the planner and committed nothing of their own.

## Costs, accepted
- 4-6x the tokens of the solo run per task; under headless `-p` a background agent is killed ~10 min
  after the main turn ends.
- ~580 tokens (3.5 characters a token) a request, counted apart from `tools/check_budget.py`'s cap.

## The founder's decisions of 07.12
- No size exception: «нет код писать будет только опус»; the implementer stays opus/high. A one-line
  edit by a main session at ~450k context costs about what a fresh implementer does (≈$0.4 each), and
  «что такое мелкие правки … может сессия начнет кучу файлов читать» has no line a session can see.
- No card where the plugin has not set the repository up (no `[claude-bestpractice — automated` block
  in context), and under lite («Зачем карточки вообще в lite?») none unless the planner writes its
  spec on one; the implementer then gets the task in its brief. The start names no profile, so the
  style points at `claude-bp profile`.

## Rejected
- **A delegate line** (a reminder, ignored 6/6) and **a main thread without Write/Edit** (0189).
- **Lite without the style**: 0 agents in the last ror2_mods chat.
