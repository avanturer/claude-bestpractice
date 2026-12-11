---
title: A test is a promise a behaviour must not break, and a test another subsumes may go
paths: plugin/agents/planner.md,plugin/agents/implementer.md,plugin/agents/independent-reviewer.md,plugin/bin/subagent-brief
date: 2026-12-11
---

## Decision
1. planner.md and implementer.md define a test: a promise a behaviour must not break. Written only with
   the behaviour a caller relies on and the plausible bug named; it asserts what a caller observes, not
   wording; existing tests are searched and extended first; the cheapest layer that shows it; one
   regression test per fixed bug where the project has a test runner.
2. The implementer no longer adds tests only in new files: it extends an existing file of the behaviour
   first, and never changes, extends or deletes a frozen file. The planner's acceptance tests stay in a
   new file, because the freeze needs it: `freeze._judge` runs each named file whole and
   `_not_failing` refuses it while any test in it passes, and the record keeps blobs by file
   (`_record` `paths`). Card 0079 (freeze single tests) stays parked; a criterion an existing test
   already shows is mapped to that test instead of a new one.
3. independent-reviewer.md: a test deleted or merged into another is not weakened where a kept test
   subsumes it, shown by per-test coverage or a mutation run; without that showing it is.
4. Under lite (amended 12.12) the implementer is told one more line at SubagentStart (`LITE_TESTS` in
   `subagent-brief`, after the carried-tree line, no new mechanism): a feature in a project with no
   test runner (only a build, or nothing, as an ML repository of notebooks and src/) gets no failing
   test first, the build, or a smoke run where one exists, is its check; a fixed bug keeps its one
   regression test where a runner exists. Full and every other kind are briefed as before.

## Why
Measured 11.12: tests are 1.37x the plugin's lines; test files went 121 -> 342 in 14 days, 210 of them
one-card files holding 39% of test lines. The "new files" wording made every card a file. External:
a one-paragraph test definition cut agent-written test counts 20-37% with no mutation-score loss,
while a count cap cut ~5%.
Lite, 12.12: an independent replay of three recorded lite chats (ror2_mods 06d4705e, 5,470 pre-tool
calls; the you_kassa hackathon 4028d48c, 1,947; mtc hw2, 611) through current lite gave 0 refusals and
0 Stop blocks; pre-tool cost a mean 231-274 ms a call (Python start 23 ms of it). A mod or a
competition's only runner is its build: a failing test first there is a harness built for one card.

## Rejected
- **A test-count cap**: ~5% fewer tests, and a cap drops the wrong ones.
- **Freezing single tests (card 0079)**: grows the freeze with no case that needs it; a new file per
  card's acceptance tests is all the freeze asks.

## Cost accepted
An implementer's change to a test file the trunk had sends the merge to a reviewer at any size
(`freeze.changed_tests`), where a new file would not.
