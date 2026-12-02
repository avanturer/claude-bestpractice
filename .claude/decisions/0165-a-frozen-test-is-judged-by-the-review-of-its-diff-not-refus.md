---
title: A frozen test is judged by the review of its diff, not refused at write
paths: plugin/lib/claude_bestpractice/freeze.py,plugin/lib/claude_bestpractice/mergecheck.py,plugin/lib/claude_bestpractice/pullrequest.py,plugin/lib/claude_bestpractice/founder.py,plugin/lib/claude_bestpractice/config.py,plugin/lib/claude_bestpractice/migrate.py,plugin/bin/pre-tool,plugin/bin/claude-bp,plugin/agents/planner.md,plugin/agents/implementer.md
date: 2026-12-01
supersedes: 0121, 0126, 0127, 0148, 0156
---

## Decision
**`claude-bp freeze` stays**: tests fail before the code (a refactor's pass on the baseline), each
one's blob kept in Tier B per tree and card. It refuses on a detached HEAD, and on the trunk under
`protect_trunk`: no merge would read it. **Nothing is refused at write; `+refreeze` is gone**,
with `--lift`, `--restore`, the amend window, `reached`/`_Walk` and the Stop's moved-freeze
verdict. **The merge asks an `independent-reviewer` at any size** (`freeze.changed_tests`) when
the diff changes or deletes a test the merge-base had, holds a test frozen on its branch, or one of
any branch its diff or its commits change or delete, other than by its blob or not at all, touches a runner's file by name (`frozen_by_name`), or moves a
runner's section (`section_hash`: `pyproject.toml`, `setup.cfg`; `package.json` jest, mocha,
`test*` scripts). What `decides_green` names needs the founder's word besides. The brief carries
the command that shows the changes, not their text, and asks whether a test is weakened (assert,
parameters, skip/xfail, the project's own package mocked, `TESTING`/`PYTEST_CURRENT_TEST`): a
blocking finding, which holds the merge (0161). **A freeze lives until `pullrequest.settle`
records its pull request merged**, here, on GitHub's page or by `--auto` (`freeze.merged`);
withdrawing its card ends it. No repair: a lifted record is skipped where records are read.
Repairs 0060, 0063, 0067 and 0069 are deleted.

## Why
The refusal guarded tests by the paths a write named, so it had to know every file a test could
reach, every shell spelling of a write, and when the founder's word lifted it: 2374 lines of
`freeze.py`, a repair per shape, and a word given mid-turn. The merge already needs a verdict
naming its diff (0161); a changed test is one more fact on that route. It is not left to the
model: an independent reviewer judges, and the merge gate blocks on its finding.

## Rejected
- The write refusal beside the review: two guards of one thing, the larger one misfiring.
- The diff text in the brief: it can run past the budget; the command is always short.

## Cost accepted
Before the merge, the Stop counts green on a weakened test. A frozen test never committed and then
renamed or deleted is not seen by the merge; the Stop still runs the tests its card holds.
