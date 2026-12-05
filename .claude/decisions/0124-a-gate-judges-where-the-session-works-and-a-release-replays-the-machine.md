---
title: A gate judges where the session works, and a release is asked about every call this machine's sessions made
paths: plugin/bin/pre-tool, plugin/lib/claude_bestpractice/hookio.py, plugin/lib/claude_bestpractice/redact.py, plugin/lib/claude_bestpractice/gitpolicy.py, plugin/lib/claude_bestpractice/shellcmd.py, plugin/lib/claude_bestpractice/defects.py, plugin/bin/claude-bp-report, tools/replay.py, Makefile
date: 2026-11-29
---

## Decision
*Since card 0071 `check-fast` replays only where `pre-tool`, the library or the replay changed
from `origin/main` (`REPLAY_WHEN` in the Makefile); the release runs it whole. Since card 0185
`make replay` skips (`--once`) over gate sources and a trunk commit a replay already passed;
`make replay REPLAY_ONCE=` runs it whole. Each run judges both trees afresh, in parallel workers,
against the trunk commit read once at its start; no verdict is kept between runs.*

**A call is judged in a repository only where the session works**: the project it was started
in (`CLAUDE_PROJECT_DIR`), a tree under that or holding it, or one the plugin is in use in, with
its Tier A folder or a session start's `migrations.json`. A write naming the plugin's own state
is judged in its tree wherever it is. Another repository is somebody's files, as `/tmp` is.
This narrows decision 0045, where the first written path placed a call in any repository.

**`make check-fast` runs `tools/replay.py`**: every Bash line in the transcripts of the last 14
days, in every project on the machine, asked of `guarded_state_named` in the directory it ran
in, and every Write and Edit inside a repository asked of `redact.find`, by this tree and by
`origin/main`, each in its own process. A call refused here that the trunk let through fails
it, unless its id is in `tools/replay-accepted.json` with the reason. No transcripts, no failure.

**A false refusal's fix adds its input to `tests/test_ordinary_calls_are_not_refused.py`.**
**A report carries the refusal its words name**, among the session's last six (`refusals`).

## Why
> исправь все новые issue и пойми универсально что бы такого больше не было

> я хочу что бы такого в целом больше не возникало в любом новом и специфичном проекте

#417, #420–#423 came from five projects in one day, each a parser meeting a call nobody had
written a test for. Replayed over 14 days of this machine, `origin/main` refused 52 of 25,286
calls and this tree 11, each of the 11 read and kept: the drill (`tools/drill.py`) asks one
clone's lines from the main checkout, and #417 refused only from a linked tree.

## Rejected
- **Replaying the whole hook.** It writes: records, trees, a worktree in `~/Downloads` (#420).
- **Failing on every refusal.** The 11 shared with the trunk include true ones; `--all` lists them.
- **A replay in CI.** The calls are on the founder's machine and stay there.

## Cost accepted
A session that writes into a repository by absolute path, which no session started in and which
is not under its project, meets none of that repository's rules. The replay costs about 40
seconds of `check-fast`, and sees only the two parsers, not the trunk push or the worktree rule.
No repair: what #420 left (a worktree, a branch, records) is in repositories no session starts
in, where no repair runs; it is removed by hand where it is known.
