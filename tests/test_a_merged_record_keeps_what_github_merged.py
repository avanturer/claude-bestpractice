"""What a merged record keeps as its head, and how the repair that fills old ones writes (card 0202).

A merge the trunk's history names, settled late, kept the branch's ref as it stood then. A branch
that went on after GitHub merged it, an agent's work merged into it locally, unpushed, read as
inside the pull request, and the start never named that agent's branch (#523's shape). The head
kept is the one GitHub merged: a merge commit's second parent, or the branch's ref only where it
changed nothing the squash did not take in; else none. A record settled by its work landing keeps
the commit that landed, never a remote copy that moved past it.

Repair 0083 wrote the log once per record it filled, each write compacting it: 23 s at 1,000
merged records, inside the 30 s a session start has. It now appends them and compacts once.
"""

from __future__ import annotations

from unittest import mock

import test_a_branch_inside_a_long_merged_pull_request as long_merged
import test_a_branch_inside_a_merged_pull_request as inside
from helpers import git
from test_a_pull_request_is_recorded_as_github_has_it import pull_request
from test_closing_the_work import TreeCase

from claude_bestpractice import migrate, pullrequest, store

class AMergeSettledLate(TreeCase):
    a_branch_with_commits = inside.TestABranchInsideAMergedPullRequest.a_branch_with_commits
    agents_merged_into = inside.TestABranchInsideAMergedPullRequest.agents_merged_into
    named = inside.TestABranchInsideAMergedPullRequest.named

    def gone_on_after_the_merge(self, feature: str, agent: str = "worktree-agent-b2") -> str:
        """An agent's branch merged into `feature` locally after GitHub merged it, never pushed.
        The ref `feature` stands at then."""
        self.a_branch_with_commits(agent, f"src/{agent}.py")
        git(["checkout", "-q", feature], self.repo)
        git(["merge", "--no-ff", "-q", "-m", f"merge {agent}", agent], self.repo)
        git(["checkout", "-q", "main"], self.repo)
        return git(["rev-parse", feature], self.repo)

    def kept(self, branch: str) -> str:
        return str(pullrequest._records(self.ctx())[branch].get(pullrequest.MERGED_HEAD) or "")


class TestASquashSettledLate(AMergeSettledLate):
    def test_a_branch_that_went_on_after_it_keeps_no_moved_ref(self):
        self.agents_merged_into("speed-0185", ["worktree-agent-a1"])
        pullrequest.opened(self.ctx(), "speed-0185", "main", "s1", number=512)
        git(["merge", "--squash", "speed-0185"], self.repo)
        git(["commit", "-qm", "speed-0185 (#512)"], self.repo)
        self.trunk()
        moved = self.gone_on_after_the_merge("speed-0185")

        pullrequest.reconcile(self.ctx())

        self.assertEqual("merged", pullrequest._records(self.ctx())["speed-0185"]["state"])
        self.assertNotEqual(moved, self.kept("speed-0185"))
        self.assertIn("worktree-agent-b2", self.named())

    def test_one_that_did_not_go_on_keeps_its_ref(self):
        """#514 as before: nothing moved, so the ref is what the squash took in."""
        self.agents_merged_into("speed-0185", ["worktree-agent-a1"])
        took = git(["rev-parse", "speed-0185"], self.repo)
        pullrequest.opened(self.ctx(), "speed-0185", "main", "s1", number=512)
        git(["merge", "--squash", "speed-0185"], self.repo)
        git(["commit", "-qm", "speed-0185 (#512)"], self.repo)
        self.trunk()

        pullrequest.reconcile(self.ctx())

        self.assertEqual(took, self.kept("speed-0185"))
        self.assertNotIn("worktree-agent-a1", self.named())


class TestAMergeCommitSettledLate(AMergeSettledLate):
    def test_it_keeps_the_head_github_merged(self):
        self.agents_merged_into("speed-0185", ["worktree-agent-a1"])
        took = git(["rev-parse", "speed-0185"], self.repo)
        pullrequest.opened(self.ctx(), "speed-0185", "main", "s1", number=513)
        git(["merge", "--no-ff", "-q", "-m", "Merge pull request #513 from owner/speed-0185",
             "speed-0185"], self.repo)
        self.trunk()
        self.gone_on_after_the_merge("speed-0185")

        pullrequest.reconcile(self.ctx())

        self.assertEqual(took, self.kept("speed-0185"))
        self.assertIn("worktree-agent-b2", self.named())


class TestWorkThatLandedSettledLate(AMergeSettledLate):
    def test_it_keeps_what_landed_not_a_remote_copy_that_moved(self):
        """No number for the trunk to name: the branch's work is on the trunk, while the remote's
        copy of it went on past what merged."""
        self.agents_merged_into("feat/x", ["worktree-agent-a1"])
        landed = git(["rev-parse", "feat/x"], self.repo)
        pullrequest.opened(self.ctx(), "feat/x", "main", "s1")
        git(["merge", "--no-ff", "-q", "-m", "merge feat/x", "feat/x"], self.repo)
        self.trunk()
        moved = self.gone_on_after_the_merge("feat/x")
        git(["update-ref", "refs/remotes/origin/feat/x", moved], self.repo)
        git(["update-ref", "refs/heads/feat/x", landed], self.repo)

        pullrequest.reconcile(self.ctx())

        self.assertEqual("merged", pullrequest._records(self.ctx())["feat/x"]["state"])
        self.assertEqual(landed, self.kept("feat/x"))
        self.assertIn("worktree-agent-b2", self.named())


class TestTheRepairWritesOnce(long_merged.LongMergedCase):
    def test_it_compacts_the_log_once_however_many_it_fills(self):
        heads = {}
        for index in range(30):
            number = 100 + index
            self.merged_record(number=number, branch=f"feat/{index}")
            heads[number] = f"{index:040x}"
        self.github([pull_request(number, f"feat/{number - 100}", state="MERGED", oid=head)
                     for number, head in heads.items()])

        with mock.patch.object(store, "compact_jsonl", wraps=store.compact_jsonl) as compacted:
            self.repair()

        records = pullrequest._records(self.ctx())
        self.assertEqual({heads[100 + index] for index in range(30)},
                         {records[f"feat/{index}"][pullrequest.MERGED_HEAD] for index in range(30)})
        self.assertLessEqual(compacted.call_count, 1)

    def test_a_head_kept_gone_on_past_the_merge_is_put_right(self):
        """What 2.30.2 and 2.30.3 kept for a merge the trunk settled late: the moved ref."""
        head = self.a_release_squashed()
        self.merged_record(**{pullrequest.MERGED_HEAD: "1" * 40})
        self.github([pull_request(963, "release/1.4.0", state="MERGED", oid=head)])

        self.repair()

        self.assertEqual(head, pullrequest._records(self.ctx())["release/1.4.0"][
            pullrequest.MERGED_HEAD])

    def test_a_clone_that_had_the_repair_has_it_again(self):
        migrate._mark(self.ctx(), long_merged.REPAIR, 1, "")

        self.assertIn(long_merged.REPAIR, migrate.pending(self.ctx()))


if __name__ == "__main__":
    import unittest

    unittest.main()
