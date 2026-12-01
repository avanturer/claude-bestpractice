---
title: After a review came back, the next one reads what changed
paths: plugin/lib/claude_bestpractice/mergecheck.py,plugin/bin/subagent-brief,plugin/agents/independent-reviewer.md
date: 2026-12-01
---

## Decision
**A review's verdict keeps its findings** (credentials scrubbed, up to `FINDINGS_CHARS`, 5,000: a
whole ~600-word reply; one past it is kept cut and its row says so). **A reviewer starting after a
review of the branch came back is briefed with that review's head, a command that lists the pull
request's files at either head itself and diffs them from that head to HEAD, and its findings, and
reviews that** (`DELTA_REVIEW`). The section has a fixed cap, `REVIEW_BRIEF_CHARS` (3,000), added
to the brief's room: the brief's other 7,000 and it make the 10,000 Claude Code keeps of one hook's
context; findings past the room are written whole to `reviews/<branch>.findings.md`, which the
brief names. It reads the whole diff again (`WHOLE_REVIEW`) when the delta passes 100 logic lines,
reaches a risky kind of place the reviewed diff did not, or a blocking verdict's findings were not
kept whole (`_findings_lost`, the one test for the refusal and the brief). The gate
still counts a start on the diff as it stands; `+merge`, a rebase of the same diff and every
refusal are unchanged. The merge refusal names the reviewed head and how to ask for the delta, from
one place (`_how_to_review`). Revises decision 0120's whole reviewer for every new diff.

## Why
Six whole re-reviews of two pull requests in one chat (ledger card 0036): what forced them was what
the reviewer was told, not what the gate checked.

Found reviewing 2.27.0: findings cut at 2,500 characters unsaid lost a third blocking finding
while the delta reviewer was told the rest was read; a file list in the brief filled it past ~120
files and pushed out the founder's newest words, and the fence cut the list.

## Rejected
- **Findings or the file list inline at any size.** The hook's context ends at 10,000 characters.
- **Resuming the earlier reviewer with SendMessage.** Measured: it fires SubagentStart again, but
  carries the whole first read, and its reply is never recorded as a verdict.
- **A chain of delta patch-ids.** A second record of the same fact.
- **Any risky path forcing a whole review.** Every fix to a file named like `sessions.py` would.

## Cost accepted
A delta reviewer sees the earlier review's findings, not its whole reading. Rows stored before this
have no findings; after a blocking one of those the next review is a whole one.
