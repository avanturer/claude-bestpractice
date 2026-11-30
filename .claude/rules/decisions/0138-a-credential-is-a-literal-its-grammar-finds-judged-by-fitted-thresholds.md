---
title: A credential is a literal its file's grammar finds, judged by thresholds fitted on data
paths: plugin/lib/claude_bestpractice/redact.py, plugin/lib/claude_bestpractice/vouch.py, plugin/bin/pre-tool, tools/replay.py
date: 2026-11-30
---

## Decision
*Superseded by decision 0142 in the same release: a credential is a key in a known format. The
literal grammar, the fitted thresholds and `literals.py` are gone; kept from here are the write
scan asking `git check-ignore` where a write lands, and a read vouched only where it cannot reach
a file git ignores.*

**A credential was found by a published format, or as a literal set under a secret's name**:
each file's grammar named its literals (Python's `tokenize`, the C family, JSON, dotenv, shell,
a YAML line grammar), a literal under a secret's own name was a credential whatever its
characters unless structure said otherwise (a test, a template, an environment default, a
placeholder's shape), and any other literal was judged by how often its characters change class,
at thresholds `tools/fit_secret_judge.py` fitted on this machine's writes.

## Why
> в целом в плагине не должно быть костыля

Twenty example rules in eight commits, and still thirteen misses and ordinary lines refused.

## Rejected
- **Shannon entropy, a letter-bigram model, the word lists.** Each measured worse on the corpus.

## Cost accepted
None now: decision 0142 replaced it before it shipped.
