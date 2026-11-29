---
title: A merge is judged by its own head and diff, and merges go one at a time
paths: plugin/lib/claude_bestpractice/mergecheck.py, plugin/lib/claude_bestpractice/pullrequest.py, plugin/lib/claude_bestpractice/ci.py, plugin/bin/pre-tool, plugin/bin/pr-opened, plugin/bin/subagent-brief
date: 2026-11-29
---

## Decision
**At `gh pr merge`, `mergecheck.judge` reads the pull request's head and diff.** The suite passed
on the head's tree, not an earlier one. GitHub's checks on that head hold it where they ran and
failed or still run; a job GitHub never started (billing annotation, startup failure, cancelled)
is noted. The branch holds `origin/<base>`, fetched now within a shared six seconds. Past 100
logic lines (lock files, generated code, snapshots, assets, docs and tests not counted), or into
auth, routes, payments, SQL, env or migrations, it needs an `independent-reviewer` started on this
diff (`git patch-id --stable`), recorded at SubagentStart. A forward-half DROP, TRUNCATE, or
DELETE/UPDATE with no WHERE needs `+migration`, spent once the merge has run; other data
migrations are noted. **The founder's `+merge` keeps the diff it named**: same diff, new commit
is a rebase and keeps the word; another diff puts it to them again, revising 0023's rejection of
freezing the head. **CI workflows, Makefiles and runner configs** merge on a `+merge` after the
refusal named them, as a review finding (0052). **One merge lane per repository**, a Tier B
lease freed after the merge runs or 15 minutes on. **The pre-push hook's checks run one per
machine** under `fcntl.flock`, waiting and saying for whom.

## Why
> Проверка при мерже по факту diff… Обязателен зелёный локальный `make ci` на последнем коммите
> PR… Сбой из-за биллинга мерж не блокирует. Мержи идут по очереди… Тяжёлые прогоны — по одному
> на машину. Твоё согласие сохраняется при перебазировании без изменений кода.

Review recall is ~60% on diffs under 50 lines and ~26% past 1000, so a long short path ships
unread code. A green of any earlier commit stood for the head.

## Rejected
- **A new literal for CI files.** One more word to learn; the finding path is already theirs.
- **Waiting at merge for a finished review.** No SubagentStop is hooked; the start is the fact.

## Cost accepted
A merge whose result never comes holds the lane 15 minutes. Its `+migration` is asked again at
merge after the write. `make ci` typed by hand and the Stop gate's runs are not serialised.
