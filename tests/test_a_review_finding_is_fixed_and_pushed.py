"""Card 0170 (#498): a merge refusal never says "do not push" about findings only a push clears.

The final check on a pull request listed "the independent review found 2 blocking issue(s)" and,
under it, "Report exactly this to the founder and stop. Do NOT push changes to make the check
pass". The item itself says to fix the findings and have a new `independent-reviewer` read the
result, and a verdict counts only on the diff the merge takes, the pushed head
(`mergecheck.head_of`): only a push clears it. The session pushed one fix, then held the next one,
reviewed "0 blocking", unpushed for about three hours, citing the gate.

The cause: `mergecheck._THE_SESSIONS` holds a run, the lane and a review not yet started, so the
reviewer's blocking verdict (`pullrequest.REVIEW_BLOCKING`) is read as the founder's, and
`stop_demand` and `merge_refusal` put the whole list under their "do not push".
"""

from __future__ import annotations

import re

import test_a_merge_is_judged_by_its_diff as judged

from claude_bestpractice import pullrequest

BLOCKING = judged.TestTheReviewersVerdictHoldsTheMerge.BLOCKING
CI = {"src/app.py": "x = 1\n", ".github/workflows/ci.yml": "on: push\n"}

# "Do NOT push", "do not push", "don't push", "never push": the gate forbidding a push.
_FORBIDS_PUSHING = re.compile(r"(?i)\b(?:do\s+not|don'?t|never)\s+push\w*")
# A push the text asks for, or names as what clears an item: not the `pre-push` hook.
_PUSH = re.compile(r"(?i)(?<![\w-])push\w*")


def forbids_pushing(text: str) -> bool:
    return bool(_FORBIDS_PUSHING.search(text))


def says_to_push(text: str) -> bool:
    """Does `text` name a push to make, once every "do not push" is taken out of it?"""
    return bool(_PUSH.search(_FORBIDS_PUSHING.sub("", text)))


class ReviewHeldCase(judged.DiffCase):
    """A pull request of feat/x, green, the founder's `+merge` on it, and an
    `independent-reviewer` that read its diff as it stands and came back 2 blocking."""

    def stop(self):
        return self.gate("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                           "stop_hook_active": False})

    def held_by_its_review(self, files: dict[str, str] | None = None) -> tuple[dict, list[str]]:
        """The pull request's record and its final check's list, as the merge and the Stop read
        them."""
        self.ready(files)
        self.came_back(BLOCKING)
        problems = pullrequest.blockers(self.ctx(), "main", "feat/x")
        self.assertTrue(any(item.startswith(pullrequest.REVIEW_BLOCKING) for item in problems),
                        f"the fixture: no blocking verdict on the list {problems}")
        return pullrequest._records(self.ctx())["feat/x"], problems


class TestTheSessionsOwnReviewIsFixedAndPushed(ReviewHeldCase):
    def test_the_stop_hand_off_says_to_push_the_fix_and_never_not_to(self):
        """Criterion 1, through the Stop gate: the hand-off over a blocking verdict is still said,
        and says to push the fix."""
        self.ready()
        self.came_back(BLOCKING)
        proc = self.stop()
        said = proc.stderr
        self.assertIn(pullrequest.REVIEW_BLOCKING, said, proc.stdout + proc.stderr)
        self.assertFalse(forbids_pushing(said), said)
        self.assertTrue(says_to_push(said), said)
        self.assertNotIn("Report exactly this to the founder and stop", said)

    def test_the_merge_refused_over_it_says_to_push_the_fix_and_never_not_to(self):
        """Criterion 2: the refusal of `gh pr merge` the founder's word covers."""
        record, problems = self.held_by_its_review()
        said = pullrequest.merge_refusal(record, problems)
        self.assertFalse(forbids_pushing(said), said)
        self.assertTrue(says_to_push(said), said)
        self.assertNotIn("Tell the founder exactly this and stop", said)


class TestBesideTheFoundersItemTheFindingsAreStillTheSessions(ReviewHeldCase):
    """Criterion 3: a change to the CI workflow is the founder's to decide; the review's findings
    on the same pull request are still the session's to fix and push."""

    def founders_and_review(self) -> tuple[dict, list[str]]:
        record, problems = self.held_by_its_review(CI)
        self.assertTrue(any(item.startswith(pullrequest.DECIDES_GREEN) for item in problems),
                        f"the fixture: no change to what decides green on the list {problems}")
        return record, problems

    def test_the_hand_off_pushes_the_fix_and_forbids_a_push_for_the_founders_item(self):
        record, problems = self.founders_and_review()
        said = pullrequest.stop_demand(record, problems, accepted=True)
        self.assertTrue(forbids_pushing(said), said)
        self.assertTrue(says_to_push(said), said)
        self.assertNotIn("Report exactly this to the founder and stop", said)

    def test_the_merge_refusal_pushes_the_fix_and_forbids_a_push_for_the_founders_item(self):
        record, problems = self.founders_and_review()
        said = pullrequest.merge_refusal(record, problems)
        self.assertTrue(forbids_pushing(said), said)
        self.assertTrue(says_to_push(said), said)
        self.assertNotIn("Tell the founder exactly this and stop", said)
