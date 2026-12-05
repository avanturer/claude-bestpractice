---
title: A record the main checkout holds and no commit has is moved into a worktree by claude-bp carry
paths: plugin/bin/claude-bp,plugin/bin/session-start,plugin/lib/claude_bestpractice/migrate.py
date: 2026-12-05
---

## Decision
**`claude-bp carry`, run by a session in its own worktree, moves each record of this plugin's the
main checkout holds untracked and not ignored (`attempts/`, `options/`, `adopted/`) into the same
path in that tree and stages it; `adoption-ignored.json` joins the tree's own file (the tree's entry
wins).** A byte-identical copy is only removed from the main checkout; a different one goes under the
first free `<stem>-<main dir>`, `-2`, `-3`… the tree neither holds nor tracks. A destination the
tree's own rules ignore stays put and is named. The main checkout's `config.json` is never moved:
differing from its commit only in `config.RETIRED_KEYS`, it is put back, read again first; any other
difference is named and left. Under a Tier B lock; in the main checkout it moves nothing and exits 1.
A start in a linked worktree names the command while anything it would move or put back is left.
Repair 0079 drops an untracked pre-1.5 `last-green.json` from every tree (card 0155, issue #493).
A tracked file's ` M` edit is carried too (card 0163), the file put back to its commit. Untracked,
the tree's entry wins; tracked, a re-ignore there wins where the tree holds the merge base's value.
One unreadable, staged, dropping a committed entry or clashing with the tree's own is named, left.

## Why
In the main checkout nothing a session commits reaches `origin` (trunk not vouched, its push
refused), and a copy left there refuses `merge --ff-only` once the trunk holds the path, identical
or not (measured, git 2.53). So a record has to MOVE into a tree whose branch merges. Card 0101's
rule: files the founder commits are never rewritten by a repair; the session is told the command.

## Rejected
- **A repair that carries them into whichever tree starts first**: card 0101's rule, and 51 files
  land in a tree nobody chose, possibly one about to be discarded.
- **Writing them elsewhere from the main checkout (Tier B, or no write)**: attempts stop being
  committed (decision 0018), and the ones already there stay.
- **Excluding them in the main checkout**: `info/exclude` is shared by every tree and would hide
  the attempts each worktree commits.
- **Letting the state gate pass `cp` into the Tier A root**: the main checkout's copy stays and
  refuses its fast-forward; `config.json` and `last-green.json` are guarded on purpose (0141).
- **Committing `config.json`'s retired-key removal in a branch**: rewrites the founder's committed
  config, against v2.29.0's "left as it is".
- **Reusing `migrate._carry_attempts_of`**: it replaces whatever sits at the suffixed name and
  checks no tracked file.
- **`claude-bp-attempt carry`**: the command takes more than attempts.
