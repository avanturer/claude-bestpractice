---
title: A finished background session of this repository is removed by claude rm at a session start
paths: plugin/lib/claude_bestpractice/background.py,plugin/bin/session-start,plugin/bin/claude-bp
date: 2026-12-06
---

## Decision
A background session whose state.json says done, or that never got a prompt, whose cwd is in this
repository and which finished over two hours ago, is handed at a session start to `claude rm <id>`,
in one detached process that runs them one after another and is never waited on; a job a start
asked about is not asked again for six hours. `claude-bp sweep` does the same at once and says, per
session, removed or kept with claude's reason. Blocked, working, failed and busy sessions, other
kinds of job and other repositories' sessions are never touched.
`remove_finished_background_sessions: false` stops the start's part. A done session with an open
pull request goes too: the ledger tracks the pull request and `claude rm` keeps the conversation.

## Why
fuddy, 06.12: nine finished background sessions sat in `claude agents` and the VS Code Sessions
pane until each was removed by hand; the founder named them garbage left open. `claude rm` is
Claude Code's own command for exactly this: it refuses what is unsafe (unpushed work, an attached
session) and keeps the conversation, so the plugin decides only whether to ask, as decision 0019
decides only whether to ask git.

## Rejected
- `claude agents --json --all` to find them: a CLI start at every start (card 0158), and it calls
  never-prompted sessions "failed", like a real failure.
- Deleting `jobs/<id>/`: Claude Code's daemon state; worktree and conversation left to chance.
- Several `claude rm` at once, or waited on in the hook: Node CLIs on shared memory (18.10); a
  start held for seconds.
- Removing at once on finish: a result still being read; a session about to get its prompt.
- Taking state "failed": a real failure is the founder's to read.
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
