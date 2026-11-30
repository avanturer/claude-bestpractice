---
title: After a review came back, the next one reads what changed
paths: plugin/lib/claude_bestpractice/mergecheck.py,plugin/bin/subagent-brief,plugin/agents/independent-reviewer.md
date: 2026-12-01
---

## Decision
**A review's verdict keeps its findings** (credentials scrubbed, 2,500 characters). **A reviewer
starting after a review of the branch came back is briefed with that review's head, `git diff
<head> HEAD -- <the pull request's files>` and its findings, and reviews that** (`DELTA_REVIEW`). It
reads the whole diff again (`WHOLE_REVIEW`) when the delta passes 100 logic lines, reaches a risky
kind of place the reviewed diff did not, or a blocking verdict's findings were not kept. The gate
still counts a start on the diff as it stands; `+merge`, a rebase of the same diff and every
refusal are unchanged. The merge refusal names the reviewed head and how to ask for the delta, from
one place (`_how_to_review`). Revises decision 0120's whole reviewer for every new diff.

## Why
Six whole re-reviews of two pull requests in one chat (ledger card 0036): what forced them was what
the reviewer was told, not what the gate checked.

## Rejected
- **Resuming the earlier reviewer with SendMessage.** Measured: it fires SubagentStart again, but
  carries the whole first read, and its reply is never recorded as a verdict.
- **A chain of delta patch-ids.** A second record of the same fact.
- **Any risky path forcing a whole review.** Every fix to a file named like `sessions.py` would.

## Cost accepted
A delta reviewer sees the earlier review's findings, not its whole reading. Rows stored before this
have no findings; after a blocking one of those the next review is a whole one.
