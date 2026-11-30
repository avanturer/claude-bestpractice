---
title: A hand-off a claude -p waits for is said as feedback, and the founder's +nopr stands
paths: plugin/lib/claude_bestpractice/hookio.py, plugin/bin/evidence-gate, plugin/lib/claude_bestpractice/pullrequest.py, plugin/lib/claude_bestpractice/config.py, plugin/lib/claude_bestpractice/founder.py
date: 2026-11-30
---

## Decision
**Where Claude Code waits for the Stop gate inside the turn, a question or a pull request's
hand-off is said as Stop feedback, exit 0, not as an exit of 2** (`hookio.tell`). It waits under
`claude -p` without streamed input, read off the CLI's own command line in `/proc`, at most two
processes up. A refusal (`hookio.block`) still exits 2 everywhere, and an interactive chat is
still woken with 2. This revises 0046's "wake the session with an exit of 2" for that case, and
retires its rejection of telling a `claude -p` apart: the CLI's own arguments are not inherited.

**The demand to open a pull request stands down on the founder's `+nopr`**, a literal read as
`+merge` is (decisions 0010, 0047, 0072, 0094): typed in a message of theirs, picked in a dialog,
or read back from the transcript; in backticks, asked about or withheld it is no word, and a
scheduled prompt, a wake-up or a message carrying it is refused. It is kept by the chat it was
said in, for the branch that chat was on when it was said. A branch the chat moves to later is
owed its demand again. It grants nothing and is not spent: a `+merge` or a `gh pr create` after
it needs nothing more. The demand names `+nopr` as the founder's way to say none is wanted.

## Why
> проверь еще на баги которые могут возьникнуть нужно сейчас сделать полный чекап работы плагина на вмышленных задачах

In 15 headless sessions of the checkup, Claude Code 2.1.332 ran the gate inside the turn, and every
hand-off surfaced as "stop hook problem"; a session told "(no pull request)" was told "Open it
now, and do not ask whether to".

## Rejected
- **Reading "no PR" out of prose** (shipped first in this release). Narrowed twice by review, it
  still read "no PR, no merge", "без PR, не мержь" and "Почему ты решил, что PR не нужен?" as a no:
  insisting on a pull request and declining one share their words. Decision 0010 rejected prose
  for the same reason.
- **The statement of work.** Any prompt sets it, a `claude -p` a session started among them.
- **A word for the whole chat or the clone.** The demand is about a branch; one the chat starts
  later carries other work the founder has not seen.

## Cost accepted
Where `/proc` cannot be read (macOS) the hand-off exits 2 as before. A founder who writes "no PR"
in words is asked once, as before this decision; the demand tells the session their word is
`+nopr`. `+nopr` in a clause with a refusing word ("не надо PR +nopr") is withheld like any
word, and a word read back from the transcript is filed under the branch checked out at the Stop.
