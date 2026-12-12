---
title: Resolve a freeze's run-time-built paths by holding the test's whole directory tree
outcome: failed
paths: plugin/lib/claude_bestpractice/freeze.py
branch: fix/v2.27.2
session: 
recorded_at: 1796098660
---

it reopened #455: this repo's helpers.py made every freeze hold tests/fixtures/**, other cards' files included; replaced by holding only files a reached file spells (decision 0156)
