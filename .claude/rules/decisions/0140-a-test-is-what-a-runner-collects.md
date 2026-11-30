---
title: A test is what a runner collects by its default naming, asked of one classifier
paths: plugin/lib/claude_bestpractice/testcount.py, plugin/lib/claude_bestpractice/freeze.py, plugin/lib/claude_bestpractice/reviewrules.py, plugin/lib/claude_bestpractice/safetynet.py, plugin/lib/claude_bestpractice/mergecheck.py, plugin/lib/claude_bestpractice/evidence.py, plugin/lib/claude_bestpractice/onboard.py, plugin/lib/claude_bestpractice/config.py
date: 2026-11-30
---

## Decision
**Whether a path is a test is asked of `testcount.a_test_path(relpath, ctx=None, support=True)`,
and of nothing else**: the count, the freeze's acceptance tests and product snapshot, the review's
test-only checks, the merge's route and risky places, the safety net, onboarding, the evidence
gate's exemptions, the credential scan's test files and the pytest detection. **A test is a file
a runner collects by its default naming, read on whole path components** (`runners_of` names
which): pytest's `python_files` (`test_*.py`, `*_test.py`, as its `fnmatch_ex` matches),
unittest discovery's `test*.py` over module names (Django's runner: `tests.py`), nose's
`testMatch` (`foo_tests.py`), Jest's `__tests__/` and `*.test.*`/`*.spec.*` (Vitest's and
Playwright's inside it), `node --test`'s names and `test/`, Cypress's `*.cy.*`, RSpec's
`spec/…_spec.rb`, minitest's `test/…_test.rb`, Cargo's `tests/`, Surefire's includes, and the go
tool's, PHPUnit's, ExUnit's and dart's suffixes. **With `ctx`, the tree's own pytest
`python_files` replaces pytest's default**, read from the file pytest takes first by
`freeze.runner_section` (the freeze's grammar reader, given a section) and again when a config file
moves. No other runner's configuration is read. **With `support`, a file in a directory a runner
collects from is its tests' support** (`tests`, `test`, `spec`, Jest's `__tests__`,
`__snapshots__`, `__mocks__`, `e2e`, `cypress`, `testdata`, SwiftPM's and .NET's `Tests`/`Test`
and `*.Tests`), and so is every `conftest.py`. The freeze asks without support and keeps
`TEST_DIRS` for what it freezes as support. Revises the classifier named in 0133 (`a_test_path`,
TODO 0047) and 0138 (`is_test_file`).

## Why
> в целом в плагине не должно быть костыля

> продолжай все дальше чинить до полного конца и не уходи в костыли и бесконечные исправления костылей

Five lists of examples answered the one question and disagreed: `spec/models/user_spec.rb` was a
test to the merge route and not to a freeze, `src/FooTest.java` to the merge route and not to the
review, `config/latest.py` was a test to onboarding, and a `python_files = check_*.py` suite was
product code to all of them. Held to pytest, unittest and `node --test` themselves on generated
names (`tests/test_one_test_classifier.py`), the rules agree with each runner exactly.

## Rejected
- **One regex of test-shaped names.** It is the list of examples this replaces.
- **Reading jest, vitest and mocha configuration.** Their files are mostly code, which a gate does
  not run; the founder asked for no rocket science, and their defaults cover what is common.
- **`testpaths` narrowing what a test is.** It says where a run looks, not what a test is called.

## Cost accepted
A project that renames its JavaScript tests by `testMatch` has them read by the defaults. nose's
`testMatch` is the only rule found that collects `foo_tests.py`, and with it `run_tests.py` reads
as a test. .NET's real rule is the Test SDK in a `.csproj`; its templates' directory names stand
in. A freeze standing at the upgrade has the files the runners now call tests taken out of its
product snapshot (repair 0063).
