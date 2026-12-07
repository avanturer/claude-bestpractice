---
title: A chat is live in a repository while Claude Code's records put its project, its shell or a running agent's there
paths: plugin/lib/claude_bestpractice/sessions.py,plugin/lib/claude_bestpractice/hookio.py,plugin/lib/claude_bestpractice/hostos.py
date: 2026-12-07
---

## Decision
A record of repository X that every earlier test finds live is **not live** (`sessions._gone_elsewhere`, last in
`is_live`) when all three hold: the registry entry speaking for the chat (`_entry_of`: the record's pid's, else by
the chat's id a live CLI's, else the newest `updatedAt`: Claude Code leaves dead CLIs' entries) names no project in
X's trees (`git worktree list`); the newest act of the chat in a repository (`hookio._act_place`: a tool call or a
prompt, never delivered events, a compaction's summary, a call's result, hook lines, model text) in its main transcript
(newest copy, last 1 MiB, `hookio.last_place`) is newer than the record's heartbeat and outside X's trees; no agent
whose `agent-<id>.meta.json` lacks `"finished": true` has its newest in-repository `cwd` in X's trees. A call is
placed by what it touches (`hookio.acted_in`: what it writes as pre-tool reads it, `written_by`; a `git -C`; a
leading `cd`; else the line's `cwd`): Claude Code writes a REPL script's calls (`repl_…`) and their delivery at its
end, after pre-tool's heartbeat, with the chat's `cwd`; the REPL and Poll calls place nothing. Paths compare through `hostos.within`. `reap` takes such a
record as dead; `adopt` gives a returning chat its baseline, instruction and cards back (card 0231).

## Why
07.12: a claude-bestpractice chat got fuddy's #1364 merge notice; its record from its shell's visit to fuddy stood
live while its CLI ran. The founder: «что за привязка зачем она». A transcript `cwd` follows `cd` and EnterWorktree,
the registry `cwd` (project) only EnterWorktree: it keeps a chat of X that looks elsewhere with a `cd`. Only a
positive word takes a chat out: no transcript, no act in a repository, a record newer than the act, or git listing
no trees leave the record judged as before. No new field, no migrate step: the next reap is the repair.

## Rejected
- **A heartbeat timeout**: a chat quiet for hours in X is X's (criterion 5); the founder asks for no timeout.
- **The project alone**: a chat started in its own repository works in X with its shell; it would leave X.
- **Placing a call by its line's `cwd`, or a delivery as an act**: a REPL chat writing X by path left X at each end.
- **Dropping agents (rule b)**: an agent with its shell in X places its calls in X. Cost: the chat leaves X when such
  an agent finishes, not at once (card A3).
- **Reading the whole transcript**: hooks run on every tool call; 1 MiB is what `_last_worked_in` already reads.

## Forging
The transcript is found by the chat's id, so a session can write a fake newer copy. `last_place` returns a place and
a time, never text: the founder-word guard (0155, 0010) lets it off by name. A fake takes a chat out of X only with
its project outside X and the fake line newer than its heartbeat. Under full a call pre-tool places in X (the tools
its matcher names: not Read, REPL or Poll) refreshes `heartbeat_at` or re-adopts a reaped record, so a forger is
back on X's board at its next such call and off it between two. Under lite pre-tool writes no record nor lease (0197).
