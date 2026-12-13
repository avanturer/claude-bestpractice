---
title: The plugin, its marketplace and its repository are vibecode-bestway, and each old name is read where state or habit still carries it
paths: .claude-plugin/marketplace.json, plugin/lib/*/migrate.py, plugin/lib/*/store.py, install.sh, install.ps1
date: 2026-12-14
---

## Decision
One name everywhere, on the founder's word (card 0319): marketplace and plugin `vibecode-bestway`, repository
`avanturer/vibecode-bestway`, package `vibecode_bestway`, commands `vbw*`, environment `VIBECODE_BESTWAY_*`/`VBW_*`,
Tier A `.claude/vibecode-bestway/`, Tier B `<git-common-dir>/vibecode-bestway/`, 4.0.0. Reverses 0029's rejections.
Every old spelling still needed lives in `formerly.py` and is read, never written:
- **Tier B** moves by one rename, a repair that runs before anything reads the ledger it holds; unmoved, the old is read.
- **Tier A** is committed, so no repair moves it (0005): a tree holding only the old folder reads and writes there,
  and its session start says `vbw move-here`, shipped as work. What git never held follows the committed move itself.
- **`claude-bp*`** stay as aliases of their `vbw*` namesakes for the window 0168 gives a repair, then go by a card:
  committed docs and running sessions in consuming repositories type them.
- **Old environment names** the founder can set are read when the new one is unset, for the same window.
- **Readers of the plugin's own words** (refusal voice, inbox markers, enablement keys, pre-push hook marker, Codex
  launcher directory and role marker, status line script) accept every old spelling, with no expiry.
- **The marketplace** cannot be renamed in place: `renames` maps plugins inside one marketplace, Codex has no map.
  The machine moves once by `vbw move-install` (dry run first): it captures every switch, setting and data
  directory under the old ids, installs under the new, re-applies them, keeps a backup. `renames` maps
  `claude-bestpractice` and `bestpractice` to `vibecode-bestway`.

## Why
State is found by its name: committed Tier A, the ledger git never holds, Tier B and the pre-push hook per clone,
settings and data directories per machine, user hooks in Codex. Renamed and not read, each is lost silently: a
config read as defaults, our own hook displaced and the old one chained, Codex running an old copy or no gate.

## Rejected
- A symlink from the old Tier B folder: Windows needs a junction, and `vbw move-install` refuses while a chat on
  the old copy is live, so no old writer is left to need it.
- Keeping the marketplace name: the founder chose one name everywhere.
- Rewriting committed files from a repair: 0005; the session ships them.
- Dropping the old command names at once: every committed `claude-bp-plan …` line would fail.

## Cost accepted
One command on the machine with no chat open, one pull request per consuming repository; old ids in `formerly.py` for good.
