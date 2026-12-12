---
title: Resolve imported path roots by recursion with a depth limit and a per-file cache
outcome: failed
paths: plugin/lib/claude_bestpractice/freeze.py
branch: fix/v2.27.2
session: 
recorded_at: 1796098661
---

order-dependent results and exponential time on import cycles; replaced by a fixpoint over all reached files with at most 32 paths a name (decision 0156)
