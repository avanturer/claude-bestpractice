---
title: A Stop that proves nothing writes nothing, and a message opens no card
paths: plugin/bin/evidence-gate,plugin/bin/prompt-capture,plugin/lib/claude_bestpractice/evidence.py,plugin/lib/claude_bestpractice/delivery.py,plugin/lib/claude_bestpractice/plan.py,plugin/lib/claude_bestpractice/migrate.py
date: 2026-12-01
supersedes: 0027, 0031
---

## Decision
**A founder's message opens no card** (`plan.open_for`, `plan.withdraw_unplanned` and the
retitle deleted): a card appears at the first write, through `claim_for`, and at the finish
for files no card names (0144). **An unproven Stop writes nothing**: no «Finished without proof»
attempt, no `unverified.jsonl`, no `unverified-*` board item; the turn ends saying so in one
line. **`claude-bp-ship --pr` asks of tests only what `mergecheck.judge` asks**: a green on the
head's tree (`mergecheck.not_green_at`); a red record of the branch is not asked. **A report on the disk is
never read as a run** (`_verify_by_reading`, `artifact_globs`, the junit demand deleted): with
no runner and no command the finish is unverified, names `test_command` and refuses nothing; a
suite longer than the hook is unverified and records nothing, its green coming from the pre-push
hook or `claude-bp verify`. **Decision drafts are gone** (`drafts.py`, `claude-bp-decide`, the
inbox). Repair 0072 clears what they left, never a committed file: an attempt the gate filed
stays where a commit holds it, and `attempts.load_all` skips a body that starts «Finished
without proof.»; repairs 0008, 0010, 0039 and 0045 are deleted.
Supersedes 0027's opening and withdrawal, 0010's UNVERIFIED paragraph and 0031; narrows 0004.

## Why
> кардинально удалять можно

Each piece guarded a path nothing used: a card opened per message had to be withdrawn by a second
mechanism when no work followed; an unproven finish was filed three ways that no merge has read
since 0144; a report on the disk was proof any session could write; the drafts' inbox was read by
no one.

## Rejected
- **Keeping the UNVERIFIED record for `ship --pr` alone.** A pull request would ask what its merge
  no longer asks.
- **Reading a report only where no runner is found.** That is still a file in place of a run (0004).

## Cost accepted
A suite longer than the Stop hook ends every turn unverified and records nothing, so its pull
request and its merge wait for a green from the pre-push hook or `claude-bp verify`. A repository
with no suite is asked for nothing (`mergecheck._has_a_suite`). Committed unproven-finish attempts
stay in the founder's history, unread.
