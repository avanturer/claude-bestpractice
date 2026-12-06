---
title: A merged tree in the worktree home that nobody is in goes on its own, its own ignored files salvaged first
paths: plugin/lib/claude_bestpractice/worktree.py,plugin/bin/session-start,plugin/lib/claude_bestpractice/board.py
date: 2026-12-06
---

## Decision
**At most once an hour per clone, a session start sets off a process it does not wait for that puts
finished trees away** (`worktree.put_away_soon` -> `put_away_merged`). A tree goes when
`needs_a_decision` names it, it lies under `.claude/worktrees/` and stands on a branch whose work is in
the trunk, and either its removal loses nothing, or the sweep keeps it only for ignored files no other
tree has that total at most 200 MB, none named as a `.env` is and none holding what `redact.find`
flags. Those move first to `<git common dir>/claude-bestpractice/salvage/<tree>-<YYYYMMDD-HHMM>/`,
over nothing. The removal is `claude-bp sweep`'s: no `--force`, its branch only on proof. The run
first deletes entries past 30 days; `claude-bp status` names the folder, its size and entries, as
best-effort. `remove_finished_trees: false` turns it off. Revises 0039's and 0054's rejected
"moving/removing at session start" and 0019's "another tool's tree is never removed" for these trees
in the home only; 0182 stands: no tree is read in the start's own process.

## Why
#534: fuddy's test-card-probe-plan, squash-merged in PR #1358, stood for its CI logs until somebody ran
`sweep --salvage` by hand; bp-2300 counted 13 such trees. "the tree goes without anyone having to
ask." A merged tree that loses nothing goes too (main session, doubt D3): taking the tree that holds
unique data on its own while the safer one waits for a sweep had it backwards.

## Rejected
- **In the start's own process**: 0182 measured 640 git commands a start over 50 trees, 75% of it.
- **At every start**: three to eight sessions would each scan every tree.
- **Any tree git lists**: a tree made by hand outside `.claude/worktrees/` is the founder's (0019).
- **No cap**: hundreds of MB of unique ignored data is likelier a dataset, and across filesystems a move copies.
- **Deleting the files instead**: by definition nothing else has them (0039).
- **A folder inside the main checkout**: a removal or a commit takes it.
- **Keeping entries forever**: the folder grows where nobody looks.
- **Moving a `.env` or a file holding a credential** (adversarial review, 06.12): a secret would sit
  where no tree's rules reach, unasked. Such a tree waits for `sweep --salvage <dir>`.

## Cost accepted
A wait of two quiet hours, up to an hour, then a start. Salvage goes after 30 days, said only by
`claude-bp status`; Tier B can be reset (0168). Trees over the cap, outside the home or with a `.env`
of their own still wait for `claude-bp sweep --salvage <dir>`.
