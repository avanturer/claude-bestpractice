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
`load_tests`, `setup_*`, `pytest_*`, dunders), nothing decorated in a runner file. Card 0068,
after review: a `from X import` only from the standard library or this tree's product code
(never pytest's, pluggy's, unittest's, a test-side file or a conftest), no star; a decorator only
`pytest.mark.*`, `pytest.fixture` with literal `scope`/`params`/`ids` alone, or `patch(...)`
on a `test*`; both texts read as bytes by their coding, which must be UTF-8 with no byte order
mark added or taken off. **Anything else is refused as before, the refusal naming in one line what it would
weaken**; a shell line, a file that is not Python and a new runner file still take the word.
**A test that only grew is not moved at the Stop and `--restore` leaves it.** **The planner's
amend window stays open while every product file changed since the freeze is only other open
cards'**: written by another open card through an Edit, MultiEdit or Write (`also_wrote`, or
`freeze.note_written`, which `pre-tool` calls while a freeze stands). A card's files no longer
make a file its own (a card of `.` named everything); a changed file this card names or wrote,
or one no card wrote (a shell line's), closes it. Revises 0121's "any write to a frozen path", 0127's "without the word passing tests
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
A new test that monkeypatches shared state goes through, and so does code a mark's or patch's
arguments run at import. A fixture defined in product code and imported is not seen. A file
another card wrote through Write or Edit and later changed by a shell line is still that card's.
Windows open on another card's code written before 2.28.0 by declared path alone now close. JS, TS and Go tests still take the word
for any write. A name another frozen file imports from this one is not checked. No repair:
records keep their shape, and the frozen blobs were stored at freeze.
