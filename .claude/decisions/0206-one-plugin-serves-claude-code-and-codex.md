---
title: One plugin serves Claude Code and Codex
paths: plugin/lib/claude_bestpractice/hookio.py, plugin/hooks/*.json, plugin/.c*-plugin/plugin.json
date: 2026-12-13
---

## Decision
**One `plugin/` tree, one gate per event, for both harnesses.** The host is a flag: every command in
`plugin/hooks/codex.json` ends `--host=codex`, `hooks/hooks.json` never carries it, and no flag is
Claude Code byte for byte. `hookio` reads and strips the flag, normalises the event, and writes each
decision (silent, deny, allow, context, block, ask, tell, compaction, guard) in the host's wire.
Codex gets its own manifest (`plugin/.codex-plugin/plugin.json`), hooks file, agent TOMLs and
installer; Claude Code's files and behaviour do not change. Host-specific code stays in its own
modules (owner process, settings, self-update halves); `hostos` stays the OS layer for both.
Approvals under Codex: workspace-write sandbox, `on-request` with the `auto_review` reviewer, and a
PermissionRequest hook that allows what `vouch` vouches for on Claude Code. That vouch runs under lite
too, only on Codex's escalations: lite drops the vouch on every call for its time (0197), and here it
saves a reviewer call and its seconds on each commit and push instead. An accepted deviation from 0197.

## Why
The founder runs both harnesses and asked for one plugin whose bugs are fixed once. Codex 0.177
(measured on 0.177.4) has the hook surface for every binding gate: PreToolUse deny, Stop block,
SubagentStart, PermissionRequest, SessionEnd. Only the harness-created worktree and `asyncRewake`
have no counterpart. Spec, feature table and the card split: card 0270.

## Rejected
- **A fork per host**: every bug fixed twice.
- **Sharing `hooks.json`**: Codex parses hooks files with deny_unknown_fields and refuses Claude's keys.
- **Full access instead of auto_review + vouch**: `danger-full-access` drops the OS sandbox and leaves
  the gates as the only guard, which they are not built to be.
- **Host detection from the payload**: fragile, both hosts send `session_id` and `cwd`.

## Reopen only if
Codex drops PreToolUse deny, or hook trust through its app-server.

## Amended
By 0208: on Codex the gates run as user hooks in `<CODEX_HOME>/hooks.json` through one launcher;
the plugin's Codex manifest registers no hook.
