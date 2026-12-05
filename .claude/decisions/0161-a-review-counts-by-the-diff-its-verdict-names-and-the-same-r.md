---
title: A review counts by the diff its verdict names, and the same reviewer is continued
paths: plugin/lib/claude_bestpractice/mergecheck.py,plugin/lib/claude_bestpractice/subagents.py,plugin/agents/independent-reviewer.md,plugin/bin/subagent-brief,plugin/bin/pr-opened
date: 2026-12-01
---

## Decision
**A reviewer's brief names the current diff** (`patch_of`, first eight characters), and its verdict
ends `VERDICT: N blocking on <id>` only where it read that diff; a plan or design review names
none. **The merge counts a clean verdict only with the id of the diff it takes** (a rebase keeps
it). A blocking verdict holds while it is the newest about that diff or a commit it takes or that
takes it: a fix is new code until a verdict names it, or the founder's `+merge`. A verdict with no
id counts for nothing. A start is no review: 0120's "the start is the fact" goes. `STARTED` is kept
by diff (branch, head, the reviewers' ids); a verdict is filed under the branch of the diff it
names, wherever heard, by agent and diff. **A notification counts by the reviewer's id** as well as
the call's: continued with SendMessage it comes under that call's id. **The next round goes to the
same reviewer, continued**; a new one only where it is gone. Revises 0120 ("Rejected: waiting at
merge for a finished review"), 0125 (new code no longer clears a blocking verdict) and 0154
("Rejected: resuming the earlier reviewer"). No repair: what the old shape kept is read as it
stands and harms nothing; rows kept before name no diff. **Revised by card 0208** (also of 0125): a
blocking verdict stops holding once a clean one naming its diff is heard after it, on its commit or
one that takes it, and on the merging head or one the merge takes (`mergecheck._releases`); what
came after is still asked for on the full path.

## Why
A plan review in #461's tree blocked #461, a clean one would have passed as a code review, and
25 of 29 replies after a SendMessage were never recorded. The founder's process (A2): the first
review is fresh, every later round the same reviewer, reading only what changed.

## Rejected
- **Attribution by the branch a reviewer started in.** A plan reviewer starts there too.
- **A new reviewer for every round (0154).** It reads the whole diff again; the continued one holds
  its findings.

## Cost accepted
A clean review of a branch reviewed before this asks one more round of its reviewer. A blocking
verdict, then a rebase that also changes the code, is no longer about the diff and holds nothing.
