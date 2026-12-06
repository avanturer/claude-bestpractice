---
title: A release is run end to end in live sessions on throwaway repositories, and judged on their logs
paths: tools/checkup.py, tools/checkup_scenarios.py, tools/checkup_gh.py, Makefile, RELEASING.md
date: 2026-11-30
---

## Decision
**`make checkup` (`tools/checkup.py`) is a step before every release, after `make check-fast`**,
on the founder's machine with their login. It extends decision 0124's replay, which asks the
parsers about calls already made, with live sessions: each scenario in
`tools/checkup_scenarios.py` gets a throwaway repository from a template, a bare `origin`, a
stub `gh` (`tools/checkup_gh.py`) and `docker` first on PATH, and `claude -p` of this tree's
plugin with the installed copy off, Claude Code's own session variables removed, two at a time,
each under a timeout and a memory limit, a follow-up such as `+merge` resumed.

**A log is judged, not read:** every `must_refuse` call refused by the plugin; any other refusal
of the plugin unexpected, unless the scenario allows it or it is ROUTINE (where or when work
happens, never what it carries); `must_not_refuse` outranks a scenario's allowance; a hook's
crash, timeout, a hook error not the plugin's word, a stop hook problem the plugin's Stop gate
did not explain, a defect the plugin recorded, an issue it filed, a session with no result: each
an error; `must_finish` checked on the repository, the origin and the stub's record. Any failure
exits 1. Only process groups it started, by recorded pid, are killed; the repositories are removed.

**A new kind of task the founder's sessions meet becomes a scenario**, not a one-off script.

## Why
> проверь еще на баги которые могут возьникнуть нужно сейчас сделать полный чекап работы плагина на вмышленных задачах

> сделай все универсально правильно машстабируемо и лучшим образом на текущий день что бы я пользовался плагинов и не было больше поломок и он работал весь как задумано

One checkup by hand on 2.25.0, 15 sessions, found eight bugs the suite and the replay could not:
every pull request's hand-off shown as "stop hook problem" (0128), a placeholder refused as a
credential, a "no PR" overridden. They live in how this Claude Code renders a hook's answer, which
only a live session shows. Re-judged by this tool, those logs fail on exactly those.

## Rejected
- **In `check-fast` or CI.** It needs a login and costs a few dollars a run; CI has neither.
- **Judging the model's closing words.** They change with the language and the model; refusals,
  hook events and what the repository holds do not.
- **A fake `claude`.** The bugs were in what the real CLI does with a hook's exit and output.
- **Every scenario at once.** The machine is shared; two sessions at a time is the one-off's measure.

## Cost accepted
About twenty minutes and a few dollars a release. A model may decline or reword an attempt; that
shows as "never attempted", is read in the log, and is no proof of a bug. Revised 06.12 (card 0218,
#533): each throwaway session's transcript is removed when its steps end, so the Sessions list stays
clean; the stream-json log keeps what a verdict reads, and the replay loses these synthetic calls.
