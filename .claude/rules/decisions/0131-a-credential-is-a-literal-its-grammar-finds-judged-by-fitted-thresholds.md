---
title: A credential is a literal its file's grammar finds, judged by thresholds fitted on data
paths: plugin/lib/claude_bestpractice/redact.py, plugin/lib/claude_bestpractice/literals.py, plugin/lib/claude_bestpractice/vouch.py, plugin/bin/pre-tool, tools/fit_secret_judge.py, tools/replay.py
date: 2026-11-30
---

## Decision
**A credential is found by a published format, or as a literal set under a secret's name**
(`redact.credentials`). A format is `_PATTERNS`, kept: a token's prefix and length, a private key
block, a password in a URL (a local default with user equal to password still passes). A literal
is what the grammar of the file written says it is (`literals.read`): `tokenize` for Python,
implicit concatenation joined and an f-string's fields out; the C family's string and comment
syntax for JavaScript, TypeScript, Go, Java, Ruby and their kin, one tokenizer for all; JSON's
own string grammar; the dotenv and properties line; `shlex` for a shell script, with bash's own
comment rule; a line grammar for YAML (no parser in the standard library: `key: value`, block
scalars, a plain scalar on the next line, a compose `environment` list); a Markdown fence by the
language it names; a script by the interpreter on its first line. A shell's `${NAME:-word}` default,
anywhere, is a literal set under NAME; `${NAME}` alone is none. Text of no known grammar (a note,
a query, what a shell command writes) is read by each of these, and a bare word after `name = `
there is in doubt, since it is a variable in code.

**A literal is judged by its characters** (`redact.is_credential`): how often they change class
where words do not (a letter beside a digit, a run of one or two letters beside letters), at
thresholds `tools/fit_secret_judge.py` fits, never chosen: one switch under a name that ends in
what it holds (`DB_PASSWORD`, `secretKey`) where the grammar is sure of the literal, three
elsewhere (`token_type`, `ascApiKeyId`, a bare word in a note); a number by 14 changes between
neighbouring digits; under 8 characters, a template in brackets, or a character outside printable
ASCII, never. Every exemption written for an example is deleted: the placeholder, marker,
fixture and header word lists, the reference, expression, address, coordinate, regex, constant,
message, path, prose, measurement, elision, run-time format and required-variable rules, the
next-line shape guess, and a test file's role (its classifier with it).

**The write scan asks git where the write lands**: only a path in a working tree that its git
does not ignore is scanned. **A read is vouched only where it cannot reach a file git ignores**:
each argument, its glob expanded where the command runs, asked of `git check-ignore`, and a
directory a reader descends into (`grep -r`, `ls -R`, `tree`, `rg -u`) asked for an ignored file
under it; a write to an ignored path is not vouched. The list of credential-shaped names is gone.

## Why
> в целом в плагине не должно быть костыля

> продолжай все дальше чинить до полного конца и не уходи в костыли и бесконечные исправления костылей

The audit of 2026-11-30 counted twenty example rules added in eight commits since 11-28, six of
them the same day, and still found thirteen misses (a compose default, a dotted or bracketed
`.env` value, a value opening on `your_` or `config.`) and refused `token_type:
bearer_with_refresh` and Rails' `password_mismatch: Passwords do not match`. On the old rules
1 of the 13 was caught and 5 of 5 ordinary lines refused; on these, 13 and 0. Fitted on 2,700
committed Writes and Edits of 14 days on this machine (8,047 literals, 39 under a secret's name)
against 3,011 seeded keys of common shapes and the 11 misses: recall 0.997 under a secret's own
name and 0.977 in doubt, none of the 39 refused, 141 of the 8,047 (1.75%) taken in doubt, nearly
all digests and ids. The replay of 31,311 calls refuses 94 fewer than the trunk and none it let
through. A write outside every repository, the audit's own probe, was refused before.

## Rejected
- **A letter-bigram model of English trained on the standard library.** Measured on the same
  corpus, a 12-character key and a 12-character word or slug overlapped; class switches did not.
- **Shannon entropy of a value.** A digest, a word in Czech and a key of twelve characters land
  on the same numbers.
- **Keeping the word lists, measured.** No list is needed once words are a shape.
- **Keeping a test file's role.** With words a placeholder in any file, it decided nothing.

## Cost accepted
A passphrase of dictionary words (`correcthorsebatterystaple`, `rabbitpass` in a URL) and a value
of one class (random lowercase letters) read as placeholders, where the old lists caught some.
`password = admin123456` in text of no grammar is in doubt and passes; in a `.env`, quoted, or in
a file whose grammar says literal, it is caught. A digest under a doubtful name is taken. The YAML
line grammar reads no flow collection. An untracked file git does not ignore (`.env` in a
repository with no `.gitignore`) is read without a prompt: a commit would carry it. Repairs 0027
and 0030 run again, and 0059 scrubs the founder's kept words, with the new reading.
