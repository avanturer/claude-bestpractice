---
title: The empty-Poll guard waits while a script the session started this turn still runs
paths: plugin/hooks/vibecode-bestway.ts
date: 2026-12-06
---

## Decision
**A Poll right after an empty Poll is refused only when no script the loop started in this turn is
still running** (card 0226; revises decision 0171). The hooks module keeps, per loop (`loopOf`), the
script numbers `REPL` answered as dispatched (`result.asyncDispatched === true` with
`result.evalId`, or the text `(dispatched #N)`). A script is over at a `repl-eval` event for its
number with status `settled` or `lost` (`late` is output after the end), read from Poll's answer
(only events whose nonce Poll's first line names) and from the message Claude Code queues when a
script ends (`session.append`, door `queue`), which is applied to the main loop. A new turn of the
loop forgets its scripts. The refusal now says only what the guard checked: the last Poll delivered
nothing and no script this session started in this turn is still running. Everything else of 0171
stays: subagents' Polls are never refused, any other call between two Polls lets the second through,
loops are apart, a failed Poll is not remembered as empty, the refusal comes once in a row. No
repair: nothing is kept on disk.

## Why
Transcripts of 02.12 21:33 - 06.12 мск, 84 main-session transcripts: 94 refusals, every one after an
exactly empty direct Poll. In 82 of them a script of the session was still running, and 77 of those
scripts ended in the same turn. The Poll after the refusal delivered events in 54 of 94, so the old
text "This Poll would return empty again" was false at least 54 times (you_kassa 67, this
repository 27, fuddy 0). Probe of 06.12 on Claude Code 2.1.337 in a live Code Mode session: REPL's
record carries `asyncDispatched` and `evalId`; Poll's text carries the delivered events; every
script end, mid-turn ones no Poll delivers included, reaches the module as a `session.append` with
door `queue`. Statuses of repl-eval events 02-06.12: settled 31,760, late 821, lost 6.

## Rejected
- **A timeout or a count of Polls**: not a hard signal; the end of a script is one.
- **Reading transcripts or command text**: a second path for what the events already carry.
- **Tracking background Bash tasks, agent results or held founder messages**: none showed as a
  cause; agent results and held messages arrive only after the turn, as the refusal says.

## Cost accepted
While a founder message is held, Poll answers empty at once even with a script running (you_kassa
21bfd63d, 05.12 14:24 мск); such Polls now go through until the script ends, so a chain of empty
Polls can recur while a script runs (one chain of 23 in 30 days, cbf4625e). An event-shaped line a
script prints inside a queue message could end its tracking early: the cost is one refusal, as
before this change.
