---
title: A reviewer's blocking verdict holds the pull request until a clean one, new code, or the founder's word
paths: plugin/lib/claude_bestpractice/mergecheck.py, plugin/lib/claude_bestpractice/pullrequest.py, plugin/lib/claude_bestpractice/subagents.py, plugin/bin/pr-opened, plugin/bin/subagent-brief, plugin/hooks/hooks.json, plugin/skills/founder-defaults/SKILL.md
date: 2026-11-30
---

## Decision
**The last `VERDICT: N blocking` an `independent-reviewer` returns is recorded against the diff it
was started on**: read off the Agent call's PostToolUse (`Agent|Task` in pr-opened's existing
matcher, still twelve entries), or from the transcript for one run in the background, whose reply
no hook sees. While the newest verdict on the diff that would merge is blocking,
`pullrequest.blockers` lists it: status, board and the merge gate say so. A clean verdict, new
code, or the founder's `+merge` after it was shown lets it go, as a review finding does (0052).
This revises 0120's rejection of reading a finished review: the start still routes the merge.

**What founder-defaults calls enforced is what a gate holds**; the planner before code, a failing
test first and LSP over grep are `[advisory]`. A first write to a risky path in a tree with no
tests frozen is told so once, refused nowhere.

## Why
> так же почини все новые issue что ба такого и рядом не было больше проблем в любом проекте

A session's status said "ready to merge" while the reviewer had returned 5, 3, 2 and 1 blocking
on the same branch (#426); the skill called delegation enforced while a payments module was
written with no planner and nothing said (#428, #434).

## Rejected
- **A SubagentStop entry.** A thirteenth hook entry; the call's own result carries the verdict.
- **Refusing a risky write without a planner.** Decision 0118 left delegation to the session; a
  refusal there walls the solo path the founder can choose.
- **Counting greps against LSP calls.** A gate on how a session searches is a persuasion layer.

## Cost accepted
A verdict line the reviewer leaves out is no verdict. A background review whose reply reaches the
transcript after the merge was judged is read at the next merge or Stop.
