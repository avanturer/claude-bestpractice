---
title: The main session reads four images a founder message and its tenth code file is refused once
paths: plugin/bin/pre-tool,plugin/bin/prompt-capture,plugin/lib/claude_bestpractice/ownwork.py
date: 2026-12-05
---

## Decision
**The main session is the integrator (0178): between two founder messages it reads at most
`look_budget` images (4) itself, and every `own_code_files`-th distinct code file it writes
itself (10, 20…) is refused once.** In `pre-tool`, for events with no `agent_id` and no
`agent_type`, counted in one Tier B file (`ownwork.FILE`) by harness session id. `prompt-capture`
opens a window at each message that is no harness block or delivery; one typed into a running turn
is read back from the transcript only when a call is about to be refused.
- **Images.** `Read` joins the PreToolUse matcher; the top of `pre-tool`, before its library
  loads, answers every subagent Read and every non-image Read (suffix in any case, or PNG/JPEG/GIF/
  WEBP bytes). The 5th image on is refused by `hookio.deny_tool`: a Read changes nothing, so the
  Stop gate owes it no answer.
- **Code files.** A code suffix in a git tree, not ignored, not under `.claude/` or `docs`, not
  `CHANGELOG*`, by Write/Edit/MultiEdit/NotebookEdit or a shell line's `bash_writes` targets;
  distinct paths. Exempt: a tree mid-merge/cherry-pick/revert/rebase, a file holding conflict
  markers, a message saying «сам» or «без агентов», `own_code_files 0`. The same call sent again
  goes, and so do the next nine. Last refusal before the merge lane: only allowed writes count.
- **Fails open**, though `pre-tool` blocks on failure: a broken count must not ban writes.
No repair: absent state counts from zero, both keys have defaults.

## Why
Four main sessions audited 05.12: the two that produced read 155 and 57 images (~54% of one's
context growth) and wrote 34 code files under one message; the integrators read at most one image
a message and never reached ten files (0 refusals in their 63 windows). A start line changed
nothing in 6/6 A/B runs; a refusal on the call itself was obeyed on the next call 6/6.

## Rejected
- **A start or per-turn line**: measured to change nothing, and always-on tokens.
- **Refusing every write past a budget**: integration and the founder's taste loop would pay.
- **An `if` on the handler**: one rule for a handler every tool of the entry shares; a new entry
  is over the budget of twelve; a glob misses `.PNG` and renamed screenshots.

## Cost accepted
A plain Read starts `pre-tool`: 0.04 s (bare interpreter 0.01, compiling the 3,400-line script 0.019,
the handover's import 0.011) against 0.10 s for the full gate. A refused write stops a Code Mode script there.
