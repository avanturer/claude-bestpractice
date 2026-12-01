---
title: Harness text is known by the shape of its tag, and taken off in one place
paths: plugin/lib/claude_bestpractice/founder.py,plugin/lib/claude_bestpractice/drafts.py,plugin/lib/claude_bestpractice/statements.py,plugin/bin/prompt-capture,plugin/bin/checkpoint
date: 2026-11-30
---

## Decision
**A known harness block (`founder.ENVELOPES`) is taken off wherever it stands; an element whose
name is only shaped like one (lowercase words joined by `-` or `_`, `founder.harness_element`)
is taken off only from the run of elements that opens or closes a message**, since the harness puts
its blocks before or after what the person typed. **Nothing inside `<pasted_content>` is touched.**
**`founder.strip_envelopes` is the only reader that takes it off**, and every record of the
founder's words goes through it: the task statement, a card a message opens, the kept words, the
checkpoint, a decision draft (`drafts.classify` strips before it reads). A closing tag may carry
attributes. An unclosed known opener takes the rest of its line; only a reader of a stored record
(`strip_envelopes(stored=True)`: the repairs, a draft's quote, a stored statement) reads one before
anything of the founder's as a record cut inside it, and a sweep holds every repair to that. Other modules import tag names
from `founder`, and a test sweeps for one spelled elsewhere. Repair 0068 takes such blocks off
stored statements, cards, kept words and drafts.

## Why
#441: Claude in Chrome puts `<browser_instruction>` before what the person typed. It was on
neither of two tag lists, so it became a card's title, the session's task and a `correction`
draft; the drafts' own list differed from `ENVELOPES` both ways and a block alone already made
a draft. In 1,025 transcripts every harness tag had this shape, and none the founder typed did.

## Rejected
- **Adding the tag to the lists.** The next extension's tag needs a release again.
- **Any harness-shaped element wherever it stands.** Shipped first in this release and found by
  its review: it deleted the founder's prompt XML (`<example_output>`, `<final_answer>`) from
  their sentences and pastes, and repair 0068 would have cut it from stored records for good.
- **A cut record read in live text.** `<system-reminder> keeps showing` typed first emptied the message.

## Cost accepted
A tag of the founder's own that opens or closes a message (`… use <final_answer></final_answer>`)
is taken off as the harness's would be. An unknown harness block in the middle of a message stays.
