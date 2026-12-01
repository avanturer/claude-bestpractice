---
title: A credential is a key in a known format, vendored from gitleaks, and nothing is judged by its name
paths: plugin/lib/claude_bestpractice/redact.py, plugin/lib/claude_bestpractice/search.py, plugin/lib/claude_bestpractice/secretformats.py, plugin/lib/claude_bestpractice/vouch.py, plugin/bin/pre-tool, tools/vendor_gitleaks.py, tools/check_upstream.py, tools/replay.py
date: 2026-11-30
supersedes: "0138"
---

## Decision
**The write gate refuses a key in a known format, and nothing else** (`redact.find`), and **`scrub` takes out exactly that** from signals, checkpoints, records and the founder's kept words: a vendor's token by its own prefix and shape, a private key block (whole or cut off), a password in a URL.
**The formats are gitleaks' own, vendored** (`secretformats.py`, made by `tools/vendor_gitleaks.py` from `gitleaks/gitleaks` at a pinned commit, MIT, licence in the module): each rule's keywords, its regex translated from RE2 to Python, its secret group, entropy floor and allowlist, applied as gitleaks applies them. Taken: 110 rules that match a token itself. Left out: every rule that finds a value by the name before it (`generic-api-key`, the vendor keyword rules) and ten named in the tool with why (curl, Kubernetes and NuGet values by name, Facebook, Sourcegraph, Twilio and Vault shapes with no prefix or boundary, gitleaks' private key rule). `tools/check_upstream.py` names the copy weekly once the config moves.
**A URL's password is read by RFC 3986** (`<password>`, `${DB_PASSWORD}`, `{{ password }}` are none), its host after the LAST `@` of the authority as URL parsers take it (`u:pw@example.com@prod.corp.net` is a password to `prod.corp.net`), and passes where it opens nothing off the machine: its host is the machine (`localhost`, `*.localhost`, loopback, `host.docker.internal`), it is a compose default (user equal to password on `db` or `postgres`), or a shell reference (`$DB_PASSWORD`), or its host is one the RFCs keep for documentation and tests, which no one can reach (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24, 2001:db8::/32, `example.com`/`.net`/`.org` and their names, `*.example`, `*.test`, `*.invalid`); a private range is somebody's network and stays refused.
**A line marked `gitleaks:allow` is not refused** by the write gate (`find`, `locate`), as gitleaks in `make ci` does not refuse it; `scrub` takes its key out all the same. Revised 2026-12-01 for #458: a test's fixture URL to 203.0.113.x was refused, and the only way through was to cut the password out of the test. **The mark never applies to text that leaves the machine**: a search query or page fetch is judged by `find(..., honour_mark=False)` (`search.secrets_in`), since the engine reading it never heard the writer's word (card 0069).
**Deleted**: `literals.py`, the name rule, the class-switch judge with its FITTED thresholds and `tools/fit_secret_judge.py`, the test-file and template exemptions, the placeholder shapes, and the scrub-only readings by name or characters (a header's value, a URL's user, the word for a password). **Kept, as git's facts**: the write scan runs only where a commit could carry the path (`git check-ignore`), and a read that can reach a git-ignored file is not vouched.

## Why
> в целом в плагине не должно быть костыля

> Секреты: оставить только известные форматы ключей (префиксы токенов, приватные ключи, пароль в URL) [...] Оценку по энтропии в остальных местах убрать. Остальное ловит gitleaks в make ci. [...] может оставить гига базу в которой просто мы уверены самую распространенную

> я в целом не хочу что бы в плагине был такой рокетсайнс который бесконенчо надо костылями делать

The threat is a real key in a vendor's format, caught before it is written where a commit carries it, and kept out of the plugin's own records. A password a person chose, written as words, is for gitleaks in `make ci` and GitHub's push protection, which read whole commits. Decision 0138's readers and fitted judge were repaired in each of eight commits since 11-28. Replayed over 3,624 Writes and Edits of 14 days on this machine, `origin/main` refused 47 (43 by the name rule); this refuses 6 (fixtures and DSNs written whole into tests), 42 vanish, and the one added (a docstring whose example URL had the words user and password in it, before a host named host) is accepted in `tools/replay-accepted.json`, with this session's own drafts quoting it. No tracked file of `plugin/`, `tools/` or `tests/` reads as a key, and every rule taken finds a key drawn from its own regex, as gitleaks' tests draw theirs.

## Rejected
- **A value under a secret's own name** (`DB_PASSWORD=…`), on the founder's first list. The same message asked for a base sure not to misfire on any project; a word under its own name is a compose default, a fixture or a template as often as a secret, and needed the exemptions deleted here. The coordinator's call, 2026-11-30.
- **The fitted judge where a name is in doubt**: the part that kept needing repair. **gitleaks' keyword rules**: a name rule again. **Running gitleaks in the gate**: a process per tool call; it runs in `make ci`.

## Cost accepted
A password of words is written without a word from the gate, in `.env` and code alike; so is a key whose vendor has no format, or one cut short of its format's length. A URL password of words to another host is refused in `.env.example` too: `<password>` or `${…}` passes. A marked line is written whatever it holds, a real key among them: the mark is the writer's word, as it is to gitleaks. A Telegram bot token (gitleaks reads it by name) and a header's value with no format are neither refused nor scrubbed. Repairs 0027 and 0030 (revision 3) and 0062 (revision 2) scrub again with the vendored formats.
