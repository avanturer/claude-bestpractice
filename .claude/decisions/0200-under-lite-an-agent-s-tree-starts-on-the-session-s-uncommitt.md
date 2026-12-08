---
title: Under lite an agent's tree starts on the session's uncommitted work and claude-bp take brings back only its own
paths: plugin/lib/claude_bestpractice/worktree.py,plugin/bin/worktree-create,plugin/bin/claude-bp,plugin/bin/subagent-brief
date: 2026-12-08
---

## Decision
Under lite (0197) the WorktreeCreate hook cuts an agent's tree from `worktree.snapshot` of the asking tree, where it
holds anything over HEAD: one commit on HEAD of the files as they are on disk, tracked changes staged or not and
the untracked files the ignore rules let through, built in a copy of the tree's index (its index, files and HEAD
untouched), by the plugin's identity, trailer `Carried-by: claude-bestpractice`. Left out: nested repositories,
untracked secrets (`_a_secrets_path`: the file's name by `_secret_named`, a folder by form alone, so
`.secrets/` goes and `src/tokens/` stays), counted to the agent as `Not-carried`; and everything past 5,000 untracked files or 256 MB, where
the tree is cut as before. `claude-bp take <branch>` brings the agent's work back: this tree snapshotted again on
the oldest carried commit HEAD lacks, `git merge-tree` of that with the branch, and the difference applied to the
files, uncommitted, HEAD and index kept; a file both sides changed keeps git's markers, exit 1, both named. The
agent's brief names the command (`carried_line`). A tip that is a carried commit counts as its parent when a tree
or branch is asked whether it is in the trunk (`own_tip`), so an agent that committed nothing is put away.
Full is unchanged: its sessions integrate committed branches (planner.md, founder-defaults).

## Why
ror2_mods, lite on Windows, 06-08.12.2026: 0 commits in 3 days; implementers' trees cut from HEAD lacked the
session's work, three copied ~418 files by hand (tocopy.txt), and the session hand-merged ~700 calls, `git merge`
refusing over its own uncommitted files.

## Checked
- Windows: no symlink, paths from git, a temp index in a TemporaryDirectory; `git apply` reads and writes through
  the tree's filters, as `add` hashed through them. 400 changed and 400 untracked files: under 20 s asserted.
- No stored state changed: the commit is found by its trailer, so no repair step.

## Rejected
- **Committing on the session's branch**: lite never commits for the founder. **`git merge` back**: git refuses
  over every carried file. **Copying files uncommitted into the tree**: the agent's commit would carry them.
