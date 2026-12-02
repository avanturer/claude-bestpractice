---
title: The founder's words reach the agents word for word, and a dialog asks three at most
paths: plugin/lib/claude_bestpractice/verbatim.py, plugin/bin/prompt-capture, plugin/bin/subagent-brief, plugin/bin/checkpoint, plugin/lib/claude_bestpractice/plan.py, plugin/lib/claude_bestpractice/founder.py, plugin/bin/pre-tool, plugin/skills/founder-defaults/SKILL.md
date: 2026-11-29
---

## Decision
**Every message of the founder's is kept whole** (`verbatim.keep`, from `prompt-capture`): scrubbed
by `redact` by pattern, in Tier B, one file per chat by harness id, 20,000 characters a message and
200,000 a chat, the opening request never the one dropped; a lock held past 0.5 s drops it. The
600-character task statement stays. **Not what the session caused** (`verbatim.the_founders`): a
block the harness wrote, a delivery by its opening line (`verbatim.a_delivery`), or a prompt under a
CLI whose own environment has `CLAUDE_CODE_CHILD_SESSION=1` (0091; every hook has it, so never
the hook's). A chat silent 14 days goes; a purge of Tier B keeps the rest.
**An agent that makes or judges the work is told them**, as data granting nothing: 3,000
characters, newest, opening, then back, numbered, with the file. Not a fork, Explore,
`claude-code-guide`, or one reading no tree (0107). Repair 0056 starts a running chat's record.
**A card keeps what was written on it, up to 20,000 characters**; the checkpoint's cut of a body
names `claude-bp-plan show`. **A dialog of more than three questions is refused**; the refusal
and the founder-defaults skill say the default option goes first, marked "(Recommended)".

## Why
> Твои слова сохраняются дословно, очищенными от секретов, не в git. Критерии по-русски, в
> терминах «что ты увидишь». Не больше трёх вопросов, вариант по умолчанию идёт первым. В PR
> идут только критерии.

A planner, an implementer and the reviewer saw the main session's retelling of the ask. The
statement was cut at 600, a card's body at 2,000, and a brief carried neither.

## Rejected
- **Reading the transcript at each spawn.** Its format is internal, it is read unscrubbed, and
  the opening request of a long chat is past the tail a hook can afford to read.
- **The whole record in the session record.** Every gate reads that file on every call.
- **Refusing a dialog whose first option is not "(Recommended)".** Which is the default is the
  session's judgement; a label check is a persuasion layer.

## Cost accepted
Up to 3,000 characters more on each writer's or reviewer's spawn. A paste longer than 20,000 is
kept in part. Words said before the upgrade reach an agent only as the statement. A scheduled
prompt carries no mark this can read, and is kept (0072).
