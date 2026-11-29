---
title: The plugin holds the founder's global defaults, and keeps what they change after it
paths: plugin/lib/claude_bestpractice/globalsettings.py, plugin/bin/session-start, plugin/bin/claude-bp
date: 2026-11-29
---

## Decision
**A session start writes `globalsettings.OWNED` into ~/.claude/settings.json**, and into the
Windows side's settings file under WSL for the account's own home: the main session's effort
per model (Opus and Sonnet medium, Fable high), `maxEffortLevel` xhigh, `autoCompactWindow`
600,000 with both compaction variables set empty, and the subagents' fallbacks (Opus, high).
Nothing else in the file is touched.

**The first apply on a file writes over what was there and keeps it**; `claude-bp settings
rollback` puts every value back, after which nothing is applied. **Afterwards a value set since
the plugin wrote it is kept and said once** — `/effort` saves itself there, and so do the
founder's own edits — and a key removed is put back.

**`model` is not held.** `/model` saves its pick as every new chat's model; the model new chats
open on is said once per value instead.

This supersedes decision 0007 (nothing unasked), 0008 (facts only) and 0085 (the ceiling is the
founder's) for these keys alone.

## Why
> плагин должен глоабл настройки задавать что бы любой проект и задание работало лучшим образом

> давай потолок контекста оставим 600к все таки

Measured: 14 days and 18,877 requests on this machine, 54% of the spend on two days of Fable as
the main session at xhigh. The defaults lived in a rule asking every session to pass xhigh, in
`modelSettings` the founder set by hand, and in a shell export that silently beat the settings.

## Rejected
- **Holding `model` and putting the default back after a `/model` pick.** The file is read live:
  a write could move a chat running on that pick, and nothing tells which chat made it.
- **Asking before the first apply.** The founder asked for no questions; the rollback is the way out.
- **A `.bashrc` edit for `CLAUDE_CODE_AUTO_COMPACT_WINDOW`.** A settings `env` value beats the
  shell's export (measured live), and an empty one is ignored, so the file alone decides.

## Cost accepted
A version that changes `OWNED` writes the new value only where nobody set one since. A model id
the table does not name gets no effort from it.
