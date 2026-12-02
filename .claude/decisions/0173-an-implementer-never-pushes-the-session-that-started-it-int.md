---
title: An implementer never pushes; the session that started it integrates and pushes once
paths: plugin/bin/pre-tool,plugin/agents/implementer.md,plugin/skills/founder-defaults/SKILL.md
date: 2026-12-02
---

## Decision
**`pre-tool` refuses every `git push` from an implementer**: a call whose hook input's
`agent_type` is exactly `implementer` after its last `:`, or as a whole when it has no `:` —
`bestpractice:implementer`, any other plugin's `<plugin>:implementer`, and a bare `implementer`
(a project's own agent of that name) alike; `implementer-x` or `implementers` is not refused.
A line's pushes are read as the trunk rule reads them (`_pushes`, `gitpolicy.split_git`; its
`cd`s and `-C`s placed). The refusal says what to do instead: commit on its branch and report
the branch and its head commit. **The session that started it integrates**: merges that branch
into the branch its own tree has checked out and pushes once, where the pre-push hook runs the
whole check on that tree. Fix rounds are commits. The main session (no `agent_type`) and every
other role push as before; a non-push git command from an implementer goes through.
`implementer.md` and the founder-defaults skill say the same.

## Why
The pre-push hook this plugin installs in every project (`ci.py`) runs the project's whole check
on every push. Implementers pushed after every round: 44 push-only scripts took 663 minutes,
and four pushing at once queued 13-28 minutes each. A rule in briefs alone did not hold: they
said "do not push" until 30.11 and "push" from 01.12. Planners pushed 0 times, so they are left
out. Claude Code's hooks reference lists `agent_id` and `agent_type` as input fields of a call
made inside a subagent; a write from an implementer's Code Mode script reached this plugin's
batch hook keyed by its `agent_id` (02.12, `edits-to-lint.json`).

## Rejected
- **The brief alone.** It was the rule before and flipped with the brief's wording.
- **Refusing pushes in every subagent.** Nothing measured other roles pushing; a
  `general-purpose` agent asked to publish a branch would be refused for no cost seen.
- **A lighter pre-push hook for agents.** The whole check is what a push answers for; running it
  once on the integrated tree is cheaper than running less of it many times.

## Cost accepted
An implementer brief that asks it to push or open a pull request now meets a refusal, and the
session that started it does the push. A push hidden from the shell reader (a script file that
runs `git push`) is not seen, as with the trunk rule.
