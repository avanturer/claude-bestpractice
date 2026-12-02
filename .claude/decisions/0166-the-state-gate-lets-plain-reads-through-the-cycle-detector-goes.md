---
title: The state gate lets plain reads through, the cycle detector goes, a crash is filed once
paths: plugin/bin/pre-tool,plugin/lib/claude_bestpractice/config.py,plugin/lib/claude_bestpractice/evidence.py,plugin/bin/claude-bp-report,plugin/lib/claude_bestpractice/defects.py
date: 2026-12-02
---

## Decision
**The state gate reads `find`, `sed`/`gsed` and `du` as looks** (`_only_looks`): `du` always,
`find` with no `-delete`, `-fls`, `-exec*`, `-ok*` or `-fprint*`, `sed` with no `-i` in any
spelling (`-ni`, `-Ei`, `-i.bak`, `--in-place` and its prefixes `--in`, `--i`) and no script that
writes or runs (`w`, `e`) or sits in a file (`-f`, `-nf`), read by the same `_reads_what_it_names`
that the write targets use. A redirection into the state, and a `for` over it, are refused as
before. **The cycle detector goes**: `loop_detect`, `evidence.detect_loop`, the call
signatures and history `pre-tool` kept, and the paced-poll exemption that only it read. An old
config.json holding `loop_detect` loads with no complaint (`config.RETIRED_KEYS`); no repair
rewrites it, as the file is the founder's and committed. A session record's `_history` and
`_last_call_at` stay, read by nothing. **A crash already filed is a `+1`**: the issue body
carries the report's signature, and `claude-bp-report send` comments `+1, version X` on an open
issue that has it rather than filing another. A refusal a session reports is filed every time.
Revises 0145 ("Kept: … the cycle detector").

## Why
The replay held 12 state-gate refusals no one had accepted, 9 of them `find`, `sed -n` or `du`
over the state folder. The cycle detector refused paced polls and fresh edits (#95, the YooKassa
audit) and caught no loop the replay held. One crash on several machines was several issues.

## Rejected
- **Turning `loop_detect` off by default.** A switch nothing turns on is code every call pays for.
- **A repair that drops `loop_detect` from config.json.** It would rewrite a committed file.

## Cost accepted
A session that does repeat one call with no progress is stopped only by the Stop gate's ceiling and
the founder. A crash whose issue was closed is filed again. A read piped into a writer
(`find … | xargs rm`) goes, as the writer names no guarded path.
