---
title: A merged tree in the worktree home that nobody is in goes on its own, its own ignored files salvaged first
paths: plugin/lib/claude_bestpractice/worktree.py,plugin/bin/session-start,plugin/lib/claude_bestpractice/board.py
date: 2026-12-06
---

## Decision
**At most once an hour per clone, a session start sets off a process it does not wait for that puts
finished trees away** (`worktree.put_away_soon` -> `put_away_merged`). A tree goes when `needs_a_decision`
names it, it lies under `.claude/worktrees/` on a branch whose work is in the trunk, no process of anyone's
runs in it (read off `/proc`; the run stops none, unlike `claude-bp sweep`), and either its removal loses
nothing, or the sweep keeps it only for ignored files no other tree has, at most 200 MB, none named as a
secret is kept (`_secret_named`: `.env`-shaped, `.envrc`, `.netrc`, `.npmrc`, SSH keys, key stores, a name
holding secret, token, password, credential, private…) and none holding what `redact.find` flags. Those
move first to `<git common dir>/claude-bestpractice/salvage/<tree>-<YYYYMMDD-HHMM>/`, over nothing. Each
tree is read again (listing, lock, session records, processes, `needs_a_decision`'s rules) before its files
move and right before its removal. The removal is the sweep's: no `--force`, its branch only on proof.
The run first deletes entries past 30 days; `claude-bp status` names the folder, size and entries, as
best-effort. `remove_finished_trees: false` turns it off. Revises 0039's and 0054's rejected "removing at
session start" and 0019 for these trees in the home only; 0182 stands: no tree is read in the start.

## Why
#534: fuddy's test-card-probe-plan, squash-merged in PR #1358, stood for its CI logs until somebody ran
`sweep --salvage` by hand; bp-2300 counted 13 such trees. "the tree goes without anyone having to
ask." A merged tree that loses nothing goes too (doubt D3): the safer tree waiting had it backwards.

## Rejected
- **In the start's own process**: 0182 measured 640 git commands a start over 50 trees, 75% of it.
- **At every start**: three to eight sessions would each scan every tree.
- **Any tree git lists**: a tree made by hand outside `.claude/worktrees/` is the founder's (0019).
- **No cap**: hundreds of MB of unique ignored data is likelier a dataset; across filesystems a move copies.
- **Deleting the files instead**: by definition nothing else has them (0039).
- **A folder inside the main checkout**, or **entries kept forever**: a removal takes it; it grows unseen.
- **Stopping what runs in the tree, as the sweep does** (review of 2.31.0): a dev server the founder
  started in his own terminal would end unasked.
- **Moving a secret-named file or one holding a credential** (adversarial review, 06.12): it would sit
  where no tree's rules reach, unasked. Such a tree waits for `sweep --salvage <dir>`.

## Cost accepted
Two quiet hours, up to an hour, then a start. Salvage goes after 30 days, said only by `claude-bp status`;
Tier B can be reset (0168). Trees over the cap, outside the home, with a process in them or a secret-named
file wait for `claude-bp sweep --salvage <dir>`. Without `/proc` (macOS, Windows) no process can be seen, so no run starts there; the sweep still works.
