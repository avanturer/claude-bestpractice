---
title: One agent per card, and the planner where the merge gate sees risk or a bug has no named cause
paths: plugin/skills/founder-defaults/SKILL.md,plugin/agents/implementer.md,plugin/agents/web-researcher.md
date: 2026-12-02
---

## Decision
**Work on the same card goes on in the agent that did it, through `SendMessage`; a different card
gets a new agent, however related.** Review stays as 0169 has it. Replaces "related work goes on in
the same agent", which let one implementer carry several cards in a row.

**`bestpractice:planner` runs first on a card that is a bug whose cause the card does not name, or
that touches a path the merge gate counts as risky**: the kinds of `mergecheck._RISKY_WORDS` (auth,
routes, payments, by any word of the path), `projectfiles.is_migration_path` and
`mergecheck._RISKY_NAMES` (SQL, env, by the file's name). Replaces "any card past a small, clear
change", which no session could measure. Still advisory, and said at no write: the line a first
write to a risky path was told (#428) went 13.12.2026, 7 of 7 false in one game chat (`route` and
`session` in its paths), and told to implementers, which cannot start a planner.

**On a card with no planner the implementer writes the failing test first, then the code, where
the project has a test runner** (`founder-defaults`, `implementer.md`; amended 12.12 by 0202). The
bullet "A small, clear change outside the risky paths is yours" goes: it had the main session write
a commit, against "whatever goes into a branch's commit is written by that branch's implementer,
even three lines".

**`web-researcher` also lists `mcp__parallel__web_search` and `mcp__parallel__web_fetch`**, a
user-level Parallel server, beside the plugin's own. Where the plugin's Parallel server is denied
by the user's settings, 28 web-researcher runs made 0 Parallel calls. A tool the session does not
have is left out of the agent's list; the agent is refused only when nothing in it resolves.

**Before relying on Claude Code docs or settings, the newest released version is checked**
(`npm view @anthropic-ai/claude-code version` or the changelog) and that version's docs are read,
not the installed one's (card 0116).

## Why
An implementer that carried four cards in a row compacted three times; a new one starts at about
12–13k. The two size words ("small, clear") were the only trigger for the planner and no gate or
session reads them the same way twice; the merge gate's list is code and already decides the
review. Two review rounds and the founder approved the wording.

## Rejected
- **The planner on every card.** A doc or config change pays for a spec nobody reads.
- **Dropping the plugin's own Parallel tools from the list.** Where the plugin's server runs and
  no user-level one exists, those are the only ones.

## Cost accepted
A new agent per card re-reads what the previous card's agent already held.
