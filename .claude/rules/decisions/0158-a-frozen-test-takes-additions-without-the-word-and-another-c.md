---
title: A frozen test takes additions without the word, and another card's code leaves its window open
paths: plugin/lib/claude_bestpractice/freeze.py
date: 2026-12-01
---

## Decision
**Once the code has begun, an Edit, MultiEdit or Write to a frozen Python test or conftest that
only adds goes through without `+refreeze`**: no freeze lifted, no word spent, no record
re-stamped (`freeze.weakening`, read against the blob the freeze stored, never the file as it
is now). Only adds: every frozen statement stays in order with its AST unchanged (a frozen class
keeps its header, its body judged the same way), and what is new is a def, class or import at
module level, or a `test*` method in a frozen class, binding no identifier the frozen text
spells (a builtin it reads included), no name the runner calls by itself (`setUp`…,
`load_tests`, `setup_*`, `pytest_*`, dunders), no autouse fixture, nothing decorated in a
runner file. **Anything else is refused as before, the refusal naming in one line what it would
weaken**; a shell line, a file that is not Python and a new runner file still take the word.
**A test that only grew is not moved at the Stop and `--restore` leaves it.** **The planner's
amend window stays open while every product file changed since the freeze is only other open
cards'** (their files or `also_wrote`); a changed file that is this card's, or no open card's,
closes it. Revises 0121's "any write to a frozen path", 0127's "without the word passing tests
are refused" for additions, 0126's window and 0148's cost "product code from any card closes
every card's amend window".

## Why
> так же отвтеь на вопрос зачем нужен +refreeze если по кд клод это просит и я просто пишу разве
> нет смысла это ему на автоматизацию оставить?

> я не оч хочу руками все время это писать

The YooKassa/Fable chat asked for the word five times; one and a half were worth a human
decision, none was rigging, and one ask held a branch five and a half hours.

## Rejected
- **Leaving it to the model.** The word exists so Claude does not bend the tests to the code;
  what a weakening is can be read off the AST, so the gate reads it.
- **Judging against the file as it is now.** A weakening split over two writes, or one made by a
  shell line, would pass in parts.
- **Helpers inside a frozen class.** The base class calls methods by name (`_callTestMethod`).
- **Reading what added code does at run time.** An added test patching shared state can still
  bend a later frozen one; the merge's independent review reads the diff for that.

## Cost accepted
A new test that monkeypatches shared state goes through. JS, TS and Go tests still take the word
for any write. A name another frozen file imports from this one is not checked. No repair:
records keep their shape, and the frozen blobs were stored at freeze.
