---
title: A founder's +merge, +release or +migration is spent only by the chat it was said to
paths: plugin/lib/claude_bestpractice/founder.py,plugin/lib/claude_bestpractice/pullrequest.py,plugin/lib/claude_bestpractice/config.py,plugin/lib/claude_bestpractice/mergecheck.py,plugin/lib/claude_bestpractice/migrate.py,plugin/bin/pre-tool,plugin/bin/evidence-gate
date: 2026-12-11
---

## Decision
A `+merge` that named no pull request, a `+release` and a `+migration` are kept by the chat they were said to:
one token per chat under `approve:merge:chats` / `approve:release:chats` / `approve:migration:chats` (`config.pool_word`;
keys no version before 3.0.0 reads, since one running in the same clone takes any value under the old key for the
clone-wide word and its `clear_switch` spends every chat's), the chat
being `founder.chat_of` (the harness id, which a `--resume` keeps; `id:<identity>` where there is none). Only that
chat spends it (`config.holds_word` / `spend_word`), and the one merge covers only a pull request that chat opened
or that no session here opened (`pullrequest.acceptance(..., session_id=)`); a reader asked for no chat never answers
`ONCE`, and `pullrequest.blockers` judges a migration's drop with the asking chat, so the Stop's list and the gate agree. A token naming no chat (`config.ANY_CHAT`, "yes", what versions before 3.0.0 wrote) covers nothing, also
when an older version in the same clone writes it after the upgrade. Each merge the word allowed is logged once it ran
in `founder-words.jsonl` as `{"spent", "cover", "harness", "number", "at"}`, with no `kinds` or `id`, so it is never
read as a word said. Repair `0085-keep-each-word-by-its-chat` drops the "yes" tokens of the old keys and takes pull requests recorded
MERGED off `approve:merge:pool` (CLOSED stay: `_carried`, #279).

Revises the one-merge part of 0010 and 0023: "with none open, one merge" is now "one merge, of that chat".
Unchanged: the parser (0047), the pool of named pull requests and its clone-wide entries (0023), no expiry (0010).

## Why
fuddy, 07.12.2026: `gh pr merge 1361 --admin` and #1362 went through in a chat the founder never said `+merge` to;
the word was chat ed1c79d9's, a bare `+merge` said 10.5 h earlier after its own pull requests had merged, kept for
the clone. `+release` and `+migration` had the same clone-wide one-use shape: a `+release` said in one chat let
another chat promote to production.

## Rejected
- **An expiry in minutes or hours**: 0010 (the session opens, verifies and merges by itself, can take an hour) and
  0023 rejected a time window; the leak was another chat, not a late one.
- **Keying by `sessions.identities(..., its_past=True)`**: it unites a CLI's other conversations, which 0028 reaps.
- **Dropping the word when its chat ends**: a harness id is not reused, so an ended chat's word reaches nothing, and
  dropping it at a reap took it from a chat resumed later (card 0241 criterion 5).
- **A pull request shown in that chat after the word as a road to the one merge**: a refused merge counts as shown
  (`put_to_the_founder`), so it would let any pull request through after one refusal.
