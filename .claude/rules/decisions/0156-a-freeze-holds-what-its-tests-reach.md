---
title: A freeze holds what its tests reach
paths: plugin/lib/claude_bestpractice/freeze.py,plugin/lib/claude_bestpractice/migrate.py
date: 2026-12-01
---

## Decision
**A freeze holds its acceptance tests, the helpers, fixtures and test files they import or name**
(followed through each), **what each owns by convention, the conftests pytest loads for them, and
the runner files and sections** (`freeze.reached`, `freeze._frozen_set`), each reference resolved
where the code holding it would open it. Python by `ast` as Python finds a module (bare names in
`pytest_plugins` and `import_module('x')` too); TS/JS imports relative, through the nearest
`tsconfig`/`jsconfig` `paths`/`baseUrl` and a plain-JSON jest `moduleNameMapper`, else as a path. A
named path from the file's directory and each one above it up to the root; a bare file name only
beside the file or in its `fixtures`/`testdata`. By convention: its jest and syrupy snapshots, Go's
`testdata/` beside a `_test.go`, `.golden` files named for it. A directory named in the file's own
tree is held whole unless the file names a file in it or a glob matching in it: then those. What
cannot be read statically (a module or path built at run time, an unmapped alias) holds the file's
own directory tree minus what lies beside a test this freeze does not hold. Reached files are held
changed or not; nothing else in a test directory is, and product code never. Revises 0126 and
0148. Repair 0069 recomputes standing freezes with the same functions, only lets go, and leaves a
freeze whose held files moved as it is.

## Why
#455: card A's freeze held card B's untracked helper and a closed card's. The first fix matched a
path by its suffix anywhere, holding B's `tests/b/fixtures/data.json` for A again, and held less
than the sweep through aliases, conventions, directories and run-time paths.

## Rejected
- **Holding only the named files**, or **matching a path by its suffix**: too little, then B's.
- **Falling back to every test directory**: the sweep of #455.

## Cost accepted
A path from configuration, a `jest.config.js` or a `tsconfig` `extends` is held only if named. A
run-time path holds the test's own tree, another card's helper in a subdirectory with no test
among it. A directory named by a common word inside the test's tree is held whole.
