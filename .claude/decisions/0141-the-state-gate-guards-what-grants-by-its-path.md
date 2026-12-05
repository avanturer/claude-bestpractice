---
title: The state gate guards the files that grant or disable, by their path, against an honest mistake
paths: plugin/bin/pre-tool, plugin/lib/claude_bestpractice/shellcmd.py
date: 2026-11-30
---

## Decision
**The state gate guards only the files whose write or deletion lets a session skip a check**, and
names each with its reason in one place (`GUARDED_TIER_A`, `GUARDED_TIER_B` in `pre-tool`): the
gate switches (`config.json`), the founder's grants and recorded words (`switch-requests.json`,
`founder-words.jsonl`), the freezes, the green and run records and the reviews a merge takes as
evidence, the Stop gate's own-run token, the session records whose baseline a diff is
measured from, the slop ratchet, and the pre-push hook. Everything else of the plugin's
state (the failing-suite record, attempts, cards, logs, receipts) is not guarded: deleting it only
makes a gate run again, since no pass is ever taken from state (decision 0013).

**A Write, Edit or MultiEdit is refused when its resolved target is one of those files.** **A Bash
line is refused when a word `shellcmd.parse` hands on, quotes removed, resolves from where its
command runs (a `cd` earlier on the line, git's `-C`, a shell's `-c` line) to one of those files
or a directory holding one**, in a redirection that writes or in a command not on a short read list
(`cat`, `less`, `head`, `tail`, `grep`, `rg`, `jq`, `wc`, `stat`, `ls`, `file`, `diff`;
git's own reads (`shellcmd.GIT_READS`), and `add`/`commit`, which leave the file as it is). Supersedes 0084 and the state-gate parts of 0139. The threat is an honest
mistake (`rm -rf .claude/claude-bestpractice`), not an adversary.

## Why
> в целом в плагине не должно быть костыля

The gate it replaces judged a word by its name and by every spelling a brace or a quote could
make of it, refused a line it could not afford to read, and still missed a path built at run time.
From a linked tree, where `.git` is a file, `.git/claude-bestpractice` names nothing and was
refused by its name: 199 false refusals in 3,000 random lines. Each review of it found one more
spelling, and each fix added a reader. A path resolved where it runs and compared with the real
file is exact, and needs no list of spellings.

## Rejected
- **Guarding all of Tier A and Tier B.** Most of it is recomputed when gone; refusing it refused
  cleanups and reads that harmed nothing.
- **Reading braces, patterns, variables and code for the path they might spell.** That is a
  sandbox's job, done badly by a parser; the threat it served is not this one.

## Cost accepted
A path the line builds at run time (a variable, `$(…)`, a brace, a glob, an interpreter's code, a
flag glued to it like `--out=…`) is not seen. *Revised 05.12.2026 (cards 0186, 0194): a value
glued to a short option (`-f<path>`, `-cHf<path>`, `-t<path>`) is judged as the path it names; a
`cp` or `tar` source is a read, only its destination and options are judged.* A read outside the
short list, `sed -n`, `awk`, `find`, on a guarded file is refused; it goes through `cat`. The brace engine (`brace_expanded`,
`can_spell`) is gone from `shellcmd`. No repair: no stored state changes.
