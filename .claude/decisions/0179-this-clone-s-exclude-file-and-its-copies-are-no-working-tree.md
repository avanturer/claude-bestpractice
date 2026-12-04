---
title: This clone's exclude file and its copies are no working tree's, and a .claude/ kept out of git is nobody's to open
paths: plugin/lib/claude_bestpractice/gitpolicy.py, plugin/bin/pre-tool, plugin/lib/claude_bestpractice/board.py, plugin/lib/claude_bestpractice/store.py
date: 2026-12-04
---

## Decision
**This clone's `info/exclude`, and a copy beside it (`exclude.*`), belong to no working tree**
(`gitpolicy.in_git_dir`): neither the main-checkout rule nor the cross-tree rule refuses a write
to them. Nothing else in the git directory is exempt; the tree rules judge it as in 2.29.5.
**The "GIT CANNOT SEE" item names the one command that removes the deciding rule** where that
rule is in this clone's `.git/info/exclude`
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
- **The whole git directory, less a list of what stays refused, or git's per-tree rule
  (`rev-parse --git-path`).** Three reviews each found more it opened that 2.29.5 refused: Tier B,
  hooks, other trees' and the main checkout's private state (`MERGE_HEAD`), `refs/`,
  `info/attributes`. The advice writes only the exclude file and its `.bak`.
- **The plugin removes the founder's rule itself.** It did not write it (issue #66).
- **Deleting by line number.** A line added above it between the start and the run shifts it.
- **Telling a whole-`.claude/` clone one informational line.** It is settled; a line every start is
  noise to a session that can do nothing with it.
