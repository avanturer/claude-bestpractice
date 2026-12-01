---
title: Per-task map, skill packs and commit review cut; edits linted from the batch alone
paths: plugin/lib/claude_bestpractice/repomap.py,plugin/lib/claude_bestpractice/selfupdate.py,plugin/lib/claude_bestpractice/editcheck.py,plugin/lib/claude_bestpractice/inbox.py,plugin/bin/pr-opened,plugin/hooks/hooks.json,.claude-plugin/marketplace.json,extras/landing-not-slop
date: 2026-12-01
supersedes: 0074, 0080, 0099, 0101, 0110, 0152
---

## Decision
Cut (card 0105, founder: «кардинально удалять можно»): **the map handed to each subagent's task**
(`for_a_task`, `generate`, its cache; `scan`/`build_graph`/`pagerank` stay for `onboard`;
repair 0073); **the skill packs and `curated`** with `skills.py`, `skilluse.py`, the vendoring
tools and skill counting (supersedes 0080, 0099, 0101 and 0100, 0110, 0152; `selfupdate`
uninstalls `curated` where it installed it; `landing-not-slop` stays as its own plugin under
`extras/`; the weekly job watches only gitleaks, 0142); **`review-commit`** (supersedes 0074;
repair 0072); **`pr-opened` at PostToolUse for edits**: PostToolBatch's `tool_calls` carry each
edit's `new_string` and no patch (measured on 2.1.333), so an edit's lines are where its string
stands as whole lines in the file the batch left; a `Write`, a call without its string, or a
string not found whole is the whole file. Revises 0112's mechanism, not its rule. A repair
deletes in a working tree only what git does not track there (`migrate.drop_untracked`). Peer notices about one pair of sessions gather (`inbox.gather`): a waiting
notice takes in each next file and goes once none joined for 30 s (cards 0075, 0080).

## Why
Each cost every session and paid nothing back. The map ranked by identifiers in the task text,
which the founder writes in Russian prose, and its cache was 969 KB of 1.6 MB Tier B. The packs
were about 1,110 always-on tokens in every session, three times the rest of the plugin, and 10 of
12 skills were never invoked here. The commit review duplicated the independent reviewer (0161).
Three hook processes per edit cost about 230 ms each, for what the batch already held.

## Rejected
- Moving the scanner into `onboard`: churn, no reader gained.
- Deleting `landing-not-slop`: keeping it is one folder and one marketplace entry.
- Uninstalling `curated` from `_REPAIRS`: a repair runs per clone; the install was per machine.
- Linting the whole file every batch: the strings are there, and a finding on every line of a
  legacy file is one the session learns to read past (0112).
- Gathering notices at PostToolBatch: it needs the repository every batch, the cost cut here.

## Cost accepted
A line identical to an edit's is marked too; an edit within a line lints the whole file. A notice arrives at least
30 s after its last file, at the recipient's next call.
