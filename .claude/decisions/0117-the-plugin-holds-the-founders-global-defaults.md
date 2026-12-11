---
title: The plugin holds the founder's global defaults, and keeps what they change after it
paths: plugin/lib/claude_bestpractice/globalsettings.py, plugin/bin/session-start, plugin/bin/claude-bp
date: 2026-11-29
---

## Decision
**A session start writes `globalsettings.OWNED` into ~/.claude/settings.json**, and under WSL
into the account's own Windows profile's file: main-session effort per model (Opus and Sonnet
medium, Fable high), `maxEffortLevel` xhigh, `autoCompactWindow` 400,000 (600,000 until v3.4.0) with both compaction
variables set empty, subagent fallbacks Opus/high. Nothing else is touched. **Only on the
founder's machine** (`gh`'s account owns `defects.REPORT_REPO`, 0092, 0108). Each file's record
(what it held, what was said) is `claude-bestpractice-held.json` beside it, written first.

**The first apply writes over and keeps the old value**; a write lost three times stays due.
`claude-bp settings rollback`, on `global_defaults off`, restores each file and stops applying
there; one not put back keeps its record and is named, and the word is spent (0006) once a file
is put back or none held anything. **Afterwards a value set since is kept and said once**
(`/effort`, hand edits); a removed key is put back. **`model` is not held**, only named once per
value. Supersedes 0007, 0008 and 0085 for these keys alone.

## Why
> плагин должен глоабл настройки задавать что бы любой проект и задание работало лучшим образом

> давай потолок контекста оставим 600к все таки

Measured: 14 days, 18,877 requests, 54% of the spend on two days of Fable at xhigh as the main
session. The defaults lived in a rule asking for xhigh, hand-set `modelSettings`, and a shell
export that silently beat the settings.

## Amended v3.4.0: 400,000
Claude Code's 1M default (2.1.334+). 11.12, two independent reviews of 78k turns/144 compactions +
external benchmarks: quality flat to ~700k Opus/~900k Fable; a turn ~16% cheaper compacting near
367k than 567k; Opus multi-hop drops past 256k. No repair: `_due` rewrites a value still as the
record's `written`, keeps one set since. The repo's own 600,000 in .claude/settings.json is gone.

## Rejected
- **Holding `model`.** The file is read live: a write could move a chat running on its pick.
- **Asking before the first apply.** The founder asked for no questions; rollback is the way out.
- **A `.bashrc` export.** A settings `env` value beats it (measured); an empty one is ignored.
- **The record in the plugin's data directory.** Uninstall deletes it.
- **Every installer's machine.** A self-updating public plugin would rewrite strangers' settings.

## Cost accepted
A changed `OWNED` value lands only where nobody set one since. An unnamed model id gets no
effort. A project's own settings or a per-model key still win where read: said, never written.
