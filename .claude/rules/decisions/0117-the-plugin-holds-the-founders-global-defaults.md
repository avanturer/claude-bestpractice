---
title: The plugin holds the founder's global defaults, and keeps what they change after it
paths: plugin/lib/claude_bestpractice/globalsettings.py, plugin/bin/session-start, plugin/bin/claude-bp
date: 2026-11-29
---

## Decision
**A session start writes `globalsettings.OWNED` into ~/.claude/settings.json**, and under WSL
into the account's own Windows profile's file: main-session effort per model (Opus and Sonnet
medium, Fable high), `maxEffortLevel` xhigh, `autoCompactWindow` 600,000 with both compaction
variables set empty, subagent fallbacks Opus/high. Nothing else is touched. **Only on the
founder's machine** (the `gh` account owns `defects.REPORT_REPO`, as in 0092 and 0108). Each
file's record — what it held before, what was said — is `claude-bestpractice-held.json` beside
it, written before the file, so an uninstall leaves it.

**The first apply writes over and keeps the old value**; `claude-bp settings rollback`, on the
founder's `global_defaults off` (spent, as in 0006), restores every value and stops applying. **Afterwards a value set since is kept and said once** (`/effort`
and hand edits save there); a removed key is put back. **`model` is not held**, only named once
per value. Supersedes 0007, 0008 and 0085 for these keys alone.

## Why
> плагин должен глоабл настройки задавать что бы любой проект и задание работало лучшим образом

> давай потолок контекста оставим 600к все таки

Measured: 14 days, 18,877 requests, 54% of the spend on two days of Fable at xhigh as the main
session. The defaults lived in a rule asking for xhigh, hand-set `modelSettings`, and a shell
export that silently beat the settings.

## Rejected
- **Holding `model`.** The file is read live: a write could move a chat running on its pick.
- **Asking before the first apply.** The founder asked for no questions; rollback is the way out.
- **A `.bashrc` export.** A settings `env` value beats it (measured); an empty one is ignored.
- **The record in the plugin's data directory.** Uninstall deletes it.
- **Every installer's machine.** A self-updating public plugin would rewrite strangers' settings.

## Cost accepted
A changed `OWNED` value lands only where nobody set one since. An unnamed model id gets no
effort. A project's own settings or a per-model key still win where read: said, never written.
