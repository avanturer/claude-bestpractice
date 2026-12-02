---
title: What `make ci` lacks of the safety net past prototype comes as cards, once each
paths: plugin/lib/claude_bestpractice/safetynet.py, plugin/bin/session-start, plugin/bin/claude-bp
date: 2026-11-29
---

## Decision
**From traction up, a session start files one ledger card per safety-net piece the repository's
`make ci` lacks**, at most once a day: semgrep, gitleaks and a build with a smoke test anywhere;
a test that every route answers 401 without credentials where a web backend is a dependency;
migration lint, expand/contract, up-down-up on a seeded database and a verified dump where
migrations exist; browser e2e for a web frontend, mobile e2e one flow and one emulator at a time
for Expo or React Native, and two or three screenshots for the founder from either. Each card
says what to build and how `make ci` proves it. The start that files them says one line.

**Present means reached from `make ci` or `make check`**: their recipes, the targets they call,
the npm scripts those run, pre-commit where a recipe runs it. Workflows count only with no such
target. **A piece is proposed once per clone** (`safety-net.json`, Tier B): a card withdrawn or
finished is not filed again, nor one the ledger already holds by its name. `claude-bp safetynet`
lists each piece, whether it applies, is present, and its card.

## Why
> Шаблон стартапа плагин раскатывает сам, в `make ci`: semgrep и gitleaks; тест «без авторизации —
> 401»; линт миграций, expand/contract, up→down→up на заполненной базе, проверенный дамп; сборка и
> smoke-тест запуска; e2e, мобильные по одному; 2–3 скриншота тебе.

Measured on the founder's product: gitleaks only in a GitHub workflow while Actions were off,
and no semgrep, migration round trip, smoke, mobile e2e or screenshots in `make ci`; 56 ms to look.

## Rejected
- **The plugin writing the CI itself.** The one change to a repository no gate here would check.
- **Tier A for the record.** An untracked file in the founder's tree, for a ledger kept out of git.
- **A prototype getting the cards.** Ceremony before there is anything to protect.

## Cost accepted
A piece that newly applies waits up to a day. A recipe calling a script through a flag the
pattern misses reads as lacking it, and its card is withdrawn by hand.
