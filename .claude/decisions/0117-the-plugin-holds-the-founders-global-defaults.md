---
title: The plugin holds the founder's global defaults, and its values win over what changes after it
paths: plugin/lib/claude_bestpractice/globalsettings.py, plugin/bin/session-start, plugin/bin/claude-bp
date: 2026-11-29
---

## Decision
**A session start writes `globalsettings.OWNED` into ~/.claude/settings.json**, and under WSL
into the account's own Windows profile's file: main-session effort per model (Opus and Sonnet
medium, Fable high), `maxEffortLevel` xhigh, `autoCompactWindow` 400,000 with both compaction
variables set empty, subagent fallbacks Opus/high. Nothing else is touched. **Only on the
founder's machine** (`gh`'s account owns `defects.REPORT_REPO`, 0092, 0108). Each file's record
(what it held, what was said) is `claude-bestpractice-held.json` beside it, written first.

**The first apply writes over and keeps the old value**; a write lost three times stays due.
`claude-bp settings rollback`, on `global_defaults off`, restores each file and stops applying
there; one not put back keeps its record and is named, and the word is spent (0006) once a file
is put back or none held anything. **Afterwards a value set since is written back and said once**
with the value it replaced; a removed key is put back. **`model` is not held**, only named once
per value. Supersedes 0007, 0008 and 0085 for these keys alone.

## Why
> плагин должен глоабл настройки задавать что бы любой проект и задание работало лучшим образом

> наш плагин должен иметь самую высокую политику ты это знаешь

Measured: 14 days, 54% of the spend on Fable at xhigh as main. v3.4.0 moved 600,000 to 400,000
(Claude Code's 1M default; a turn ~16% cheaper compacting near 367k than 567k). v3.8.3 stopped
keeping a value set since: in Real City a per-model `modelSettings.claude-fable-5-2`
`autoCompactWindow` 600,000 beat 400,000 for a whole chat, main never compacted, ~$26 of cold
rewrites. Now a per-model `autoCompactWindow`/`maxEffortLevel` in a held file goes to the top-level
value too. No repair: the record keeps its format, and the next start writes back.

## Rejected
- **Holding `model`.** The file is read live: a write could move a chat running on its pick.
- **Asking before the first apply.** The founder asked for no questions; rollback is the way out.
- **A `.bashrc` export.** A settings `env` value beats it (measured); an empty one is ignored.
- **The record in the plugin's data directory.** Uninstall deletes it.
- **Every installer's machine.** A self-updating public plugin would rewrite strangers' settings.
- **Writing a project's settings.** The founder commits them: what beats a held key is said.

## Cost accepted
A `/effort` pick lasts until the next session start. An unnamed model id gets no effort.
