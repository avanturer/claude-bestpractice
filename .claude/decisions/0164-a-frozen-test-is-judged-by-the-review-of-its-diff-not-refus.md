---
title: A frozen test is judged by the review of its diff, not refused at write
paths: plugin/lib/claude_bestpractice/freeze.py,plugin/lib/claude_bestpractice/mergecheck.py,plugin/lib/claude_bestpractice/founder.py,plugin/lib/claude_bestpractice/config.py,plugin/lib/claude_bestpractice/migrate.py,plugin/bin/pre-tool,plugin/bin/pr-opened,plugin/bin/claude-bp,plugin/agents/planner.md,plugin/agents/implementer.md
date: 2026-12-01
supersedes: 0121, 0126, 0127, 0148, 0156
---

## Decision
**`claude-bp freeze` stays**: the acceptance tests must fail before the code (a refactor's pass on
the baseline), and each one's blob is kept in Tier B, per tree and card. **Nothing is refused at
write, and `+refreeze` is gone**, with `--lift`, `--restore`, the amend window, the walk of what a
test reaches (`reached`/`_Walk`) and the Stop's verdict over a moved freeze. **The merge asks an
`independent-reviewer` at any size** when the diff (`mergecheck._tests_changed`,
`freeze.changed_tests`) changes or deletes a test the merge-base had, holds a test frozen on its
branch other than by its blob or not at all (deleted, renamed), touches a runner's file by its
name (`frozen_by_name`: `conftest.py`, `pytest.ini`, `pytest.toml`, `vite.config.*`,
`vitest.workspace.*`, `cypress.config.*`, `.mocharc*`, `karma.conf.*`, …), or moves a runner's
section by `section_hash` (`pyproject.toml`, `setup.cfg`, `package.json` jest). What
`decides_green` names (conftest, CI, Makefile) needs the founder's word besides. The reviewer's brief carries the command that shows those changes, never
their text, and asks whether a test is weakened (an assert loosened, parameters narrowed, a skip
or xfail, the project's own package mocked, a branch on `TESTING`/`PYTEST_CURRENT_TEST`); a
weakened test is a blocking finding, which holds the merge (0161). **A freeze is made on a
branch**: on the trunk or a detached HEAD `claude-bp freeze` refuses, as no merge would read it.
**It lives until its branch merges**, by this gate (`mergecheck.after_the_merge`) or elsewhere,
GitHub's page or `--auto` (`pullrequest.reconcile`), both through `freeze.merged`; withdrawing
its card ends it. No repair: a lifted record is skipped wherever records are read. Repairs 0060,
0063, 0067 and 0069 are deleted.

## Why
The refusal guarded the tests by the paths a write named, so it had to know every file a test
could reach, every shell spelling of a write, and when the founder's word lifted it: 2374 lines of
`freeze.py` and repairs for each shape it took, and a word the founder had to give mid-turn. The
merge already needs a reviewer's verdict naming the diff it takes (0161); a changed test is one
more fact on that route. 0158 rejected "Leaving it to the model"; here the model does not judge
itself: an independent reviewer judges, and the merge gate blocks on its finding.

## Rejected
- Keeping the write refusal beside the review: two guards of one thing, the larger one the one
  that misfires.
- Handing the reviewer the diff text: a test change can run past the brief's budget; the command
  is always short.

## Cost accepted
Before the merge, the Stop counts green on a weakened test. The merge is where it is caught.
