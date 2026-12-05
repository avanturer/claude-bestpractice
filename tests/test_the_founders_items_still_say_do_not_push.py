"""Card 0170, what stays: a list of only the founder's items still says "do not push".

A change to what decides green is the founder's to decide, and a fix pushed to make the check pass
is the thing the gate exists to stop (decision 0120). Card 0170 narrows "do not push" to the
founder's items; these hold it there, on the hand-off and on the merge refusal alike.
"""

from __future__ import annotations

import test_a_merge_is_judged_by_its_diff as judged
from test_a_review_finding_is_fixed_and_pushed import CI, forbids_pushing

from claude_bestpractice import mergecheck, pullrequest


class OnlyTheFoundersCase(judged.DiffCase):
    """A pull request of feat/x changing the CI workflow, green, the founder's `+merge` said
    before they saw it, and a reviewer that read the diff as it stands and came back clean."""

    def only_the_founders(self) -> tuple[dict, list[str]]:
        self.ready(CI)
        self.reviewed()
        problems = pullrequest.blockers(self.ctx(), "main", "feat/x")
        self.assertTrue(problems, "the fixture: nothing on the list")
        self.assertTrue(all(item.startswith(pullrequest.DECIDES_GREEN) for item in problems),
                        f"the fixture: an item that is not the founder's {problems}")
        self.assertFalse(any(mergecheck.the_sessions(item) for item in problems), problems)
        return pullrequest._records(self.ctx())["feat/x"], problems


class TestTheFoundersItemsAloneStillSayDoNotPush(OnlyTheFoundersCase):
    def test_the_hand_off_says_report_and_stop_and_do_not_push(self):
        record, problems = self.only_the_founders()
        said = pullrequest.stop_demand(record, problems, accepted=True)
        self.assertTrue(forbids_pushing(said), said)
        self.assertIn("Report exactly this to the founder and stop", said)

    def test_the_merge_refusal_says_tell_the_founder_and_do_not_push(self):
        record, problems = self.only_the_founders()
        said = pullrequest.merge_refusal(record, problems)
        self.assertTrue(forbids_pushing(said), said)
        self.assertIn("Tell the founder exactly this and stop", said)
