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

**Under a name that ends in what it holds** (`DB_PASSWORD`, `secretKey`), **where a known
grammar says the value is a literal, in a file a commit carries, a value is a credential whatever
its characters** (`redact.refuses`): a password a person chose (`postgres`, a passphrase) reads
as words, as a placeholder does, and only structure tells them apart. It passes only where
structure says so: the file is a test's (`testcount.is_test_file`, which card 0047 makes the one
classifier) or a template by its suffix (`.example`, `.sample`, `.template`, `.dist`, also
`config.example.yaml`); the value is the default of an environment lookup the grammar sees
(`os.environ.get(NAME, …)`, `getenv`, `process.env.NAME ?? …` or `||`, `${NAME:-…}`, Spring's
`${NAME:…}`) and nothing in it is drawn; or it is a placeholder by its shape: empty, one character
over and over (`xxxx`, `****`, `0000`), a template in brackets, `${NAME}` with no default, or the
words of its own name with nothing drawn (`your-api-key-here` under `API_KEY`). A password in a
URL is judged the same, as one under a password's own name.

**Everywhere else a literal is judged by its characters** (`redact.is_credential`): under a
weak name (`token_type`, `ascApiKeyId`), in a test or a template, as an environment default, and
in text of no known grammar (a note, a query, a shell command's words), where even being a literal
is a guess. The measure is how often the characters change class where words do not (a letter
beside a digit, a run of one or two letters beside letters), at thresholds
`tools/fit_secret_judge.py` fits, never chosen: one switch where the name is the secret itself
and the literal certain, three elsewhere; a number by 14 changes between neighbouring digits,
under any name; under 8 characters, a template in brackets, or a character outside printable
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
- **Judging a literal under a secret's own name by its characters**, as this decision's first
  version did. Human-chosen production passwords are dictionary words, and entropy cannot tell
  them from placeholders; the founder's call, through the coordinator, on 2026-11-30.
- **A letter-bigram model of English trained on the standard library.** Measured on the same
  corpus, a 12-character key and a 12-character word or slug overlapped; class switches did not.
- **Shannon entropy of a value.** A digest, a word in Czech and a key of twelve characters land
  on the same numbers.
- **Keeping the word lists, measured.** No list is needed once words are a shape.
- **Keeping a test file's role.** With words a placeholder in any file, it decided nothing.

## Cost accepted
In text of no known grammar a passphrase of words passes, and so does a bare
`password = admin123456`: in a `.env`, quoted in code, or in any file whose grammar says it is a
literal, both are caught. A value holding its own name's words passes anywhere
(`test-secret-key` under `SECRET_KEY`); a number under a secret's own name is judged by its
digits (`12345678` passes). A Bash write's words are read as text, whatever file they land in.
Random lowercase letters alone are no key where characters judge. A digest under a doubtful name is taken. The YAML
line grammar reads no flow collection. An untracked file git does not ignore (`.env` in a
repository with no `.gitignore`) is read without a prompt: a commit would carry it. Repairs 0027
and 0030 run again, and 0059 scrubs the founder's kept words, with the new reading.
