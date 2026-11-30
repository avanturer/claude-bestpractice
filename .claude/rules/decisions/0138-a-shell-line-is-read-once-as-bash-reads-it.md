---
title: A shell line is read once, as bash reads it, and every gate asks that reading
paths: plugin/lib/claude_bestpractice/shellcmd.py, plugin/bin/pre-tool, plugin/lib/claude_bestpractice/vouch.py, plugin/lib/claude_bestpractice/gitpolicy.py, plugin/lib/claude_bestpractice/pullrequest.py, plugin/lib/claude_bestpractice/hookio.py
date: 2026-11-30
---

## Decision
**One model of a shell line (`shellcmd.parse`) is what every gate reads.** It reads the line as
bash's parser does and hands back, per simple command, its words (the text brace expansion
starts from, `$'…'` decoded and backslash-newlines gone; the argument quote removal leaves; whether
an expansion only the shell can fill in is in it), its redirections with their targets, each
heredoc's document and whether bash expands it, and the text of every line run inside (a
substitution, a process substitution, an expanded document). A shell's `-c` string, `eval`'s
words and a document a shell reads are judged as lines where they run (`lines_run_by`). Brace
expansion is bash's exactly, and its cost is the line's, not each word's.

It replaced: the `shlex` lexer with its quote and descriptor marks; the regex readers of heredocs,
substitutions and documents inside `$(…)`; `plain_quoting`; the state gate's typed-word map and
`_SHELL_WORD`; the brace reader's KNOWN differences. The same card put each kind of knowledge in one
place: what only reads (`shellcmd.READ_ONLY`, `GIT_READS`, `DOORS`, `only_reads`, sed's and awk's
own script grammar, checked against their `--sandbox`), what stands in front of a program
(`shellcmd._WRAPPERS`), what a line stages (`git add --dry-run`), what a gh alias runs (gh's own
table), and where a call is judged (`hookio.judged_at`, decision 0124).

## Why
> в целом в плагине не должно быть костыля

> продолжай все дальше чинить до полного конца и не уходи в костыли и бесконечные исправления костылей

Three reviews of PR #429 each found lines reaching the plugin's state through a reader that was not
bash's: two words with one unquoted form, a bare `$(…)`, `$'\''`, a backslash-newline inside a
brace, a shell's `-c` line, a document a shell reads. Every fix written from the example was one
spelling short of the next. Each model is now checked against bash itself on seeded random lines
(`tests/test_parsers_agree_with_bash.py`), with no known difference left.

## Rejected
- **Fixing each reader where the review found it.** Four readers of one line disagreed with each
  other as well as with bash; a fix to one left the others.
- **A wrapper list per gate.** `exec`, `setsid` and `ionice` were each on one list and not another.
- **A name list of staging spellings.** git says what `./`, `:/`, `*` and `--al` stage.

## Cost accepted
`segments` still declines a line holding a subshell, a `case` or an unquoted substitution, and its
callers decide the old way there; the structured model reads it. A merge behind `xargs`, `sudo`,
`doas` or `exec` stays one the merge gate cannot read (decision 0040). A word naming
`.git/claude-bestpractice` is still refused by its name from a linked tree, where it names nothing.
Past the per-line brace budget a line is read as one that may spell the state.
