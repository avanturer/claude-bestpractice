"""The trunk's follow after a merge keeps to what is left of pr-opened's time (card 0172 review).

pr-opened has fifteen seconds, and after a merge whose line's status is another command's it may
already have spent ten asking GitHub; a fetch of four and a fast-forward of eight on top ran past
them. A fast-forward stopped part way leaves part of the new trunk written over the old HEAD, the
chat told only "did not finish in time", and the next follow refused over the files it changed.
So the fetch and the merge get only what is left before a deadline pr-opened hands down, and a
merge that could not finish in it is not started, and the chat is told so.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

from helpers import git, sid
from test_the_local_trunk_follows_a_merge import AMergeOnGitHub

from claude_bestpractice import mergecheck, pullrequest, worktree
from claude_bestpractice.gitctx import resolve

NOW = 1000.0
ROOT = Path(__file__).resolve().parent.parent


class TestTheFollowKeepsToTheHooksTime(AMergeOnGitHub):
    def follow_by(self, deadline: float) -> tuple[str, list[tuple[str, float]]]:
        """Finish the merge with the clock stood at NOW and the follow due at `deadline`: what
        the chat is told, and each git call the follow ran with the time it was given."""
        real = mergecheck._run
        calls: list[tuple[str, float]] = []

        def spy(ctx, argv, timeout, given):
            calls.append((argv[1], timeout))
            return real(ctx, argv, timeout, given)

        with mock.patch.object(worktree, "_clock", lambda: NOW), \
                mock.patch.object(mergecheck, "_run", side_effect=spy):
            said = pullrequest.complete(resolve(self.tree), sid(self.tree, "S"), self.merge(),
                                        deadline=deadline)
        return said or "", calls

    def test_a_merge_that_could_not_finish_in_what_is_left_is_not_started(self):
        self.the_chat()

        said, calls = self.follow_by(NOW + worktree._FOLLOW_SECONDS - 1)

        self.assertEqual(["fetch"], [verb for verb, _ in calls])
        self.assertEqual(self.github, self.at("origin/main"))
        self.assertEqual(self.before, self.at("main"))
        self.assertEqual(self.before, self.at("HEAD"))
        self.assertIn("stays 1 commit(s) behind", said)
        self.assertIn("not started", said)

    def test_the_fetch_gets_only_what_is_left(self):
        self.the_chat()

        said, calls = self.follow_by(NOW + 1)

        self.assertEqual([("fetch", 1.0)], calls)
        self.assertEqual(self.before, self.at("HEAD"))
        self.assertIn("not started", said)

    def test_with_time_enough_the_merge_gets_all_that_is_left(self):
        self.the_chat()

        said, calls = self.follow_by(NOW + 20)

        self.assertEqual([("fetch", worktree._FETCH_SECONDS), ("merge", 20.0)], calls)
        self.assertEqual("", said)
        self.assertEqual(self.github, self.at("HEAD"))

    def test_time_the_status_spent_counts_against_the_merge(self):
        """Enough was left when the follow began; reading the tree's changes spent most of it."""
        self.the_chat()
        clock = [NOW]
        real = worktree._changed_tracked

        def slow(tree, seconds=30.0):
            found = real(tree, seconds)
            clock[0] += 5
            return found

        with mock.patch.object(worktree, "_clock", lambda: clock[0]), \
                mock.patch.object(worktree, "_changed_tracked", side_effect=slow):
            said = pullrequest.complete(resolve(self.tree), sid(self.tree, "S"), self.merge(),
                                        deadline=NOW + worktree._FOLLOW_SECONDS + 2)

        self.assertEqual(self.before, self.at("HEAD"))
        self.assertIn("not started", said)

    def test_a_status_cut_off_by_the_deadline_is_said(self):
        """The tree's changes could not be read before the deadline: the chat hears why its
        trunk stays behind, not nothing."""
        self.the_chat()
        clock = [NOW]

        def timed_out(*called):
            clock[0] += called[-1]
            return None

        with mock.patch.object(worktree, "_clock", lambda: clock[0]), \
                mock.patch.object(worktree, "_changed_tracked", side_effect=timed_out):
            said = pullrequest.complete(resolve(self.tree), sid(self.tree, "S"), self.merge(),
                                        deadline=NOW + 20)

        self.assertEqual(self.before, self.at("HEAD"))
        self.assertIn("not started", said)

    def test_a_trunk_no_tree_has_out_still_moves_with_little_left(self):
        """Moving the ref alone is one atomic `update-ref`, which nothing can stop part way."""
        git(["checkout", "-q", "-b", "founder-notes"], self.repo)

        said, _ = self.follow_by(NOW + 2)

        self.assertEqual("", said)
        self.assertEqual(self.github, self.at("main"))


class TestTheDeadlineIsHandedDown(AMergeOnGitHub):
    def test_complete_hands_its_deadline_to_the_follow(self):
        with mock.patch.object(worktree, "follow_the_trunk", return_value="") as follow:
            pullrequest.complete(resolve(self.tree), sid(self.tree, "S"), self.merge(),
                                 deadline=42.0)
        self.assertEqual(42.0, follow.call_args.args[2])

    def test_pr_opened_hands_down_what_is_left_of_its_time(self):
        source = (ROOT / "plugin" / "bin" / "pr-opened").read_text(encoding="utf-8")
        self.assertIn("pullrequest.follow_deadline(_STARTED)", source)

    def test_the_hooks_time_is_the_one_hooks_json_gives_it(self):
        hooks = json.loads((ROOT / "plugin" / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        given = [hook.get("timeout") for entries in hooks["hooks"].values() for entry in entries
                 for hook in entry.get("hooks", []) if "bin/pr-opened" in hook.get("command", "")]
        self.assertTrue(given)
        self.assertEqual({pullrequest.MERGE_HOOK_SECONDS}, set(given))

    def test_a_merge_github_was_not_asked_about_has_time_for_both(self):
        self.assertGreaterEqual(pullrequest.follow_deadline(0.0),
                                worktree._FETCH_SECONDS + worktree._FOLLOW_SECONDS)
