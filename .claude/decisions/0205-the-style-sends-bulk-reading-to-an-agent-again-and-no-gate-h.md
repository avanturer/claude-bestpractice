---
title: The style sends bulk reading to an agent again, and no gate holds the main session to it
paths: plugin/output-styles/orchestrator.md, tools/reading.py
date: 2026-12-12
---

## Decision
**The Orchestrator style says: many files, a log, a transcript or an archive go to an agent, only its
conclusion back.** It names no agent type. The session itself writes what no commit carries
(scratchpad, cards), ML experiments whose next edit waits on the last run, and a merge's conflicts.
No mechanism is added. `tools/reading.py` counts what main sessions read themselves.

## Why
836b00d (11.12) deleted the sentence "a search whose path is unknown, many files, logs or archives:
`Explore`" as ignored, on a count of the name: 12 Explore spawns against 124 general-purpose. That
was a mistake: 114 of those 124 only read, so reading was delegated and only the name was not used.
Chat a9c3a8e2, split at the reload that took the sentence away (12.12 04:10:07 Moscow, to 11:00): with
it 483 calls, 206 reading tokens a call, one result over 5,000; without it 85 calls, 1,542 a call, six
over 5,000, all six from one incident at 10:35 (93,500 tokens). The 64 calls before that incident
averaged 412, none over 5,000. This is one incident in one chat: it proves no cause.
All main sessions, 07.12 05:23 - 12.12 11:00 Moscow: 1,636 calls, 500 tokens a call, 13 results
over 10,000 tokens.

## Rejected
- **A reading gate** (withhold large results past 25,000 tokens since the last agent): one incident,
  and the threshold was fitted to it (4 of the 5 fires in the replay).
- **A cap on each result**: the session slices its reading under it.
- **A write gate**: the main session wrote 0 committed code lines in full (agents 7,005), 167 in lite
  (agents 14,110), and 9 of its 11 fires in the replay were merge conflicts.

## Reopen only if
With the sentence in place, `tools/reading.py` shows large self-reads again in separate chats.
