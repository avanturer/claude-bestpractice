---
title: Lite is the default profile, and full is a clone's explicit pin
paths: plugin/lib/claude_bestpractice/config.py,plugin/lib/claude_bestpractice/quick.py,plugin/bin/claude-bp-mod,plugin/bin/claude-bp-doctor,tests/helpers.py
date: 2026-12-12
---

## Decision
Amends 0197's default clause (card 0266, release 3.6.0). **A clone runs lite unless its Tier B
`profile.json` holds `{"profile": "full"}`**: `config.profile` returns `full` for that and `lite`
for no file, a file that does not parse, or any other name; `quick.lite` reads it the same way
(False only outside a repository, where there is no clone). `claude-bp profile full` is the pin, on
the founder's line as before (0197). fuddy and this plugin's own repository are pinned full by the
founder. `claude-bp-mod` with no repository answers with lite's list (the same as full's).
The suite's fixture repository (`tests/helpers._built_repo`) is pinned full, so a test of full keeps
testing full and a test of lite writes lite, as it did. The doctor's throwaway repository is pinned
full too: it proves the gates that fire, and under lite the Stop judges nothing.

## Why
The founder, 12.12.2026: «раз плагин установлен локально везде то пусть по умолчанию всегда включен и
работает лайт режим», «оставь для фуди только фул», «и сам плагин где мы тут работаем». Measured the
same day: of 12 clones on this machine 2 had `profile.json` (both lite) and 10 had none, so ran full
by default; after this they run lite unless pinned.

## No repair
A clone without the file reads lite at its next hook call: the profile is read at every call, so
there is no state to move. A clone that must stay full is pinned by `claude-bp profile full`. A clone that
ran full keeps the pre-push hook setup wrote then, and it is not deleted: under lite its calls into
the plugin, `claude-bp-ci green-covers-tree` and `run --push`, answer 0 at once, so a push runs no
check. The pin itself is carried through `claude-bp-reindex` (`store.CARRIED`), the one path that
empties Tier B; the reset of a clone older than its repairs drops named files only.

## Rejected
- **A repair writing `full` into every clone with no file**: it would keep the old default and undo
  the founder's word for the 10 clones it names.
- **Keeping "no file is full" and pinning lite everywhere**: needs a write into every clone, and a new
  clone would start full.
