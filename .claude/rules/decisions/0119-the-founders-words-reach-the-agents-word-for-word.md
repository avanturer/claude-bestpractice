---
title: The founder's words reach the agents word for word, and a dialog asks three at most
paths: plugin/lib/claude_bestpractice/verbatim.py, plugin/bin/prompt-capture, plugin/bin/subagent-brief, plugin/bin/checkpoint, plugin/lib/claude_bestpractice/plan.py, plugin/lib/claude_bestpractice/founder.py, plugin/bin/pre-tool, plugin/skills/founder-defaults/SKILL.md
date: 2026-11-29
---

## Decision
**Every message of the founder's is kept whole** (`verbatim.keep`, from `prompt-capture`): scrubbed
by `redact`, in Tier B, one file per chat by harness id, 20,000 characters a message and 200,000
a chat, the opening request never the one dropped. The 600-character task statement stays as the
board and drift refusals quote it. Not a block the harness wrote; a chat silent 14 days goes,
and a purge of Tier B keeps the rest (`store.CARRIED_DIRS`).
**An agent that makes or judges the work is told them** in its brief: up to 3,000 characters, the
newest first, then the opening request, numbered, with the file holding all. Not a fork, Explore,
`claude-code-guide`, or an agent that reads no tree (decision 0107). Repair 0056 starts a chat
already running from its task statement.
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
kept in part. Words said before the upgrade reach an agent only as the 600-character statement.
