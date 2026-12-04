---
title: The state gate reads each word where it acts, and a sibling is read in its own config dir's registry
paths: plugin/bin/pre-tool, plugin/lib/claude_bestpractice/shellcmd.py, plugin/lib/claude_bestpractice/sessions.py, plugin/lib/claude_bestpractice/claude_process.py
date: 2026-12-03
---

## Decision
Amends 0141 (card 0050). **A value glued to a long option by `=` is a word of its own**:
`git diff --output=<guarded file>` and `sort --output=<guarded file>` are refused as their spaced
spellings are (`_as_said` in `pre-tool`). **A redirection is resolved from where the shell
stands**, not from git's `-C` directory: the shell opens it before git moves. **A `-C` directory
is no act on itself for a git subcommand that leaves every file as it is** (`_GIT_LEAVES_FILES`:
git's reads, `add`, `commit`, `fetch`, `push`) unless the line opens a door; `pull`, `clean` and
`checkout` from a folder holding the state stay refused. **A short option that takes a value
stuck to it ends the door search in its word** (`shellcmd.STUCK_VALUES`): `-SOME`, `-GOME` and
`-m'Our change'` hold no `-O`; `-Otouch` and `-nO` still open `git grep`'s pager door. git's
letters are read by subcommand, since `-G` takes no value in `git grep`.

0145's "a CLI still runs its occupant's conversation in Claude Code's registry" is read in the
registry of the config dir that CLI runs with: `SessionRecord.config_dir`, stamped with the
stamping hook's `CLAUDE_CONFIG_DIR`. A record that names none is read in the reading hook's.

## Why
The 2.25.0 reviews found five wrong answers, all still wrong on 2.29.4: a guarded file written
through `--output=` let through, `git -C sub log > ../<state>` refused though it writes outside
the repository, `git log -SOME -- <state>` refused as a door, `git -C .claude fetch` refused, and a
sibling started as `CLAUDE_CONFIG_DIR=~/.claude-x claude` listed in no registry the gate read, so
its tree was nobody's and written into.

## Rejected
- **A short flag glued to its value (`sort -o<file>`), `env -C`, a path built at run time**: still
  unseen, as 0141 says; each needs a per-program option table this gate does not keep.
- **Every git letter that takes a value in some subcommand, read for all of git**: `git grep -GOcmd`
  runs `cmd`, and would have passed.
- **A repair stamping `config_dir` onto old records**: only the session's own hook knows which
  config dir its CLI runs with; an old record reads as it did.

## Cost accepted
0141's "a flag glued to it like `--out=…` is not seen" now holds for short flags only. A sibling
whose record predates 2.29.5 is read against the reader's registry until its next stamp (its
next session start, resume or compaction). No repair: no stored state changes meaning.
