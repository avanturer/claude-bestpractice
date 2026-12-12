---
title: A role runs as its definition says, a writer runs on Opus, and a reader never at max
paths: plugin/agents/planner.md, plugin/agents/implementer.md, plugin/agents/independent-reviewer.md, plugin/agents/web-researcher.md, plugin/lib/claude_bestpractice/subagents.py, plugin/bin/pre-tool, plugin/skills/founder-defaults/SKILL.md
date: 2026-11-29
---

## Decision
**The plugin ships its roles as agent definitions that pin model and effort**: `planner` (Opus,
xhigh: spec, criteria and failing acceptance tests before code), `implementer` (Opus, high: the
code those tests ask for), `independent-reviewer` (Opus, high, read-only: one round on the merged
diff against the founder's words, its security and data lens on risky paths; the tests or a plan only
when the founder asks, amended 12.12 by 0197) and `web-researcher` (Sonnet, high). Code search is the session's own, through LSP and
Code Mode: no role for it.

**A spawn is refused when its call names a model or effort other than its role's** (a definition
that pins `effort:` is a role), **when it asks `max` of an agent that writes no file**, and **when
it names Haiku or Sonnet for an agent that can write**: a built-in other than Explore, Plan and
claude-code-guide, or a definition listing a writing tool or none. A definition that pins a
smaller model stands (decision 0051). A fork is not judged (0068). Effort is not demanded on
every call: `CLAUDE_CODE_SUBAGENT_EFFORT` (decision 0117) gives an agent with none high.

## Why
> поиск в репозитории у меня стоит LSP и я очень часто пользуюсь code mode уже на постоянке

> мне важно что бы все в fuddy по моим критериям токенов, качества было и не упало точно а
> стало все только лучше везде

Five rounds of independent review of the plan, against real-work measurements: Sonnet 5.5
special-cased tests on 21.7% of impossible tasks against Opus 5.5's 2.8%, and passed a first
review on 13% of pull requests against 33%; at the efforts where it catches up it costs as much.
Opus at high scored 94% of the maximum on a team's own tasks against 98% at xhigh, for 1.4 and
3.4 times medium's cost. A reviewer on Sonnet twice missed a bug that had already failed in
production. Agents in fuddy started at 87k tokens of context, the rules of every topic loaded.

## Rejected
- **Demanding `effort` on every call.** The settings fallback already names one; a field on
  every call and dozens of tests rewritten, for nothing it does not give.
- **Rewriting the call with `updatedInput`.** Auto mode then runs no script (decision 0103).
- **A Haiku agent to locate code.** A spawn costs more than the LSP lookup it would replace.
- **Separate test-checker and security-reviewer agents.** About 45 always-on tokens each; the
  reviewer with a lens in its brief is the same check.

## Cost accepted
A built-in agent sent to the web on Sonnet with every tool is refused once, naming the
researcher. A role's call that spells its pinned values passes, a model read by its family as
`spend.model_family` reads ids (`claude-opus-5-5[1m]` is Opus); any other value is refused.
