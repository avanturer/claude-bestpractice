---
title: What a gate reads is read in one pass under one budget
paths: plugin/lib/claude_bestpractice/shellcmd.py,plugin/lib/claude_bestpractice/vouch.py,plugin/lib/claude_bestpractice/sqlscan.py,plugin/lib/claude_bestpractice/search.py,plugin/lib/claude_bestpractice/hookio.py,plugin/bin/pre-tool,plugin/lib/claude_bestpractice/rulescope.py
date: 2026-11-30
---

## Decision
**Every reader of a session's or a repository's text is a loop over an explicit stack, or a
recursion bounded by a named constant**, and nesting shares one budget per input:
`shellcmd.MAX_DEPTH` (16) for a shell line's nesting, `shellcmd.MOST_WRAPPERS` (8) for programs
that run programs (`uv run`, `poetry run`, a gh alias). `${…}`, `$((…))`, quotes and heredoc
expansions are read by `_Reader` at the depth they stand at; nothing starts a fresh reader, so a
line is read once. Past a bound the input is unreadable (`complete=False`, decision 0139): vouching
approves nothing, the merge gate refuses a merge it cannot read, and the state gate takes a guarded
file spelled anywhere on such a line as written. `except RecursionError` stands only around stdlib
readers with no depth setting (`ast`, `json`, where `read_event` turns it into `HookInputError`).
**One helper names a program** (`shellcmd.program_name`: either separator, `.exe`).
`tests/test_unreadable_input_is_bounded.py` sweeps the code for a recursion not listed with its bound.

## Why
#437: a reviewer's probe crashed `pre-tool` with `RecursionError`. The engine it hit was gone,
but helpers that restarted the reader at depth 1 reset the bound and re-read each level:
`${a:-$(…)}` 150 deep crashed the gate, 20 deep took 14 s of a 15 s hook, `$((…$(…)))` 16 deep
37 s. A self-calling gh alias, `uv run`×600, a 1,500-term SQL concatenation, a 3,000-deep search
query and a 1,100-group rule glob each crashed or hung, three of them in readers judged bounded.

## Rejected
- **Catching `RecursionError` where it surfaced.** It masked the exponential time and still let
  the hook time out; `hidden` did exactly that.
- **Raising the interpreter's limit.** Deeper input crashes later and slower.

## Cost accepted
A real line nested past 16 levels is read as unreadable; the replay of 14 days found none.
Readers that re-parse nested lines cost depth × length (about 0.4 s for 7 levels of 150 KB).
