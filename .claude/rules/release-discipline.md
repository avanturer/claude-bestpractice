# A release takes no fix on a fix

1. Before a fix on a fix, check whether what is already done covers the live incident. If it does, write no new fix.
2. Send a reviewer's worth-fixing finding to the next release. Only a regression, a security hole, or a false refusal blocking work now goes into the current one.
3. After a release's final review, add nothing new to it: only fixes of blocking findings.
4. Revert a fix that breaks what worked; never fix on top of it.
5. Before a live incident becomes a card, weigh how often it happens, what it costs, and whether something simpler answers it.
6. When one place takes a third fix (a review finding, a revert, or a patch for a new case of the same kind), stop patching: make the design simpler, or drop the feature. Card 0231: a transcript classifier took four rounds, each review a new line type, and gave way to a rule that reads no transcript.
