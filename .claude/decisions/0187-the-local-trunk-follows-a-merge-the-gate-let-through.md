---
title: The local trunk follows a merge the gate let through
paths: plugin/lib/claude_bestpractice/worktree.py, plugin/lib/claude_bestpractice/pullrequest.py, plugin/bin/pr-opened
date: 2026-12-05
---

## Decision
**After a merge into the trunk the gate let through has run, the clone's trunk is brought level
with GitHub's** (`pullrequest.complete` -> `worktree.follow_the_trunk`, at pr-opened): one
`git fetch` of the trunk (4 s, SIGTERM past it), then a fast-forward: `git merge --ff-only
--no-overwrite-ignore` in the tree that has it out, else the ref alone (`update-ref <new> <old>`).
Never over a commit of its own, a change to a tracked file (staged or not), an untracked or ignored
file the trunk would write, or a tree another chat's live session stands in; each refusal is one
line to the chat that merged, saying it stays N commit(s) behind and why. A queued `--auto` merge
or a merge into another branch follows nothing; offline, it follows the trunk as last fetched.

**Revises 0061's rejected "Moving it from a session in another tree".** Its reason still decides:
another chat's session in the tree keeps it. The chat that merged is not that session, wherever its
own records stand. 0061's start-time levelling and its refusal to fetch at a start are unchanged.

## Why
> исправь все баги плагина и все что появятся при обновлении фуди пока все идельно не будет

Issue #500: a chat merged #60 to #76 overnight with `gh pr merge`, which fetches nothing, and
`complete` moved no ref. Local `main` stayed at 00:09 msk's commit; that chat never started again
in the main checkout, its record there refused every later start 0061's levelling, and each began
on code the trunk had replaced.

## Rejected
- **Baselines and the sweep reading origin's trunk.** They already do; the stale tree is what is read.
- **Fetching at a session start or on any other call.** 0061 and 0137 keep that rejection.
- **Merging, rebasing or resetting when a fast-forward is refused.** As 0061.
- **A `migrate._REPAIRS` step.** What lags is the founder's committed files, which no repair
  rewrites; the next merge, or 0061 at the next start in the main checkout, brings it level.

## Within the hook's time
pr-opened hands down a deadline (`pullrequest.follow_deadline`: its start plus hooks.json's 15 s,
less 2 s kept for what follows the follow). The fetch gets what is left of it, at most 4 s; a
fast-forward in a tree is started only with 8 s left (`worktree._FOLLOW_SECONDS`), and then gets
all of it, since one stopped part way leaves part of the new trunk over the old HEAD and the next
follow refused over those files. With less left the chat is told the merge was not started. The
ref alone, where no tree has the trunk out, is one atomic `update-ref` and moves whatever is left.

## Cost accepted
The main checkout's files change at a merge, not only at a start there. A merge that spent ten
seconds asking GitHub leaves too little for the fast-forward; the trunk then follows at the next
merge, or at a session start in the main checkout.
