---
title: The digest leaves whole a Bash output a REPL script made
paths: plugin/hooks/vibecode-bestway.ts
date: 2026-12-06
---

## Decision
*Superseded by decision 0203: the digest is gone for every Bash call, a script's or the model's.*

**A Bash call whose `tool_use_id` starts with `repl_` goes past the digest untouched**: the hooks
module hands it straight to Claude Code, its output comes back to the script exactly as printed, and
a saved output keeps `persistedOutputPath` and `persistedOutputSize` (card 0227). This revises
decision 0116 for the digest only: every other hook still meets a script's calls as it meets direct
ones. A call the model makes itself (`toolu_`) is digested as before (decision 0048). `toolu_cc_`,
which Claude Code's own predicate also counts as a script's, was never seen and stays digested. No
repair: nothing is kept on disk.

## Why
> что бы code mode не ломали

A script reads a Bash output as data (`.text()`, `.json()`), and what it reads costs the model no
context: the script decides what it returns. A digest in its place broke a script's JSON parse in
you_kassa on 04.12 at 20:03 мск; 59 digest notices reached scripts in 13 chats (review of 06.12); on
06.12 at 21:52 мск a planner's script parsing a probe log got "[claude-bestpractice digest: 74
lines, 31,746 characters ...]" instead of the records. Probe of 06.12 on Claude Code 2.1.337: a
script's Bash call reaches `tool.call` with `tool_use_id` "repl_<uuid>"; in the transcripts of
02-06.12, 8,857 of 8,857 script calls were `repl_` and every direct call `toolu_`.

## Rejected
- **Guessing from the command text** (`.json()`, `| jq`): not a hard signal.
- **Keeping 0116's "no branch on the repl_ id" for the digest**: 0116 recorded a script getting a
  digest as working; the incidents above show it breaks scripts.
- **Counting `toolu_cc_` too**: never seen in a transcript; no incident to fix.
