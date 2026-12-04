---
paths:
  - "plugin/**"
  - "tools/**"
  - "tests/**"
---

# Before an implementer hands back

In this repository the non-test checks an implementer runs before handing back, fix rounds
included, are `make lint slop shipped` (seconds). Implementers no longer push, so the pre-push
check-fast no longer runs them: a version not bumped (card 0121) and slop over budget (card 0124)
reached review as blocking findings.
