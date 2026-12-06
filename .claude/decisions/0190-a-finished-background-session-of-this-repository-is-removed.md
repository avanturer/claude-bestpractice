---
title: A finished background session of this repository is removed by claude rm at a session start
paths: plugin/lib/claude_bestpractice/background.py,plugin/bin/session-start,plugin/bin/claude-bp
date: 2026-12-06
---

## Decision
A background session whose state.json says done, or that never got a prompt, whose cwd is in this
repository and which finished over two hours ago, is handed at a session start to `claude rm <id>`,
in one detached process that runs them one after another and is never waited on; a job a start
asked about is not asked again for six hours. At most one `claude rm` runs on the machine at a time:
each, the sweep's included, holds `<user cache>/claude-bestpractice/claude-rm.lock` (beside the
heavy-run lock), and a start's run that waits for it past `RM_LOCK_WAIT_SECONDS` (75 s) gives that
session and the rest back to the next start, their cooldown unspent. `claude-bp sweep` does the same at once and says, per
session, removed or kept with claude's reason. Blocked, working, failed and busy sessions, other
kinds of job and other repositories' sessions are never touched.
`remove_finished_background_sessions: false` stops the start's part. A done session with an open
pull request goes too: the ledger tracks the pull request and `claude rm` keeps the conversation.

## Why
fuddy, 06.12: nine finished background sessions sat in `claude agents` and the VS Code Sessions
pane until each was removed by hand; the founder named them garbage left open. `claude rm` is
Claude Code's own command for exactly this: it refuses what is unsafe and keeps the conversation,
so the plugin decides only whether to ask, as 0019 decides only whether to ask git.

## Rejected
- `claude agents --json --all`: a CLI start at every start (card 0158); never-prompted reads "failed".
- Deleting `jobs/<id>/`: Claude Code's daemon state; worktree and conversation left to chance.
- Several `claude rm` at once on the machine, or waited on in the hook: Node CLIs on shared memory
  (18.10); a start held for seconds.
- Removing at once on finish: a result still being read. Taking "failed": the founder's to read.
- Reusing `remove_finished_trees`: another object; one switch, one behaviour.
- Passing `--discard-unpushed` or `--force-remove-worktree`: deleting work on an inference.

## Cost accepted
A finished session's result leaves the Sessions pane two hours after it finishes (`claude --resume`
still has it). A session claude keeps is asked again every six hours, one CLI start each. The rule
reads 2.1.337's field names and the needs text "send a prompt to start"; a Claude Code that changes
them leaves the list as it was, never removes more.

## Reopen only if
Claude Code removes finished background sessions itself, or a job state.json gains a field that
says who dispatched it (then only sessions started by sessions go).
