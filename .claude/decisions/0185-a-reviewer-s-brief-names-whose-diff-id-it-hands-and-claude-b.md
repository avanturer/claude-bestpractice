---
title: A reviewer's brief names whose diff id it hands, and claude-bp diff-id makes the id it prints count
paths: plugin/lib/claude_bestpractice/mergecheck.py,plugin/bin/claude-bp,plugin/agents/independent-reviewer.md,plugin/bin/subagent-brief
date: 2026-12-05
---

## Decision
**The line that hands a reviewer its diff id names the tree it is of** (its absolute path) and says
that a reviewer sent to read another tree runs `claude-bp diff-id` there and ends with the id it
prints; the definition's Output says the same. **`claude-bp diff-id` records the diff it prints**
(`mergecheck.note_the_diff`, the one writer of `STARTED`: branch, head, no agent), so a verdict
naming it is filed under that tree's branch, heard in the foreground or off the transcript. A start
is still no review, and a commit range or sha still names no diff. Extends 0161 ("only a verdict
naming a diff a brief handed out counts": or the id `claude-bp diff-id` printed); keeps 0178 (the
reviewer is started in the session's tree). No repair: no state changes shape; a `STARTED` row with
no agents was read before this.

## Why
> исправь все баги плагина и все что появятся при обновлении фуди пока все идельно не будет

#495: six reviewers started in the session's tree s2 were sent to read other trees. SubagentStart
is handed no prompt (0015), so each brief measured s2 and said "The current diff of this tree"; three
named s2's id and held its pull request with findings about other packages. `claude-bp diff-id` in
the tree read printed an id no brief had recorded, so naming it counted for nothing.

## Rejected
- **Reading the reviewer's prompt at SubagentStart**: the payload has none, and the transcript gets
  the prompt written after the hook.
- **Counting a commit range or sha**: it names no diff the merge takes (0161, card 0137).
- **Starting the reviewer in the tree it reads**: 0178 keeps it in the session's tree.
