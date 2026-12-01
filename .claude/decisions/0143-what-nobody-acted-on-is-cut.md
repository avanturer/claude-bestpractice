---
title: What nobody acted on is cut, each gate reads its own fact, and decision numbers come from one counter
paths: plugin/lib/claude_bestpractice/safetynet.py, plugin/lib/claude_bestpractice/projectfiles.py, plugin/lib/claude_bestpractice/numbering.py, plugin/lib/claude_bestpractice/board.py, plugin/lib/claude_bestpractice/migrate.py, plugin/lib/claude_bestpractice/skilluse.py, plugin/bin/session-start, plugin/bin/claude-bp, plugin/bin/claude-bp-knowledge, plugin/bin/evidence-gate
date: 2026-11-30
supersedes: 0081, 0123
---

## Decision
**No stage.** `stage.py`, its ratchet, `stage_override` and the board's stage line are gone. The
migration and `+release` gates always apply: each reads its own fact, a migration file
(`projectfiles.is_migration_path`) or a promoting command. **The clean-checkout re-run is gone**
(`clean_rerun`): it doubled every Stop's suite for a class the pull request's CI already runs on a
clean checkout. **The safety net** (0122) files a card where what the piece guards is in the
repository: semgrep and gitleaks for a backend, website or app, 401 and smoke for a web backend,
migrations where `projectfiles.migration_dirs` finds a directory. **The skill check**
(`skillcheck`, its cards and board line, the dated-skill and gone-skill notices) is gone;
`claude-bp skills` lists. **The spend fuse** (`fuse.py`, its ladder, `spend --fuse`) is gone;
`claude-bp spend` keeps its numbers. **Board notices nobody acted on are gone**: AUTO MODE REFUSED
and the `permission-denied` hook that fed it, the founder's dead allow rules (`claude-bp policy`
names them), the checkbox-document count (`claude-bp-plan adopt` lists them). GIT CANNOT SEE is said
once per clone. **Decision and attempt numbers come from a Tier B counter per kind**
(`numbering.next_number`, under its lock), kept above the highest number in every tree and on the
trunk; `claude-bp-knowledge decision "<title>"` writes a record under it. Repair 0064 removes the
state the cut features left. Revises 0099, 0110, 0115, 0122.

## Why
> а не думал ли ты что то прям отключить например баганное что невохможно универсально настроиь или селать это максимально простым и только для самого важного

> Гейты с нулём настоящих срабатываний: выключить по умолчанию или удалить.

Thirty days of this machine: the stage line was injected 342 times and used 0 times, and read fuddy,
with payments and migrations, as a prototype; the skill check's findings on others' skills were false
and none was acted on; the fuse never stepped. Every merge of parallel work renumbered decisions.

## Rejected
- **Stage behind a switch.** A switch nothing needs is a second thing to keep true.
- **The clean re-run always.** Double the slowest thing each Stop does, on a shared machine.
- **Locking only around writing the file.** A number taken by hand in another tree still collides;
  the counter is seeded from what every tree and the trunk hold.

## Cost accepted
A file that only a clean checkout lacks is found by CI, not at Stop. A gap in the numbers is left
where a counter number was taken and no file written.
