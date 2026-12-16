"""One owner checks related paths before the outcome goes to review (card 0340).

These are the instructions delivered to the roles. Style delivery and the generated
Codex copies have their own parity tests. No test here claims to measure model compliance.
"""

import unittest

from helpers import BIN


def instructions(path):
    body = (BIN.parent / path).read_text(encoding="utf-8").split("---", 2)[2]
    return " ".join(body.lower().split())


class TestReviewByOutcome(unittest.TestCase):
    def test_the_lead_groups_edits_before_assigning_or_reviewing_them(self):
        lead = instructions("output-styles/orchestrator.md")
        self.assertIn("group edits by outcome", lead)
        self.assertIn("for behaviour changes, one review per completed outcome", lead)

    def test_the_lead_as_owner_checks_the_scope_of_the_cause(self):
        self.assertIn("fixes the cause across in-scope paths",
                      instructions("output-styles/orchestrator.md"))

    def test_owners_verify_statusless_edits_before_chaining(self):
        for path in ("output-styles/orchestrator.md", "agents/implementer.md"):
            with self.subTest(path=path):
                policy = instructions(path)
                self.assertRegex(policy, r"edit finishes without status[^.]*verify[^.]*targeted read[^.]*same call")
                self.assertIn("never guess success", policy)
                self.assertIn("{}", policy)
                self.assertRegex(policy, r"stop [^.]*failure[^.]*pending[^.]*approval")

    def test_a_scoped_pass_cannot_clear_a_missing_comparison(self):
        reviewer = instructions("agents/independent-reviewer.md")
        self.assertIn("original base", reviewer)
        self.assertRegex(reviewer, r"missing [^.]*reviewed [^.]*whole diff")
        self.assertRegex(reviewer, r"required comparison[^.]*withhold[^.]*clean verdict")
        self.assertIn("sibling entry points", reviewer)

    def test_a_delegated_owner_checks_related_paths_before_handoff(self):
        owner = instructions("agents/implementer.md")
        self.assertIn("check other in-scope paths for the same cause", owner)
        self.assertIn("verify affected cases together before handoff", owner)
