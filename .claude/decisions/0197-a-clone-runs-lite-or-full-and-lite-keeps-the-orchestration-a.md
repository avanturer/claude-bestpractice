---
title: A clone runs lite or full, and lite keeps the orchestration and drops what costs time
paths: plugin/lib/claude_bestpractice/config.py,plugin/bin/claude-bp,plugin/bin/pre-tool,plugin/bin/evidence-gate,plugin/bin/session-start,plugin/bin/setup,plugin/bin/claude-bp-mod,plugin/hooks/bestpractice.ts,plugin/lib/claude_bestpractice/board.py,plugin/lib/claude_bestpractice/policy.py,plugin/lib/claude_bestpractice/sessions.py
date: 2026-12-06
---

## Decision
**One profile a clone, `lite` or `full`, in Tier B `profile.json`** (`config.profile`, read at every hook
call; no file, bad JSON or another name is full). `claude-bp profile lite|full` writes that file only;
under `CLAUDECODE` with the plugin on it needs the founder's line `profile lite|full`, spent on use (0006),
and pre-tool asks for the same line of any session line that runs `claude-bp profile <name>` in any shape
`shellcmd` reads (`env -u CLAUDECODE`, `bash -c`, a subshell: `profiles_switched`), while `profile.json` is
guarded Tier B state no Write, `echo >` or `rm` reaches;
the switch to lite names the open pull requests it leaves without the merge gate (card 0220).
**Lite keeps full's orchestration** (cards claimed on a write, the board, planner and frozen tests, the
implementer's furnished agent tree, the planner-first line, secret scan, plugin state, `+release`,
`+migration`) **and drops what costs time**: the Stop judges nothing (agents' spent trees still go), no
merge gate, `protect_trunk`, main-session worktree, conflict markers, "already tried", held-file wording,
safety net, pre-push hook, auto-mode facts (a lite start takes this repository's out), vouch, digest or
init request; a general-purpose agent runs on the founder's model (`on_sonnet`). Nothing is added
(card 0221). Under lite pre-tool and the Stop read the session record (`sessions.as_read`) and write none
of it, and take no lease; every gate still fails closed on a crash (card 0222). The profile outranks
config.json for what lite drops (`config._LITE_TAKES_OFF` in `load_checked`).

## Why
The founder, 06.12: «просто должна быть такая же оркестрация как в full без траты времени на лишнее»; «в
fuddy мы буквально оставляем все что есть сейчас». The hackathon's agent spawns came from the card
pipeline, not a line (0189). A PreToolUse on Windows took ~0.7 s, each a locked rewrite of record and
lease; ror2_mods' one crash (#439) was such a write. fuddy's config.json pins every default, so a profile
config.json could outrank would do nothing there. Tier B: a committed file flips with a checkout, and a
missing file being full leaves every clone today as it was.

## Rejected
- **A `profile` key or lite defaults in config.json**: a checkout flips it; switching back rewrites it.
- **config.json outranking the profile**: lite would do nothing in fuddy-shaped repositories.
- **A roles line to make lite orchestrate**: 0189 measured a delegate line ignored 6/6.
- **Fail-open under lite**: withdrawn; lite simply writes nothing that can fail.
- **The word from every terminal**: with the plugin off (ror2_mods) no hook records the line.

## Cost accepted
Closed at integration: a session that stripped `CLAUDECODE`, or wrote `profile.json` itself, switched unasked;
pre-tool now refuses both, and the founder's terminal, which no hook sees, needs nothing. A path built at run
time is still not seen (0141). Leases taken under full
stand until their TTL. Merges under lite are the founder's to judge.
