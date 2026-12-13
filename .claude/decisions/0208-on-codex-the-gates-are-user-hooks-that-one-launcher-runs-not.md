---
title: On Codex the gates are user hooks that one launcher runs, not plugin hooks
paths: plugin/lib/claude_bestpractice/codexinstall.py, plugin/codex/codex-gate, plugin/.codex-plugin/plugin.json, plugin/hooks/codex.json
date: 2026-12-13
---

## Decision
On Codex the plugin registers no hook (`"hooks": {}` in its Codex manifest). Every sync writes each
handler of `plugin/hooks/codex.json` into `<CODEX_HOME>/hooks.json` as a user hook whose command
calls one launcher, `<CODEX_HOME>/plugins/data/bestpractice-claude-bestpractice/codex-gate`, and
trusts exactly those entries; the launcher runs `bin/<gate>` of the version Codex loads. Amends
0206's wiring: Claude Code's files and behaviour are unchanged.

## Why
Codex 0.177.4 trusts a plugin's hooks by a hash of the whole plugin directory, so every update
left each open chat's PreToolUse (onFailure: block) refusing every tool call until Codex restarted.
A hooks.json hook is trusted by its declaration (event, matcher, handler with its command:
hooks/src/engine/discovery.rs:1047-1091); measured live, an open thread kept running one 3 of 3
turns after its launcher's target changed. The declaration never changes across versions, so an
update changes nothing Codex trusts.

## Rejected
- Plugin hooks re-trusted by each update's sync: an open thread keeps the hash it snapshotted and
  breaks until restart; that is the incident.
- A plugin-registered bootstrap hook for the move from 3.8.1: Codex's own marketplace auto-upgrade
  leaves any plugin hook untrusted, bringing back the churn this removes. The one chat open during
  this update breaks once more, the last time.
- A marker key in our hooks.json entries: Codex parses the file with deny_unknown_fields; ours are
  known by their command naming the launcher.
- Hooks in config.toml: the founder's file; hooks.json keeps ours apart and is read the same way.

## Reopen only if
Codex trusts plugin hooks by declaration, or stops trusting user hooks by declaration.
