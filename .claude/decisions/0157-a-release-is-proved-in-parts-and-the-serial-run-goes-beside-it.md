---
title: A release is proved in parts, and the serial run goes beside it
paths: .github/workflows/release.yml,tools/run_tests.py,Makefile
date: 2026-12-01
---

## Decision
*"`make check` stays the local serial gate" is superseded by decision 0180: `make test` runs sharded, the serial run is `make test-serial`.*

**The release workflow tags after `gates` (`make check-gates`: every check but the suite) and
`suite` (8 matrix jobs of `make test-part PART=i/8`) pass.** `tools/run_tests.py --part i/N`
splits by test count alone, so every runner computes the same split; each part is then sharded
over its runner's CPUs. **`serial` runs `make test` in one process on the same commit, beside
the release, not before it**; red, it opens an issue naming the run. `make check` is
`check-gates test` and stays the local serial gate. Revises the line of RELEASING.md that put
the serial run before the tag.

## Why
> а кратно быстрее это нельзя делать?

v2.27.1's release ran 4365 tests in 1113s in one process, about nineteen minutes after every
merge, while the founder waited to update. The tag gates nothing users get: the marketplace
serves the default branch's `plugin.json`, tagged or not.

## Rejected
- **Dropping the serial run.** One process is the only place state leaking between tests shows.
- **Skipping CI on a tree that passed locally.** The commit a merge makes never met the
  pre-push hook; the tag would rest on nothing run on it.
- **A larger runner.** Money, and the serial run is one core whatever the runner.

## Cost accepted
A tag can stand on a commit whose serial run then fails; the issue says so, and the fix is a
patch release. Eight runners spend more minutes than one, in parallel.
