---
title: A dirty Stop runs the card's tests, and the whole suite runs where its answer is used
paths: plugin/lib/claude_bestpractice/evidence.py,plugin/lib/claude_bestpractice/witness.py,plugin/bin/evidence-gate,plugin/lib/claude_bestpractice/safetynet.py
date: 2026-12-01
---

## Decision
**The whole suite runs where its answer is used**: the Stop over a clean tree, a Stop handing a pull
request off, the pre-push hook, `claude-bp verify`. **A Stop over uncommitted work runs the card's
tests** (`evidence.the_cards_tests`): the tests frozen for any card of the tree and the test files
changed since the baseline still on disk, less what the gate leaves out, run by its own pytest
(`evidence.verify(..., only=)`). It records nothing (no green, red, run or cut short), refuses the
turn when red, and is held to what those files declare, with no overcount ceiling. The whole suite
runs instead on a red record of the branch, a changed conftest, test support file, runner file,
shared config (`pyproject.toml`, `setup.cfg`, `tox.ini`, by name) or lockfile, a changed file in a
suite none of the card's tests is in, or another runner or the project's command. **The gate's pytest
keeps `-n`, `--maxprocesses` and `--dist` from `addopts`** where xdist imports, held to
`witness_cpus`; 0034's second run drops them. **A full run over a clean tree past 300 CPU-seconds
files one card per doubling** (`safetynet.test_diet`), found by its file name in every state.
Narrows 0004 and 0013 to this; 0012's plan picks the suites; 0034 and 0063 stand.

## Why
> подумай как в наш плагин внедрить минимавльно необзодимые тесты которые реально нужны что бы они
> не тратили кучу времени не росли как муравейник

Every Stop of an uncommitted turn ran the whole suite, though nothing reads its answer before a
commit or a push, and the gate blanked a project's `-n auto` with the rest of `addopts`.

## Rejected
- **Tests of the changed modules by import.** A guess at reach; a conftest bends them all.
- **A green from the card's tests.** A push would skip the suite on a part of it.
- **A config key, or a Tier A mark for the diet card.** The board is the mark.
- **No whole run after a push (0044).** Left as it stands.

## Cost accepted
A session that commits every turn runs the whole suite on every Stop; a test outside the card's
that the turn broke is met at the next commit or push. No xdist, no gain from `-n`. The CPU count
takes in the gate's own git calls during the run. No repair: no state changes shape.
