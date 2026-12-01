---
title: A frozen test takes additions without the word, and another card's code leaves its window open
paths: plugin/lib/claude_bestpractice/freeze.py
date: 2026-12-01
---

## Decision
**Once the code has begun, an Edit, MultiEdit or Write to a frozen Python test or conftest that only
adds passes without `+refreeze`**: nothing lifted, spent or re-stamped (`freeze.weakening`, read
against the frozen blob, never the file as it is now). Only adds: every frozen statement kept in
order with its AST unchanged; new only a def, class (base `unittest.TestCase` or none) or import
at module level, never into a frozen class, none beside a star import or `globals()` (0085), binding no name the frozen text spells nor one the runner calls (`setUp`…,
`setup_*`, `pytest_*`, dunders); `import X`/`from X import` only from the stdlib or this tree's
product code, no star; decorators only `pytest.mark.*` or `patch(...)` on a `test*`, never a
fixture (new fixtures go in a new file); nothing run at collection: a new class holds only defs (no
dunder) and a docstring, takes no keyword (card 0073), defaults, annotations and bases only constants, names, attributes, subscripts/tuples
(`_runs_refused`, card 0070); both texts read as UTF-8 bytes, no BOM change (card 0068). **Anything
else is refused as before, naming in one line what it weakens**; a shell line, non-Python and a new
runner file still take the word. **A test that only grew is not moved at the Stop; `--restore`
leaves it.** **The amend window stays open while every product file changed since the freeze was
written by another open card through Write/Edit** (`also_wrote`, `freeze.note_written`); declared
paths attribute nothing. Revises 0121, 0126, 0127 (additions) and 0148's cost.

## Why
> зачем нужен +refreeze если по кд клод это просит … я не оч хочу руками все время это писать

YooKassa/Fable chat: five asks for the word, 1.5 decisions, no rigging, one held a branch 5.5 h.

## Rejected
- **Leaving it to the model.** The word exists so tests are not bent to the code; the AST tells.
- **Judging against the current file.** A weakening split over two writes would pass in parts.
- **Helpers inside a frozen class.** The base class calls methods by name (`_callTestMethod`).

## Cost accepted
A new test monkeypatching shared state passes, and a subclass a product hook registers, as does code in a mark's or patch's arguments or a
property a default reads; a fixture defined in product code and imported is not seen; `X | None`
in an annotation and a new fixture take the word; a file another card wrote and a shell line later
changed stays that card's. Windows opened by declared path before 2.28.0 close. JS, TS and Go tests
take the word for any write. No repair: records keep their shape, blobs were stored at freeze.
