---
title: A hand-off a claude -p waits for is said as feedback, and a "no PR" of the founder's stands
paths: plugin/lib/claude_bestpractice/hookio.py, plugin/bin/evidence-gate, plugin/lib/claude_bestpractice/pullrequest.py
date: 2026-11-30
---

## Decision
**Where Claude Code waits for the Stop gate inside the turn, a question or a pull request's
hand-off is said as Stop feedback, exit 0, not as an exit of 2** (`hookio.tell`). It waits under
`claude -p` without streamed input, read off the CLI's own command line in `/proc`, at most two
processes up. A refusal (`hookio.block`) still exits 2 everywhere, and an interactive chat is
still woken with 2. This revises 0046's "wake the session with an exit of 2" for that case, and
retires its rejection of telling a `claude -p` apart: the CLI's own arguments are not inherited.

**The demand to open a pull request stands down for a chat whose founder declined one**, read
off their kept words only (`verbatim`), newest first: "no PR" as a clause of its own, "don't
open a PR", "PR не нужен". A later "open a PR" brings it back. Never the statement of work.

## Why
> проверь еще на баги которые могут возьникнуть нужно сейчас сделать полный чекап работы плагина на вмышленных задачах

In 15 headless sessions of the checkup, Claude Code 2.1.332 ran the gate inside the turn, and every
hand-off surfaced as "stop hook problem"; a session told "(no pull request)" was told "Open it
now, and do not ask whether to".

## Rejected
- **The statement of work when no word was kept.** Any prompt sets it, a `claude -p` a session
  started among them; the reviewer found a session's own text standing the demand down.
- **"without a PR" / "без PR" anywhere in a sentence.** "без PR не мержь" insists on one.

## Cost accepted
Where `/proc` cannot be read (macOS) the hand-off exits 2 as before. A founder's "no PR" said
inside a longer sentence ("commit it without a PR") is not read, and the demand comes once.
