---
title: The output digest is gone: a long result reaches the model as Claude Code shows it
paths: plugin/hooks/bestpractice.ts, plugin/bin/claude-bp-mod, plugin/lib/claude_bestpractice/config.py, plugin/lib/claude_bestpractice/migrate.py
date: 2026-12-12
supersedes: 0048, 0196
---

## Decision
**No Bash result is rewritten.** The hooks module registers no Bash hook; `claude-bp-mod` answers
`digest` with `{}` (an older module that still asks leaves the call as it was); `digest.py` and
`outputs.py` are deleted. `compress_output` is a `config.RETIRED_KEYS` entry: a config.json that
sets it is read past in silence, and it is no longer a switch. Repair
`0086-drop-the-kept-outputs` removes `.claude/claude-bestpractice/out/` from every tree of a
clone (`migrate.drop_untracked`); `worktree.hide` no longer writes its exclude rule, and a clone's
existing line is left.

## Why
Measured over every transcript on the founder's machine, 12.12.2026: 157k Bash calls. Its target,
a test, build or install output of 6k-30k characters, never came: 0 of 132 direct runs of one
reached 6k. Its 8 firings were all outputs over Claude Code's own ~30k spill threshold, where it
swapped the harness's ~2.2k preview and file path for a ~2.15k excerpt and a path: net ~0 tokens.
Its firings on REPL script calls before decision 0196 broke scripts (59 notices in 13 chats). It
duplicated what Claude Code already does (product.md: never build beside what exists).

## Rejected
- **Keeping it for direct calls only**: what it fired on, Claude Code already cuts to a preview
  and a file; it saved nothing there.
- **Lowering `MIN_CHARS`**: a short output costs less to read than a process per call saves.
