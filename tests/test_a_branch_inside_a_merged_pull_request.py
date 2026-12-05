"""A branch inside a pull request that merged is not work nobody is coming back to (card 0190).

The session start's NOBODY IS COMING BACK TO THESE line named local agent branches whose tips sat
inside the head of a merged, squashed pull request opened from another branch: the agents'
branches were merged into it locally, the pull request was squash-merged, and every one of them
stayed `--no-merged` to the trunk, so the line called them work that never arrived and advised
opening a pull request for each (#514). On one clone 15 of 27 treeless local branches were in it.
"""

from __future__ import annotations

import json
import os
import time
from unittest import mock

import test_closing_the_work as closing
from helpers import git
from test_closing_the_work import TreeCase

from claude_bestpractice import pullrequest, store


class TestABranchInsideAMergedPullRequest(TreeCase):
    def a_branch_with_commits(self, name: str, path: str, hours_ago: float = 96.0,
                              start: str = "main") -> None:
        """A branch off `start` with one commit on `path`, `hours_ago` old by its committer date."""
        when = time.strftime("%Y-%m-%dT%H:%M:%S+0000", time.gmtime(time.time() - hours_ago * 3600))
        git(["checkout", "-q", "-b", name, start], self.repo)
        self.write(path, f"# {name}\n")
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}):
            git(["add", "-A"], self.repo)
            git(["commit", "-qm", f"work on {name}"], self.repo)
        git(["checkout", "-q", "main"], self.repo)

    def agents_merged_into(self, feature: str, agents: list[str]) -> None:
        """Each agent's branch merged into `feature` locally, and `feature` moved on past them:
        each agent's file changed again, so no agent's content is the trunk's after the squash."""
        for agent in agents:
            self.a_branch_with_commits(agent, f"src/{agent}.py")
        git(["checkout", "-q", "-b", feature, "main"], self.repo)
        for agent in agents:
            git(["merge", "--no-ff", "-q", "-m", f"merge {agent}", agent], self.repo)
            self.write(f"src/{agent}.py", f"# {agent}, finished on {feature}\n")
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", f"finish {feature}"], self.repo)
        git(["checkout", "-q", "main"], self.repo)

    def squash_merged(self, feature: str, number: int) -> None:
        """`feature`'s pull request, opened here, squash-merged on GitHub as GitHub writes it, and
        settled by what the trunk says; then its branch reaped, as the sweep does a squashed one."""
        pullrequest.opened(self.ctx(), feature, "main", "s1", number=number)
        git(["merge", "--squash", feature], self.repo)
        git(["commit", "-qm", f"{feature} (#{number})"], self.repo)
        self.trunk()
        pullrequest.reconcile(self.ctx())
        self.assertEqual("merged", pullrequest._records(self.ctx())[feature]["state"],
                         "precondition: the pull request is settled as merged")
        git(["branch", "-D", feature], self.repo)

    def named(self) -> list[str]:
        return [name for name, _age in pullrequest.branches_without_one(self.ctx(), hours=12)]

    def test_an_agent_branch_inside_a_squashed_pull_request_is_not_named(self):
        self.agents_merged_into("speed-0185", ["worktree-agent-a1", "worktree-agent-a2"])
        self.a_branch_with_commits("chore/never-sent", "src/orphan.py")
        self.squash_merged("speed-0185", 512)

        self.assertEqual(["chore/never-sent"], self.named())

    def test_one_whose_record_kept_no_merged_head_is_still_named(self):
        """A record settled before the merged head was kept: the branch's own ref is no answer, as
        it may have moved since the merge (#523, card 0200), and the line still names it."""
        self.agents_merged_into("speed-0185", ["worktree-agent-a1"])
        pullrequest.opened(self.ctx(), "speed-0185", "main", "s1", number=512)
        path = store.tier_b(self.ctx(), pullrequest.PR_FILE)
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
        path.write_text("".join(json.dumps({**row, "state": "merged", "settled_at": time.time()})
                                + "\n" for row in rows), encoding="utf-8")

        self.assertEqual(["worktree-agent-a1"], self.named())

    def test_a_branch_inside_a_pull_request_closed_unmerged_is_still_named(self):
        self.agents_merged_into("feat/dropped", ["worktree-agent-a3"])
        pullrequest.opened(self.ctx(), "feat/dropped", "main", "s1", number=600)
        pullrequest.settle(self.ctx(), "feat/dropped", pullrequest.CLOSED)

        self.assertEqual(["worktree-agent-a3"], self.named())

    def test_a_merged_head_git_no_longer_has_hides_nothing(self):
        """A head gone from the object store (the branch deleted, then collected) names no
        commit: the other heads still answer, and the line still names what is outside them."""
        self.agents_merged_into("speed-0185", ["worktree-agent-a1"])
        self.a_branch_with_commits("chore/never-sent", "src/orphan.py")
        self.squash_merged("speed-0185", 512)
        path = store.tier_b(self.ctx(), pullrequest.PR_FILE)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"branch": "feat/collected", "base": "main", "number": 9,
                                     "state": "merged", "opened_at": time.time(),
                                     "settled_at": time.time(),
                                     pullrequest.MERGED_HEAD: "1" * 40}) + "\n")

        self.assertEqual(["chore/never-sent"], self.named())

    def test_the_start_names_what_is_outside_it_and_not_what_is_inside(self):
        """What the founder reads: the line `claude-bp status` keeps from the start (card 0101)."""
        self.agents_merged_into("speed-0185", ["worktree-agent-a1"])
        self.a_branch_with_commits("chore/never-sent", "src/orphan.py")
        self.squash_merged("speed-0185", 512)
        said = closing.TestTheBoardSaysIt.board(self)
        line = next((row for row in said.splitlines() if "NOBODY IS COMING BACK" in row), "")
        self.assertIn("chore/never-sent", line, said)
        self.assertNotIn("worktree-agent-a1", line)


if __name__ == "__main__":
    import unittest

    unittest.main()
