---
title: A file in the git directory is no working tree's, and a .claude/ kept out of git is nobody's to open
paths: plugin/lib/claude_bestpractice/gitpolicy.py, plugin/bin/pre-tool, plugin/lib/claude_bestpractice/board.py, plugin/lib/claude_bestpractice/store.py
date: 2026-12-04
---

## Decision
**A path inside the repository's git directory (`ctx.common_dir`, a linked tree's own git dir under
it) belongs to no working tree** (`gitpolicy.in_git_dir`): neither the main-checkout rule nor the
cross-tree rule refuses a write there. Judged by the tree rules as before, compared without case:
all of Tier B, every tree's hooks directory as git finds it from that tree, another tree's private
git dir (`worktrees/<B>/`), and a working tree inside the git directory (a bare clone's trees).
**The "GIT CANNOT SEE" item names the one command that removes the deciding rule** where that rule is in this clone's `.git/info/exclude`
(`board.unhide_command`: `sed -i.bak` on the absolute path, by the line's text, no `cd`).
**A rule that hides `.claude/` itself** (`store.claude_kept_out`) is the founder's choice and is
reported nowhere. **The compaction checkpoints are hidden by `worktree.hide`**, repair 0077.

## Why
fuddy, 04.12.2026: told only to "fix the rule", a session wrote `cp .git/info/exclude
.git/info/exclude.bak && sed …`; the new `.bak` did not exist, so `ignored_by_git` called it a
carryable file of the main checkout and both tree rules refused it, each naming a remedy (redo it
in a worktree, merge it) that cannot exist for a path git never tracks. Polyplastic_HR_AI keeps
`/.claude/` out of a shared repository beside `/AGENTS.md`; the same item asked to open it.
Checkpoints are written to the main checkout, read back only by their own session and committed by
nothing (decision 0018 names config, the stage ratchet and attempts as the committed half).

## Rejected
- **A `.git` path component anywhere is exempt.** It also frees a sibling worktree's `.git` file,
  whose loss breaks that tree.
- **The whole git directory, trusting pre-tool's Tier B guard.** That guard names 8 files; the
  registry `foreign_tree` reads (`worktrees/*.json`), a new hook, and a bare clone's trees went
  through (review of 5bc1655).
- **The plugin removes the founder's rule itself.** It did not write it (issue #66).
- **Deleting by line number.** A line added above it between the start and the run shifts it.
- **Telling a whole-`.claude/` clone one informational line.** It is settled; a line every start is
  noise to a session that can do nothing with it.
