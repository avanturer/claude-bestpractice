---
title: A seeded .env is the plugin's by the hash it wrote, and a never-prompted background session is known by its structure
paths: plugin/lib/claude_bestpractice/worktree.py,plugin/lib/claude_bestpractice/background.py,plugin/lib/claude_bestpractice/rulescope.py
date: 2026-12-06
---

## Decision
When `furnish` seeds a tree's `.env`, the sha256 of that file's text read back (utf-8,
surrogateescape, universal newlines: what `_read` sees) goes into the tree's own Tier B record as
`seeded_env_sha256`; at removal a `.env` with that hash is the plugin's own, beside today's rule
(equal to what the main checkout's `.env` would seed now). A record without the key, a tree seeded
before 2.32.0 or copied by hand, is judged by today's rule alone.

A background session counts as never prompted by its structure, not by its `needs` sentence:
state `working`, `firstTerminalAt` and `output` null, no `tokens`, no `linkScanPath`, no
`linkScanOffset`, and, checked only after the two-hour grace, no `<sessionId>.jsonl` under
`<config dir>/projects/` (`rulescope.kept_transcript`, a stat, never opened). A job with no
string sessionId or cwd is not taken.

Replaces 0190's "Cost accepted" sentence that the rule reads the needs text "send a prompt to
start"; the rest of 0190 stands (not `supersedes:`, which would retire all of it).

## Why
dovodchik, 05.12 16:40 мск: an edit to the main `.env` made six seeded, untouched agent trees
keep '.env' in `lost_with` for good (three merged), because the "could have written" set is rebuilt
from the main `.env` as it is now. fuddy, 05.12 11:38 мск: two never-prompted sessions were taken
only while Claude Code 2.1.337 worded `needs` exactly so; any rewording leaves them listed (#532).
Both answers are hard signals: a hash equality, a file's existence, state fields.

## Rejected
- Hashing raw bytes or the body before the write: Windows writes CRLF in text mode, so it never
  matches the file read back (a reference implementation failed the CRLF test this way).
- Letting trees seeded before 2.32.0 go too: nothing to compare against but today's main `.env`;
  an mtime comparison is a heuristic. No repair: no hard signal gives an old tree a hash.
- Reading the transcript, or `claude agents --json`: a start's budget (0182, card 0158); a file's
  existence is enough, and a kept transcript means a turn, so the session stays.
- Matching other `needs` sentences: the same failure with the next wording.

## Cost accepted
A Tier B reset (0168) drops the hashes; those trees then stay, as before. If Claude Code stops
keeping transcripts and renames its token and transcript fields, a prompted session could read as
never prompted; `claude rm` still keeps unpushed work and the conversation.

## Reopen only if
Claude Code states in state.json whether a session ever got a prompt.
