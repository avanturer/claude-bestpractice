---
title: A run's outcome is its runner's own summary, and a runner's config is read by its file's grammar
paths: plugin/lib/claude_bestpractice/evidence.py, plugin/lib/claude_bestpractice/freeze.py, plugin/lib/claude_bestpractice/migrate.py
date: 2026-11-30
---

## Decision
**What a run the gate could not drive says it did is read only from lines that are, whole, a
runner's summary in that runner's grammar** (`evidence._runner_outcome`): pytest's last line,
unittest's `Ran N tests in` with the `OK`/`FAILED (…)`/`NO TESTS RAN` after it, node:test's
closing `tests`…`fail` block, mocha's `N passing (…)` block, jest's and vitest's `Tests` line
over their suites/files line, cargo's `test result:`, go's package and top-level `--- PASS/FAIL`
lines. Every summary found is one run's and they add up. None found is **outcome unknown**:
allowed unverified, never green, as before. Runs the gate drives keep their reports (pytest
`--junitxml`, `go test -json`; the freeze's pytest `--junitxml`).
**A freeze stamps what the runner's part of a shared config says** (`freeze.section_hash`):
`tool.pytest` of `pyproject.toml` by `tomllib`, the pytest section of `setup.cfg`/`tox.ini` by
`configparser` as pytest's reader takes it, `package.json`'s `jest` by `json`, each hashed as
canonical JSON. What the grammar cannot read is hashed whole, and so is `pyproject.toml` below
Python 3.11. `vite.config.*` is a runner's file, frozen whole as the other runner configs are.
Decisions 0121 and 0126 otherwise stand. Repair 0060 re-stamps the freezes standing at the upgrade.

## Why
> в целом в плагине не должно быть костыля

An exit-0 run that logged "INFO upstream: gave up after 3 errors" before "50 passed" was read as
3 failures in 53 tests and refused as a swallowed status: any "N errors" anywhere counted. And a
`[tool]` table carrying `pytest.ini_options.addopts = '--deselect …'`, or the same dotted key at
the top, hashed as the frozen section did, so a deselected acceptance test went unseen, while a
comment inside the section moved the freeze; a vitest `test:` block in `vite.config.ts` was not
frozen at all.

## Rejected
- **Only the last summary line.** `pytest a; pytest b` behind a swallowed status would then hide
  the first run's failure; adding every run up errs toward a refusal, the recoverable side.
- **Requiring JUnit from a project's own command.** The gate cannot add a flag to `make test`.
- **A TOML or JS parser vendored for 3.9 and 3.10, or for vite.** Standard library only.

## Cost accepted
A test that prints a line exactly in a runner's summary grammar (pytest `-s`, or any stdout under
unittest) is counted as a run. A summary cut out of the 25-line tail is not read. jest, vitest,
mocha, cargo and go are read from their sources' formats, not run here; vitest's `Errors` line
is not read. Below 3.11 any edit to a frozen `pyproject.toml` moves the freeze, and so does any
edit to `vite.config.*`. A vite config changed between a freeze and the upgrade is stamped as
it stands.
