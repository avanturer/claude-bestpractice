---
title: Harness text is known by the shape of its tag, and taken off in one place
paths: plugin/lib/claude_bestpractice/founder.py,plugin/lib/claude_bestpractice/drafts.py,plugin/lib/claude_bestpractice/statements.py,plugin/bin/prompt-capture,plugin/bin/checkpoint
date: 2026-11-30
---

## Decision
**An element whose name is lowercase words joined by `-` or `_` is the harness's, wherever it
stands**, except `pasted_content`, which wraps what the founder pasted (`founder.harness_element`).
**`founder.strip_envelopes` is the only reader that takes it off**, and every record of the
founder's words goes through it: the task statement, a card a message opens, the kept words, the
checkpoint, a decision draft (`drafts.classify` strips before it reads). A closing tag may carry
attributes. An unclosed opener of a known block (`ENVELOPES`) before anything of the founder's is
a record cut inside it; any other unclosed tag is the founder's. Other modules import tag names
from `founder`, and a test sweeps for one spelled elsewhere. Repair 0068 takes such blocks off
stored statements, cards, kept words and drafts.

## Why
#441: Claude in Chrome puts `<browser_instruction>` before what the person typed. It was on
neither of two tag lists, so it became a card's title, the session's task and a `correction`
draft; the drafts' own list differed from `ENVELOPES` both ways and a block alone already made
a draft. In 1,025 transcripts every harness tag had this shape, and none the founder typed did.

## Rejected
- **Adding the tag to the lists.** The next extension's tag needs a release again.
- **Taking an unclosed tag of any shape at the start as a cut record.** Live text is stripped
  before it is cut, so `<my-widget> renders blank` typed first would vanish.

## Cost accepted
A web component the founder names with a closed hyphenated tag (`<my-widget>…</my-widget>`) is
taken off the task statement.
