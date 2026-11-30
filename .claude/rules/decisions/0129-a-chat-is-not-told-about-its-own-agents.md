---
title: A chat is not told about its own agents, and its board names them as its own
paths: plugin/lib/claude_bestpractice/sessions.py, plugin/lib/claude_bestpractice/board.py, plugin/bin/claude-bp
date: 2026-11-30
---

## Decision
**Two claims under one chat's harness id and one CLI process are never told of each other**:
the chat and its agent, and two of its agents alike (`sessions.elsewhere_on`). A note queued for
an agent is drained by a hook that runs inside the chat's CLI, into the chat's own socket, so the
agent never reads it and the chat is told about itself. Two `claude -p` the chat started are
CLIs of their own, each with its own socket, and still hear of each other; another chat in
another tree is still told, both ways.

**The board and `claude-bp status` name the chat's agents' trees as "this chat's agents"**
(`board.this_chats_agents`): a record of the chat's harness id in a tree this plugin made for
that chat, other than the one the chat stands in. Never by the pid, which unites them only where
/proc names the CLI. Status, run inside a chat, marks the chat's row `[this chat]`.

## Why
> сделай все универсально правильно машстабируемо и лучшим образом на текущий день что бы я пользовался плагином и не было больше поломок и он работал весь как задумано

In one day the chat cbf4625e received dozens of "session claude-bestpractice-91 (cbf4625e) on
worktree-agent-… is editing plugin/bin/pre-tool too. Separate trees, so this is a merge…", every
one between two of its own implementer agents: the #414 fix let two agents of one chat hear of
each other, and all of it reached the chat. Where pids were not resolved, its board listed the
same agents under OTHER LIVE SESSIONS by the chat's own name.

## Rejected
- **Passing over every id of the chat's harness.** Two `claude -p` workers share it and are
  real siblings, each told on its own socket (the #386 fix did this and #414 undid it).
- **Telling an agent through the chat.** The chat sent both and merges both; it learns nothing.
- **Telling agents apart by `agent_id`.** It names an agent, not where its notes are read.

## Cost accepted
Two agents of one chat editing one file in two trees learn of it at the merge, as the chat
does. A `claude -p` standing in a tree made for the chat is listed among its agents. Notes
already queued between two agents age out unsent after 30 minutes, so no repair is shipped.
