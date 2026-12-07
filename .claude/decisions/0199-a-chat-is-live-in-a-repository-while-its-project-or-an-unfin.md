---
title: A chat is live in a repository while its project or an unfinished agent's tree is there
paths: plugin/lib/claude_bestpractice/sessions.py,plugin/lib/claude_bestpractice/hookio.py
date: 2026-12-07
---

## Decision
A record of repository X is live only while one of two holds (`sessions._of_another_repository`, last in `is_live`):
(a) the chat's project is in X: the `cwd` of Claude Code's registry entry (`<config>/sessions/*.json`) of the
record's own CLI where it holds the chat, else by the chat's id a running CLI's, else the newest `updatedAt`
(`_project`), compared by git common dir (`hookio.common_dir_of`), so a worktree outside the clone is X's;
(b) an agent of the chat whose `agent-*.meta.json` lacks `"finished": true` has its `worktreePath` in X and that
tree still exists. Where no entry names a project in a repository (no registry, no entry for the chat, a project
outside every repository, the record's own CLI running unlisted as a `claude -p` is), the record is judged as before.
A record not live is reaped like a dead one; `adopt` gives a chat acting in X again its baseline, instruction and
cards from the reap log. Its calls in X are gated by pre-tool exactly as before. No transcript is read.

## Why
07.12: a claude-bestpractice chat got fuddy's #1364 merge notice; one visit of its shell to fuddy (06.12) had
registered it there and its live CLI kept the record live. The founder: «что за привязка зачем она». A chat is a
session of its own repository. Four rounds of a transcript classifier (where the shell last was, what counts as an
act, REPL deliveries, compaction summaries) were reverted from 2.32.2 (release-discipline rule 6): every round
found another line shape. The registry `cwd` moves with EnterWorktree and never with `cd`: one hard signal.

## Checked
- Compaction: nothing here reads the transcript or a field compaction rewrites.
- Parallel sessions: `is_live` only reads; the reap is a sibling's session start, as for a dead record; the chat's
  next gated call in X under full re-adopts it with what it had.
- An older plugin in the same clone sees the record live as before; no stored field changed, no repair step.
- Windows: the registry there is the one 0192 reads; paths compare through `hostos.resolve` of common dirs.
- Lite and full alike: `is_live` reads no profile. Under lite pre-tool writes no record (0197), so no new one is
  made in another repository; one left from full is reaped at the next session start there: the reap is the repair.

## Accepted gap
An agent without its own tree (no `worktreePath`) started while the chat's shell was in X works in X, gated, but
not on X's board, and a sibling there may take its lease; only its transcript would say where it is.

## Rejected
- **Transcript reading** (0231 rounds 1-4): unbounded line shapes, a forgeable file, a fix on every fix.
- **A heartbeat timeout**: a chat quiet for hours in its own repository is that repository's.
