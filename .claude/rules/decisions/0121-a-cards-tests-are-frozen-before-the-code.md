---
title: A card's tests are frozen before the code, must fail first, and only the founder refreezes
paths: plugin/lib/claude_bestpractice/freeze.py, plugin/bin/claude-bp, plugin/bin/pre-tool, plugin/lib/claude_bestpractice/evidence.py, plugin/agents/planner.md, plugin/agents/implementer.md, plugin/agents/independent-reviewer.md
date: 2026-11-29
---

## Decision
**`claude-bp freeze <card> [tests]` records in Tier B, for this tree** (by its `.git` inode) **and
one card**: the named tests or those changed since the baseline, every file under `tests`, `test`,
`__tests__`, `__snapshots__`, `testdata`, `fixtures`, `e2e`, every runner file by name (`conftest.py`,
`pytest.ini`, jest/vitest/playwright/cypress configs…) by blob hash, written to git's objects; and
the pytest section of `pyproject.toml`, `setup.cfg`, `tox.ini` and `package.json`'s `jest` key by
section hash. Product code, `go.mod` and the rest of those files are not frozen.
**Only over tests that fail now**: each pytest/go test fails, a collection error counting only as
an import of what the project's own package lacks (`undefined:` in go). `--refactor`: each passes,
and no product file changed since the baseline. Other runners' tests are frozen, not run.
**`pre-tool` refuses any write to, or a removal over, a frozen path, and a new runner file**; a
section file only when the write changes its section. One Tier B read per write; nothing hashed but
a section file being written. **The Stop gate's verdict over a moved freeze is a refusal**, and
`claude-bp verify` clears nothing then. **Only `+refreeze` lifts or replaces it**, spent on use;
`--restore` puts the frozen bytes back. The independent reviewer is told the rigging shapes.

## Why
> Тесты нельзя подогнать. Замораживается до кода, в своём worktree … Перезаморозка только твоим
> словом. Ревью ловит подгонку: `TESTING`, `PYTEST_CURRENT_TEST`, моки своего пакета,
> `dependency_overrides`.

The implementer role (0118) was told its tests were frozen; nothing froze them.

## Rejected
- **Jest/vitest runs.** The repository's `make ci` answers for them; their config is frozen.
- **Coverage of the changed lines for a refactor.** Unknown before the code, and coverage.py is
  not the plugin's to require; the baseline-only rule stands in.
- **Freezing `go.mod`.** A dependency is product work.

## Cost accepted
A shell line that writes a section file is refused, since its effect is unknown before it runs.
A script writing through no line `pre-tool` reads is caught only at the Stop. No repair: no state
existed before.
