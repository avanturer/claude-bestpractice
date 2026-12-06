---
title: An agent's brief carries no project rules and no git -C advice, and under lite the built-in Explore and Plan are not given the founder's words
paths: plugin/bin/subagent-brief,plugin/lib/claude_bestpractice/subagents.py
date: 2026-12-06
---

## Decision
`subagent-brief` hands no agent, of any kind and under either profile, the project-rules block
(`knowledge.subagent_brief`: the product's non-goals and the domain's entities), and its plain-git line
no longer names `git -C`. Under the lite profile (`config.profile(ctx) == "lite"`, Tier B
`profile.json`) the built-in Plan is not given the founder's words either (`subagents.plans`); the
built-in Explore has not been since v2.25.0 (a searcher, `subagents.searches`). Everything else in every brief is what it
was: the delegation line, the plain-git line, the short-reply line, the card, and the founder's words for
the implementer, the planner, the reviewer and general-purpose. `claude-bp-knowledge brief` still prints
the rules block. Narrows 0119: under lite the built-in Plan is the named exception.

## Why
Every agent but the built-in Explore and Plan inherits the project rules from Claude Code, and the
session that starts an Explore or a Plan has them (founder, 06.12: «остальные эти правила и так видят
сами ты уверен?», «Оставить как есть: Explore и Plan правил не получают»). Claude Code refuses an isolated
agent's `git -C` aimed at the shared checkout ("redirects git to the shared checkout via -C"): 164
refusals in 9 chats, 07.11-06.12.2026, 33 of them after v2.30.4 put `git -C` in the line. Lite is for
fast work through many small agents, and the founder's words were 2.14M of 4.30M brief characters over
1024 agent starts (founder: «3. думаю да»).

## Rejected
- **The rules block for Explore and Plan only**: the founder chose to leave them without it; the
  session that starts them holds the rules.
- **A git line that says when `git -C` is allowed**: advice an agent can get wrong, and every wrong
  reading is a refusal and a retry.
- **Dropping the founder's words for every agent under lite**: the makers and judges hold the work to
  them; lite keeps full's orchestration (founder decision 06.12).

## Cost accepted
A Plan started under lite plans without the founder's words; the session that started it has them and
says in the prompt what it needs. Nothing is stored, so nothing is repaired: the next agent started after
a profile switch gets the other profile's brief.
