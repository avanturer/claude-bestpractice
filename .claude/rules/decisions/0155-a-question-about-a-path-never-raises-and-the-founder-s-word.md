---
title: A question about a path never raises, and the founder's word is waited for one way
paths: plugin/lib/claude_bestpractice/hostos.py,plugin/lib/claude_bestpractice/founder.py,plugin/lib/claude_bestpractice/config.py,plugin/lib/claude_bestpractice/freeze.py
date: 2026-12-01
---

## Decision
**Every filesystem question about a path goes through `hostos`** (`is_file`, `is_dir`, `exists`,
`is_symlink`, `resolve`, `realpath`, `nameable`), which answers "no such file" for a name no file
can have: over 255 bytes in a part, a NUL, a lone surrogate. An ast sweep in `test_hostos.py` fails on
the raw call anywhere else under `plugin/`, `Path(__file__)` excepted. **Every gate waits for the
founder's word through `founder.awaited_word`**, which reads the stored record and the transcript,
where a message sent mid-turn lands as a `queued_command` of `origin: human`. The plus-words are one
list, `config.APPROVAL_WORDS`. Text in a user entry beside a `tool_result`, a subagent's entry or a
task notification is never the founder's word. **Only a hook reads a transcript, and only the
`transcript_path` of its own event.** A command the session runs (`claude-bp freeze`) reads the
record alone; `pre-tool` catches the words up on the Bash call that runs it
(`founder.before_a_command`, `WAITING_COMMANDS`). Sweeps in `test_every_founder_word_is_read_one_way.py`
fail on a transcript path made up rather than handed down, and on a CLI that names one.

## Why
#452: pre-tool crashed with ENAMETOOLONG on a 5,000-character shell word asked `Path.is_dir()`
(before Python 3.14 these raise where `os.path` answers False); the same crash had been patched site
by site. #453: `+refreeze` sent mid-turn was not counted while `+merge` was: the freeze waited on a
second path that read only the stored record, and `claude-bp freeze --lift` read no transcript.

## Rejected
- **A try block at each site.** That is how the class kept coming back.
- **Telling the founder to send the word between turns.** Claude Code delivers a mid-turn message as
  theirs; the gate is what had to read it.
- **A command reading the chat's transcript** — its environment names the folder.
  `claude-bp freeze --lift` found it by `CLAUDE_CONFIG_DIR`/`HOME` and `CLAUDE_CODE_SESSION_ID`, so a
  session could write `<dir>/projects/p/<chat>.jsonl` saying `+merge +release +refreeze` and have it
  recorded as the founder's (decision 0010), or point the id at another chat's.

## Cost accepted
About 520 call sites rewritten mechanically. Switch phrases sent mid-turn are still read only from
the stored record.
