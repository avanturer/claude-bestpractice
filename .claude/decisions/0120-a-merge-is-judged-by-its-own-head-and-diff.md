---
title: A merge is judged by its own head and diff, and merges go one at a time
paths: plugin/lib/claude_bestpractice/mergecheck.py, plugin/lib/claude_bestpractice/pullrequest.py, plugin/lib/claude_bestpractice/ci.py, plugin/bin/pre-tool, plugin/bin/pr-opened, plugin/bin/subagent-brief
date: 2026-11-29
---

## Decision
*GitHub's head and checks, the base and the notes are gone (decision 0144).*

**At `gh pr merge`, `mergecheck.judge` reads the pull request's head and diff.** The suite passed
on the head's tree, not an earlier one. GitHub must have that head (`headRefOid`); **its checks
hold nothing**, failed, running or never started, `--auto` included: one note, no call more. The
branch holds `origin/<base>`, fetched now within a shared six seconds, a fetch out of time sent
SIGTERM so git drops its lock files. Past 100 logic lines (lock files, generated code, snapshots,
assets, docs and tests not counted), or into auth, routes, payments, SQL, env or migrations, it
needs an `independent-reviewer` started on this diff (`patch_of`: `git patch-id --stable` over
`git diff -U0`), recorded at SubagentStart. A forward-half DROP, TRUNCATE, or DELETE/UPDATE with
no WHERE before its `;` (in code, before its string literal ends) needs `+migration`, spent once
the merge has run; other data migrations are noted. **`+merge` keeps the diff it named**: a new
commit of the same diff keeps it, another diff asks again, revising 0023. **CI workflows,
Makefiles and runner configs** merge on a `+merge` after the refusal named them (0052). **One
lane per repository**, a Tier B lease the last gate takes, freed once the merge runs or 15 minutes
on. **The pre-push hook's checks run one per machine** under `fcntl.flock`.

## Why
> Проверка при мерже по факту diff… Обязателен зелёный локальный `make ci` на последнем коммите
> PR… Мержи идут по очереди… Твоё согласие сохраняется при перебазировании без изменений кода.

> мы вообще не должны упираться в github action мы же все локально всегда делаем

Review recall is ~60% under 50 lines, ~26% past 1000. Five billing-refused jobs read as `failed`
past a three-read allowance; a quote and a comma ended an UPDATE, holding 20 of fuddy's 248 SQL
migrations; three context lines re-asked the word on a clean rebase.

## Rejected
- **A new literal for CI files.** The finding path is already theirs.
- **Waiting at merge for a finished review.** No SubagentStop is hooked; the start is the fact.

## Cost accepted
A merge whose result never comes, or that the harness declines after the gate, holds the lane
15 minutes. `+migration` is asked again at merge after the write. `make ci` typed by hand and the
Stop gate's runs are not serialised. A red GitHub check is not read before a merge.
