---
title: A Poll right after an empty Poll is refused once, and the turn ends instead
paths: plugin/hooks/vibecode-bestway.ts
date: 2026-12-02
---

## Decision
**The hooks module refuses a Poll that comes right after a Poll which delivered nothing**, in the
same loop (`loopOf`), with an error result saying the turn must end, and without calling Claude
Code. Empty is exactly one of the two texts Claude Code 2.1.334 answers with:
`(no pending events)`, and the same followed by the closed-input sentence. Any other answer, any
other tool call of that loop (Code Mode's `REPL` included, which a hook with no matcher does
not hear), or a new turn of it forgets the empty Poll. The refusal forgets it too, so the next Poll
goes through: it refuses once in a row. A failure inside the hook lets the call through as Claude
Code made it. No repair: nothing is kept on disk.

## Why
In 2.1.334, whenever something is held for the end of the turn (an agent's result, a founder's
message) Poll answers `(no pending events)` at once, and so does every Poll after it in that
turn; only ending the turn delivers. On 01–02.12 the main session called Poll 121 times in that
pattern, up to five in six seconds at 508k of context: 25% of its cache reads.

## Rejected
- **A line in a prompt or skill telling the model to end the turn.** Poll's own description
  already says it, and the loop happened under it (product.md: not a persuasion layer).
- **Refusing every Poll after an empty one until the turn ends.** A harness-added Poll, or one
  after a founder's message that arrived mid-Poll, would be refused with no way through.

## Cost accepted
A refusal that misfires (a harness-added Poll after an empty one; a Poll after a founder message
that ended a wait with the empty text) costs one error result, and the Poll after it goes through.
Text matched exactly: if Claude Code rewords the answer, the gate goes quiet rather than wrong.
