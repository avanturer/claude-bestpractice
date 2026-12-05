"""After a merge the gate let through, the clone's trunk is the trunk GitHub has (card 0172, #500).

`gh pr merge` merges on GitHub and fetches nothing, and `pullrequest.complete`, which finishes a
merge the gate held, moved no ref. A chat merged #60 to #76 overnight while the clone's `main`
stayed at the commit it had at 00:09 msk and the main checkout with it, so a chat starting there
began on code the trunk had replaced. Decision 0061 levels the main checkout only at a session
start in it with no other session there, and a chat that merges all night never starts again.

The trunk follows by fast-forward only: never over a commit the clone has and GitHub does not,
never in a main checkout holding a change to a tracked file, never under another chat's session.
Where it cannot follow, the chat that merged is told why.
"""

from __future__ import annotations

from helpers import RepoCase, add_origin, another_clone, git, push_from, session_record_for, sid

from claude_bestpractice import pullrequest, sessions
from claude_bestpractice.gitctx import resolve


class AMergeOnGitHub(RepoCase):
    """A clone whose main checkout is on `main`, a chat in its own tree on `feat-x`, and GitHub's
    `main` one commit ahead: the squash `gh pr merge 7` just made, which nothing here fetched."""

    def setUp(self) -> None:
        super().setUp()
        self.origin = add_origin(self.repo, self.tmp)
        self.before = git(["rev-parse", "main"], self.repo)
        self.tree = self.add_worktree("feat-x")
        self.github_clone = another_clone(self.origin, self.tmp / "github")
        self.github = self.merged_on_github("src/merged.py", "merged = True\n")

    def merged_on_github(self, rel: str, text: str) -> str:
        """One more commit on GitHub's `main`, as a merge there writes it; its sha."""
        push_from(self.github_clone, "main", rel, text)
        return git(["rev-parse", "HEAD"], self.github_clone)

    def the_chat(self, where=None) -> str:
        """The merging chat, registered in `where` (its tree by default) as a live session."""
        where = where or self.tree
        ctx = resolve(where)
        sessions.register(ctx, session_record_for(ctx, sid(where, "S")))
        return sid(where, "S")

    def merge(self, **changes) -> dict:
        """The merge of feat-x into the trunk as pre-tool holds it."""
        return {"branch": "feat-x", "head": "feat-x", "base": "main", "number": 7,
                "session": sid(self.tree, "S"), **changes}

    def merged(self, **changes) -> str:
        """Finish that merge as `pr-opened` does once it ran; what the merging chat is told."""
        said = pullrequest.complete(resolve(self.tree), sid(self.tree, "S"), self.merge(**changes))
        return said or ""

    def at(self, ref: str) -> str:
        return git(["rev-parse", ref], self.repo)


class TestTheLocalTrunkFollows(AMergeOnGitHub):
    def test_the_main_checkout_holds_what_github_merged(self):
        """Criterion 1: `main`, `origin/main` and the main checkout's files are GitHub's
        trunk. A file only the founder has, untracked and not the trunk's, stays as it was."""
        self.the_chat()
        (self.repo / "notes.txt").write_text("the founder's, untracked\n", encoding="utf-8")

        self.merged()

        self.assertEqual(self.github, self.at("main"))
        self.assertEqual(self.github, self.at("origin/main"))
        self.assertEqual(self.github, self.at("HEAD"))
        self.assertEqual("merged = True\n",
                         (self.repo / "src" / "merged.py").read_text(encoding="utf-8"))
        self.assertEqual("the founder's, untracked\n",
                         (self.repo / "notes.txt").read_text(encoding="utf-8"))

    def test_a_trunk_no_tree_has_out_moves_as_a_branch(self):
        """Criterion 2: the main checkout on another branch keeps it, and `main` still moves."""
        git(["checkout", "-q", "-b", "founder-notes"], self.repo)

        self.merged()

        self.assertEqual(self.github, self.at("main"))
        self.assertEqual("founder-notes", git(["branch", "--show-current"], self.repo))
        self.assertEqual(self.before, self.at("HEAD"))

    def test_the_merging_chats_own_record_in_the_main_checkout_does_not_hold_it_back(self):
        """Criterion 3: the chat that merged also stands in the main checkout (it coordinates
        from there, as the overnight chat did): it is not another session in it."""
        self.the_chat(self.repo)
        self.the_chat()

        self.merged()

        self.assertEqual(self.github, self.at("main"))
        self.assertEqual(self.github, self.at("HEAD"))

    def test_the_merge_hook_moves_it(self):
        """Criterion 1 through the hook: the PostToolUse of `gh pr merge 7 --squash` that
        pre-tool let through and held."""
        self.the_chat()
        pullrequest.hold(resolve(self.tree), "toolu_merge_7", self.merge())

        proc = self.run_hook("pr-opened", {
            "session_id": "S", "hook_event_name": "PostToolUse", "tool_name": "Bash",
            "tool_input": {"command": "gh pr merge 7 --squash"}, "tool_use_id": "toolu_merge_7",
        }, cwd=self.tree)

        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(self.github, self.at("main"))

    def test_with_github_out_of_reach_it_follows_the_trunk_the_clone_last_fetched(self):
        """Criterion 8: the fetch fails, nothing raises, the pull request is still settled, and
        `main` follows `origin/main` as this clone holds it."""
        self.the_chat()
        pullrequest.opened(resolve(self.tree), "feat-x", "main", sid(self.tree, "S"), number=7)
        git(["fetch", "-q", "origin"], self.repo)
        git(["remote", "set-url", "origin", str(self.tmp / "gone.git")], self.repo)

        self.merged()

        self.assertEqual(self.github, self.at("main"))
        self.assertNotIn("feat-x", [row.get("branch") for row in
                                    pullrequest.outstanding(resolve(self.tree))])

    def test_a_queued_merge_moves_nothing_and_the_merge_that_runs_does(self):
        """Criterion 7: `gh pr merge --auto` has merged nothing yet, so nothing follows it."""
        self.the_chat()

        self.merged(queued=True)
        self.assertEqual(self.before, self.at("main"))

        self.merged()
        self.assertEqual(self.github, self.at("main"))


class TestItNeverMovesWhatIsNotItsToMove(AMergeOnGitHub):
    def test_a_changed_tracked_file_keeps_the_main_checkout_and_is_named(self):
        """Criterion 4: a change to a tracked file the trunk does not touch, which git would
        fast-forward over: the main checkout is still not moved, and the file is named."""
        self.the_chat()
        (self.repo / "README.md").write_text("the founder's edit\n", encoding="utf-8")

        said = self.merged()

        self.assertEqual(self.before, self.at("main"))
        self.assertEqual("the founder's edit\n", (self.repo / "README.md").read_text(encoding="utf-8"))
        self.assertFalse((self.repo / "src" / "merged.py").exists())
        self.assertIn("README.md", said)
        self.assertIn("behind", said)

    def test_a_staged_file_keeps_the_main_checkout_and_is_named(self):
        """Criterion 4: staged and not yet committed is uncommitted work too."""
        self.the_chat()
        (self.repo / "draft.py").write_text("draft = 1\n", encoding="utf-8")
        git(["add", "draft.py"], self.repo)

        said = self.merged()

        self.assertEqual(self.before, self.at("main"))
        self.assertIn("draft.py", said)

    def test_a_trunk_with_a_commit_of_its_own_is_not_moved_and_says_how_many(self):
        """Criterion 5: never a change that is not a fast-forward."""
        self.the_chat()
        self.write("src/mine.py", "mine = 1\n")
        mine = self.commit("only in this clone")

        said = self.merged()

        self.assertEqual(mine, self.at("main"))
        self.assertIn("1 commit", said)
        self.assertIn("main", said)

    def test_another_chat_in_the_main_checkout_keeps_it_and_the_merging_chat_is_told(self):
        """Criterion 6: decision 0061's reason holds; a session reading there would have its
        files change under it."""
        self.the_chat()
        self.the_other = sid(self.repo, "B")
        sessions.register(self.ctx(), self.session_record(self.the_other))

        said = self.merged()

        self.assertEqual(self.before, self.at("main"))
        self.assertIn("main", said)
        self.assertIn("behind", said)

    def test_an_ignored_file_the_trunk_now_tracks_is_kept_and_the_refusal_said(self):
        """Criterion 4: git writes over an ignored file without a word unless told not to; the
        founder's own copy stays, and so does the checkout."""
        self.the_chat()
        self.github = self.merged_on_github("local.json", '{"key": "the trunk"}\n')
        exclude = self.repo / ".git" / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write("local.json\n")
        (self.repo / "local.json").write_text('{"key": "the founder"}\n', encoding="utf-8")

        said = self.merged()

        self.assertEqual('{"key": "the founder"}\n',
                         (self.repo / "local.json").read_text(encoding="utf-8"))
        self.assertEqual(self.before, self.at("HEAD"))
        self.assertIn("main", said)
