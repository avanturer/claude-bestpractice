---
title: The plugin forces its Orchestrator output style on every project's main session
paths: plugin/output-styles/orchestrator.md
date: 2026-12-07
---

## Decision
**`plugin/output-styles/orchestrator.md` (name Orchestrator, `force-for-plugin: true`,
`keep-coding-instructions: true`) is the main session's output style in every project and both
profiles** (card 0232; revises decision 0189's rejected "start or per-turn delegate line" for this
mechanism only). It says the main session leads and integrates; a card only for the planner, which it runs on an
unknown-cause bug or a risky path, the implementer for whatever goes into a commit, the independent
reviewer after the merge, in the background: one round on the merged diff once a change alters
behaviour, so full's merge gate counts its verdict, again only after a blocking finding, a plan review
only when the founder asks and two rounds at most (amended 12.12, decision 0197), an agent for bulk reading (decision 0205), the web-researcher for the web; that a
brief names files relative to the root, as the planner and the implementer work in trees of their
own (ror2_mods 07-08.12: 9 of 9 briefs named the shared checkout, 20 isolation refusals). No manifest
entry: Claude Code finds `output-styles/` itself.

## Why
The founder, 07.12: the plugin must set the ЮKassa orchestration always and without exception.
A forced style is not a reminder (0189's line was ignored 6/6): its text is in the system prompt of
every request, it survives compaction, and subagents do not get it, so they spawn none of their own.
A/B 07.12, dovodchik card 0011: without it the main session wrote all the code (0 agents, 0 of 1);
with it 3 of 3 handed the code to the implementer or the planner and committed nothing of their own.

## Costs, accepted
- 4-6x the tokens of the solo run per task; under `-p` a background agent dies ~10 min after the turn.
- ~610 tokens (3.5 characters a token) a request, counted apart from `tools/check_budget.py`'s cap.

## The founder's decisions of 07.12
- No size exception: «нет код писать будет только опус»; the implementer stays opus/high. A one-line
  edit by a main session at ~450k context costs about what a fresh implementer does (≈$0.4 each; history: the window's ceiling is 400k since 3.4.0), and
  «что такое мелкие правки … может сессия начнет кучу файлов читать» has no line a session can see.
- No profile signal is needed («Зачем карточки вообще в lite?»): cards are the plugin's (pre-tool's
  `plan.claim_for` puts a write on one under full, nothing makes one under lite), so the main session
  makes one only for the planner, which writes its spec on it; else the task is in the brief.

## Rejected
- **A delegate line** (a reminder, ignored 6/6) and **a main thread without Write/Edit** (0189).
- **Lite without the style**: 0 agents in the last ror2_mods chat.
