---
title: A script's calls meet every hook a direct call meets, and nothing here is built for scripts
paths: plugin/hooks/hooks.json, plugin/bin/pre-tool, plugin/bin/pr-opened, plugin/hooks/vibecode-bestway.ts, tools/capture_payloads.py
date: 2026-11-28
---

## Decision
**A call a Code Mode script makes is the same call to this plugin as one the model makes
directly**: one `hooks.json`, one hooks module, one set of rules and refusals, read the same way.
On Claude Code 2.1.332 every event this plugin hooks reaches a script's calls, so what decision
0103 listed as missed inside a script until measured is not missed. This revises 0103's cost.

**Nothing is added for Code Mode.** No `REPL` in a matcher, no reading of a script's result or of
the transcript to catch its calls up, no branch on the `repl_` id Claude Code gives them. If a
later Claude Code stops sending a script's calls to a hook, `make payloads-code-mode` finds it,
and the answer is the same gate on whatever event still carries the call, not a second path.

## Why
> я так же очу что бы ты понял что мы не должны плодить разный функционал плагина правила и тд
> для code mode и для обычного чата все одинаково было, но и что бы code mode не ломали

Measured live on 2.1.332 in Code Mode with 2.23.1 loaded, each call made from inside a script:
PreToolUse ran once per call, under an id `repl_…`; `TaskStop`'s PostToolUse ran, and
`pr-opened` wrote the stopped agent's roster; `WebSearch` came back from Parallel through the
module's `tool.call`; `ListAgents` carried the roster; a spawn naming haiku ran on sonnet through
`agent.spawn`; a passing unittest run of 8,224 characters reached the script as its 1,815-character
digest. The binary tells a script's ids apart (`repl_`, `toolu_cc_`) for permission dialogs and
telemetry only.

## Rejected
- **Catching a script's calls up from `REPL`'s PostToolUse or the transcript.** A second path for
  what the events already carry, and its first run would replay dialog answers given before it.
- **Rules, advice or refusals worded for Code Mode.** The same calls meet the same gates; a second
  wording drifts from the first.

## Cost accepted
A Claude Code that changes this is found only when `make payloads-code-mode` is run after an
upgrade, in the founder's terminal: Code Mode starts in no `-p` the suite could drive.
