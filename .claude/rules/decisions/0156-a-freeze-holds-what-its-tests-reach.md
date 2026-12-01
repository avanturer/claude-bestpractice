---
title: A freeze holds what its tests reach
paths: plugin/lib/claude_bestpractice/freeze.py,plugin/lib/claude_bestpractice/migrate.py
date: 2026-12-01
---

## Decision
**A freeze holds its acceptance tests, the helpers, fixtures and test files they import or name**
(followed through each), **what each owns by convention, the conftests pytest loads for them, and
the runner files and sections** (`freeze.reached`, `freeze._frozen_set`), each reference resolved
where the code holding it would open it. Python by `ast`: modules as Python finds them (bare names
in `pytest_plugins`, `import_module('x')`), paths built from `__file__`, or from a root imported from another
file (`from helpers import REPO_ROOT`), evaluated statically (`ROOT / 'plugin'` is a named path). TS/JS imports relative, through the nearest `tsconfig`/
`jsconfig` `paths`/`baseUrl` and a plain-JSON jest `moduleNameMapper`, else as a path. A named
path from the file's directory and each one above it to the root; a bare name only beside the file
or in its `fixtures`/`testdata`. By convention: jest and syrupy snapshots, Go's `testdata/`,
`.golden` files named for the test. A static directory listed (`iterdir`, `glob`) holds what is
listed. **No directory is held whole for a reference no reading resolves**: a loader joining a
run-time name onto a static directory (`FIX / name`) holds the files there whose name, stem or
path below it a reached file spells as a string. A test file imported is held only in a test
directory or beside a frozen test; product code never, whatever its name. Revises 0126 and 0148.
Repair 0069 recomputes standing freezes with the same functions, only lets go, and leaves a freeze
whose held files moved as it is.

## Why
#455: card A's freeze held card B's untracked helper and a closed card's. Matching a path by its
suffix, and holding a test's whole tree for a run-time path, held B's fixtures for A again; a
test-shaped import froze `testcount.py`.

## Rejected
- **Holding only the named files**, or **matching a path by its suffix**: too little, then B's.
- **Holding a tree or a directory for what cannot be resolved**: the sweep of #455.

## Cost accepted
A file reached by a name computed at run time (`load(case)` over a parametrized list built in
code), a module imported by a computed name, an alias nothing maps, a path from configuration, a
`jest.config.js` or a `tsconfig` `extends` is not held. A loader matches by name, so card B's
`a.json` in a directory A's loader opens is held when A spells `'a'`. A name holds at most
32 static paths (`MOST_PATHS_A_NAME`), the first by sort.
