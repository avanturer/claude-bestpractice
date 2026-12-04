---
title: make test runs the suite in shards; the serial run is make test-serial, beside the release
paths: Makefile,tools/run_tests.py,.github/workflows/release.yml
date: 2026-12-04
---

## Decision
**`make test`, and `make check` with it, runs the suite through `tools/run_tests.py`, one shard
per CPU, and records a pass on a clean tree as before.** The one-process run is `make test-serial`;
the release's `serial` job runs it beside the tag and opens an issue when red, which is where state
leaking between tests is caught. Supersedes decision 0157's "`make check` stays the local serial
gate"; the rest of 0157 stands (card 0142).

## Why
> а не тратим ли мы на это много времени и нельзя ли еще кратно быстрее

04.12: `make test` in one process took about 20 min, `make check` 19, 19.6, 22 and 21.5 min. The
same suite sharded: 1104 classes across 24 shards, 121 s.

## Rejected
- **Keeping `make test` serial and adding a fast target beside it.** That was `make test-fast`; the
  gate everyone ran stayed twenty minutes.
- **Dropping the one-process run.** It is the only place state leaking between tests shows.

## Cost accepted
A leak between tests is found after the merge, by the release's serial job, not before it; the
fix is a patch release.
