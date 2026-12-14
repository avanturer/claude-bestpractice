"""A background push left the migration-waits chat merging a number no hook had seen."""

import time
from unittest import mock

from helpers import git
from test_a_merge_is_judged_by_its_diff import DiffCase
from test_a_pull_request_is_recorded_as_github_has_it import RecordsCase, pull_request
from vibecode_bestway import pullrequest


class TestTheMergeAfterABackgroundPush(RecordsCase, DiffCase):
    def test_only_the_pr_that_empties_the_table_waits_for_migration_approval(self):
        self.accept()
        self.write("migrations/0002_purge_audit_log.sql", "DELETE FROM audit_log;\n")
        self.commit("clear the audit log")
        self.green()
        git(["push", "-q", "-u", "origin", "feat/x"], self.repo)
        # The shell returned a background task, so PostToolUse got no PR URL.
        opened = self.ran("Bash", {"command": "git push -u origin feat/x && gh pr create --fill --base main"})
        self.assertNotEqual("deny", self.decision(opened), self.reason(opened))
        self.reviewed()
        [pending] = pullrequest.outstanding(self.ctx())
        self.assertEqual(0, pending["number"])

        request = {"command": "gh pr merge 1 --merge"}
        self.github("fail")
        unavailable = self.tool("Bash", request)

        # The Stop gate gave up before the PR became visible. A merge now has new evidence.
        self.github([])
        with mock.patch("time.time", return_value=time.time() + 3600):
            pullrequest.learn_missing_number(self.ctx(), "feat/x")
        self.github([pull_request(2, "feat/other"), pull_request(1, "feat/x", oid=self.ctx().head)])
        self.forget_asks()
        blocked = self.tool("Bash", request)
        self.assertEqual("deny", self.decision(blocked), "the DELETE went through on +merge alone")
        self.assertEqual("deny", self.decision(unavailable), "an unverified number bypassed checks")
        [pending] = pullrequest.outstanding(self.ctx())
        self.assertEqual(1, pending["number"])
        other = self.tool("Bash", {"command": "gh pr merge 2 --merge"})
        self.assertNotEqual("deny", self.decision(other), self.reason(other))
        self.assertEqual(1, len(self.asked()), self.asked())

        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": "+migration"})
        merged = self.ran("Bash", request)
        self.assertNotEqual("deny", self.decision(merged), self.reason(merged))
        self.assertEqual([], pullrequest.outstanding(self.ctx()))
