"""Issue #220: isolation was solved and CLOSING the work was not.

Measured on a repository with three to eight parallel sessions: thirty-eight worktrees
besides the main checkout, fifteen of them standing over a branch already merged into
main, twenty-eight without a commit in seven days, and a hundred and thirty-five local
branches of which thirty-one were merged and undeleted. The rule that said to remove a
tree after its merge was written in that project's own instructions the whole time.

So the founder's instruction, in their words: "когда из ворктри уже все замерджили и
модель даже ВСЕ свои задачи закрыла то она сама его удаляла, так ничего мы не теряем и
меня не будет тыркать она с разрешением и засариваться не будет".
"""

from __future__ import annotations

import re
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase, git, session_record_for, sid

from claude_bestpractice import hostos, plan, pullrequest, worktree
from claude_bestpractice.gitctx import resolve


class TreeCase(RepoCase):
    """A repository with a trunk ref, and one tree this plugin provisioned for one session."""

    def setUp(self) -> None:
        super().setUp()
        self.session = sid(self.repo, "s1")
        self.write("src/app.py", "x = 1\n")
        self.commit("a history to branch from")
        self.trunk()

    def trunk(self) -> None:
        """The remote's copy of the trunk, where a fetch would leave it (decision 0137)."""
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.repo)

    def a_tree(self, task: str = "the work") -> tuple:
        tree = worktree.provision(self.ctx(), task, self.session)
        self.assertIsNotNone(tree, "precondition: the plugin provisioned a tree")
        branch = git(["rev-parse", "--abbrev-ref", "HEAD"], tree)
        self.assertEqual("", git(["status", "--porcelain"], tree),
                         "precondition: a fresh tree is clean")
        return tree, branch

    def work_in(self, tree, name: str = "src/feature.py") -> None:
        path = tree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("y = 2\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", "the work"], tree)

    def merge(self, branch: str, squash: bool = False) -> None:
        if squash:
            git(["merge", "--squash", branch], self.repo)
            git(["commit", "-qm", f"squash {branch}"], self.repo)
        else:
            git(["merge", "--no-ff", "-q", "-m", f"merge {branch}", branch], self.repo)
        self.trunk()

    def a_closed_card(self, paths=("src/feature.py",)) -> None:
        task = plan.add(self.ctx(), "the work", paths=list(paths), done_when="stated")
        plan.claim(self.ctx(), task.id, self.session, "feat/the-work")
        plan.complete(self.ctx(), task.id)

    def left_alone(self, tree) -> None:
        """Backdate everything that says a tree was touched, past the board's quiet window.

        The board names a tree as nobody's only once nothing has touched it for a while — a
        branch cut from the trunk a second ago is in the trunk too, and somebody is in it.
        """
        import os
        import time

        long_ago = time.time() - worktree._QUIET_SECONDS - 60
        meta = worktree._gitdir_of(tree)
        for path in (tree, *((meta / "HEAD", meta / "index", meta / "logs" / "HEAD") if meta else ())):
            if path.exists():
                os.utime(path, (long_ago, long_ago))

    def an_ignored_export(self, tree, rel: str = "data/photos/1.jpg") -> None:
        """Data nothing else has, in a path the clone ignores — what the founder lost."""
        exclude = self.repo / ".git" / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write("data/\n__pycache__/\nnode_modules/\n.env\n")
        path = tree / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\xff\xd8 a photo for the store listing")


class TestAFinishedTreeRemovesItself(TreeCase):
    def test_merged_work_and_a_clear_board_takes_the_tree_and_the_branch(self):
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()

        gone = worktree.release_mine(self.ctx(), self.session)

        self.assertEqual((str(tree), branch), gone[:2])
        self.assertFalse(tree.is_dir(), "the tree is still on disk")
        self.assertNotIn(branch, git(["branch", "--format=%(refname:short)"], self.repo))

    def test_a_squash_merge_takes_the_branch_too(self):
        """What `git branch -d` cannot see. A squash rewrites the commits, so the branch tip
        is an ancestor of nothing — and squash is how this repository's own merges land, so
        `-d` refusing would leave a branch behind every single time."""
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch, squash=True)
        self.a_closed_card()

        self.assertEqual((str(tree), branch),
                         worktree.release_mine(self.ctx(), self.session)[:2])
        self.assertNotIn(branch, git(["branch", "--format=%(refname:short)"], self.repo))

    def test_a_branch_whose_follow_up_undoes_part_of_what_landed_stays(self):
        """Squash-merged, then a commit on the same branch puts one of its files back. That
        file no longer differs from where the branch began, so the net diff did not name it,
        every file it did name was in the trunk, and the sweep any sibling's release runs
        took the only commit holding the revert with `-D`. Measured against 2.3.0."""
        beside = self.repo.parent / "wt-pricing"
        git(["worktree", "add", "-q", "-b", "fix/pricing", str(beside)], self.repo)
        (beside / "src" / "app.py").write_text("x = 2\n", encoding="utf-8")
        (beside / "src" / "rounding.py").write_text("MODE = 'up'\n", encoding="utf-8")
        git(["add", "-A"], beside)
        git(["commit", "-qm", "price and round"], beside)
        self.merge("fix/pricing", squash=True)
        (beside / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
        git(["commit", "-qam", "put the price back"], beside)
        git(["worktree", "remove", str(beside)], self.repo)

        worktree.reap_merged_branches(self.ctx())

        self.assertIn("fix/pricing", git(["branch", "--format=%(refname:short)"], self.repo),
                      "a commit no trunk holds went with the branch")

    def test_a_tree_a_live_session_stands_in_is_kept_though_its_maker_is_gone(self):
        """`/clear` gives the conversation a new id, and the tree's record still names the one
        that made it. The sweep asked only whether THAT session was live, so the first sibling
        to start removed the tree the conversation was working in. Measured against 2.3.0."""
        from claude_bestpractice import sessions
        from claude_bestpractice.gitctx import resolve

        from helpers import session_record_for

        tree, _branch = self.a_tree()
        self.work_in(tree)
        sessions.register(self.ctx(), session_record_for(resolve(tree), "after-clear"))

        self.assertEqual([], worktree.reap_unused(self.ctx(), {sid(self.repo, "a-sibling")}))
        self.assertTrue(tree.is_dir(), "the tree a live session stood in was removed")

    def test_the_registry_entry_goes_with_it(self):
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()
        worktree.release_mine(self.ctx(), self.session)
        self.assertIsNone(worktree.mine(self.ctx(), self.session))

    def test_the_next_write_is_sent_to_a_fresh_tree(self):
        """The cost this accepts, stated as a test: the session gets a NEW tree, cut from a
        trunk that has moved on, rather than the stale one it just finished in."""
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()
        worktree.release_mine(self.ctx(), self.session)

        again = worktree.provision(self.ctx(), "the next thing", self.session)
        self.assertTrue(again.is_dir())
        self.assertNotEqual(branch, git(["rev-parse", "--abbrev-ref", "HEAD"], again))


class TestTheStopGateIsWhereItHappens(TreeCase):
    """Not the sweep that runs when the session is already dead — the turn that finishes
    the work. The founder's complaint is not that trees are never collected; it is that
    they pile up while they are being worked in, and that being asked is the other half."""

    def a_finished_session(self):
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()
        record = self.session_record("s1")
        record.worktree = tree.as_posix()
        from claude_bestpractice import sessions
        sessions.register(self.ctx(), record)
        return tree, branch

    def stop(self):
        return self.run_hook("evidence-gate", {
            "session_id": "s1", "hook_event_name": "Stop", "stop_hook_active": False,
        })

    def test_the_turn_that_finishes_the_work_puts_the_tree_away(self):
        tree, _branch = self.a_finished_session()
        proc = self.stop()
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertFalse(tree.is_dir(), f"the tree survived the Stop gate: {proc.stdout}")

    def test_it_says_so_and_says_where_the_shell_is_now(self):
        """A directory that is simply gone reads as lost work, and a shell standing in one
        fails on `getcwd` at the next call. Both are answered in the same line."""
        import json

        tree, _branch = self.a_finished_session()
        payload = json.loads(self.stop().stdout or "{}")
        said = payload.get("systemMessage", "")
        self.assertIn(str(tree), said)
        self.assertIn(f"cd {self.repo}", said)
        self.assertNotIn("hookSpecificOutput", payload,
                         "a shell in the main checkout was held to leave a tree it is not in")

    def test_a_shell_standing_in_the_tree_is_asked_to_leave_while_the_turn_is_open(self):
        """#271. The hook runs in the tree the shell stands in, from 2.1.280. With the tree
        gone the next command runs nowhere, and a session that entered with `EnterWorktree`
        has every git command aimed elsewhere refused. Told at its next tool call, it was
        never told: those hooks run outside every repository."""
        import json

        from claude_bestpractice import sessions

        tree, _branch = self.a_finished_session()
        for where in (self.repo, tree):
            ctx = resolve(where)
            sessions.register(ctx, session_record_for(ctx, sid(where, "s1")))
        proc = self.run_hook("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                               "stop_hook_active": False}, cwd=tree)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertFalse(tree.is_dir(), f"the tree survived the Stop gate: {proc.stdout}")
        asked = json.loads(proc.stdout or "{}").get("hookSpecificOutput", {})
        self.assertIn('Call `ExitWorktree` with action "keep"', asked.get("additionalContext", ""))
        self.assertIn(f"cd {self.repo}", asked.get("additionalContext", ""))

    def test_switched_off_it_leaves_the_tree(self):
        self.configure(remove_finished_trees=False)
        self.commit("the founder's switch")
        tree, _branch = self.a_finished_session()
        self.stop()
        self.assertTrue(tree.is_dir())


class TestWhatKeepsATreeStanding(TreeCase):
    def test_unmerged_commits_keep_it(self):
        tree, _branch = self.a_tree()
        self.work_in(tree)
        self.a_closed_card()
        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue(tree.is_dir())

    def test_one_untracked_file_keeps_it(self):
        """git's own test, and the reason this is safe: `git worktree remove` without
        `--force` refuses a tree with anything in it, so the conditions here only decide
        whether to ASK."""
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()
        (tree / "notes.txt").write_text("half an idea\n", encoding="utf-8")

        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue(tree.is_dir())
        self.assertTrue((tree / "notes.txt").is_file(), "it deleted somebody's file")

    def test_an_ignored_file_nothing_else_has_keeps_it(self):
        """git's refusal covers modified and untracked files and nothing it ignores: measured
        on a founder's repository, a tree that read clean went with 75 exported photos in it.
        So the ignored files are asked too, and only what comes back by itself may go."""
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()
        self.an_ignored_export(tree)

        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue((tree / "data" / "photos" / "1.jpg").is_file(), "it deleted the export")

    def test_what_any_tree_grows_back_does_not_keep_it(self):
        """Caches, bytecode, a dependency tree, and a `.env` the main checkout holds byte for
        byte: all of it comes back on its own, and keeping the tree for it is the pile. The
        dependency tree beside the `package.json` it is installed from (card 0039)."""
        self.write("package.json", '{"name": "app"}\n')
        self.commit("a package")
        self.trunk()
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()
        self.an_ignored_export(self.repo)
        for rel, body in (("src/__pycache__/app.cpython-313.pyc", b"\x00"),
                          ("node_modules/left-pad/index.js", b"module.exports = 1\n"),
                          (".env", b"API=1\n")):
            (tree / rel).parent.mkdir(parents=True, exist_ok=True)
            (tree / rel).write_bytes(body)
        (self.repo / ".env").write_bytes(b"API=1\n")
        (tree / "data" / "photos").mkdir(parents=True, exist_ok=True)
        (tree / "data" / "photos" / "1.jpg").write_bytes(
            (self.repo / "data" / "photos" / "1.jpg").read_bytes())

        self.assertIsNotNone(worktree.release_mine(self.ctx(), self.session))
        self.assertFalse(tree.is_dir())

    def test_the_env_this_plugin_wrote_does_not_keep_it_and_one_edited_since_does(self):
        """`isolate_databases` writes the main checkout's `.env` on the tree's own database.
        That copy is the plugin's to make again; a line a session added to it is not."""
        self.an_ignored_export(self.repo, "data/kept-in-the-main-checkout.txt")
        (self.repo / ".env").write_text(
            "DATABASE_URL=postgresql://dev:dev@localhost:5432/shop\nAPI=1\n", encoding="utf-8")
        self.configure(isolate_databases=True)
        tree, branch = self.a_tree()
        self.assertIn(worktree.derive_db_name(self.repo.name, branch.split("/", 1)[-1]),
                      (tree / ".env").read_text(encoding="utf-8"),
                      "precondition: the plugin seeded the tree's .env on its own database")
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()

        self.assertEqual([], worktree.lost_with(self.ctx(), tree))
        with (tree / ".env").open("a", encoding="utf-8") as handle:
            handle.write("STRIPE_KEY=set-by-hand-in-this-tree\n")
        self.assertEqual([".env"], worktree.lost_with(self.ctx(), tree))
        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))

    def test_an_uncommitted_change_keeps_it(self):
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()
        (tree / "src" / "feature.py").write_text("y = 3  # still working\n", encoding="utf-8")
        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue(tree.is_dir())

    def test_a_card_still_in_flight_keeps_it(self):
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()
        second = plan.add(self.ctx(), "more to do", paths=["src/app.py"], done_when="stated")
        plan.claim(self.ctx(), second.id, self.session, branch)

        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue(tree.is_dir())

    def test_a_paused_card_on_this_branch_keeps_it(self):
        """Pausing clears the owner by design, so "nothing is mine" is true of a card this
        session parked ten seconds ago. Read by branch for exactly that reason."""
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()
        parked = plan.add(self.ctx(), "half done", paths=["src/app.py"], done_when="stated")
        plan.claim(self.ctx(), parked.id, self.session, branch)
        plan.pause(self.ctx(), parked.id, "waiting on the founder")

        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue(tree.is_dir())

    def test_a_session_that_has_closed_nothing_keeps_it(self):
        """An empty branch is trivially merged, so without this the tree a session was just
        given would be taken away before it wrote a line in it."""
        tree, _branch = self.a_tree()
        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue(tree.is_dir())

    def test_the_main_checkout_is_never_removed(self):
        """The one directory in the clone that must outlive every session: the ledger, the
        config and the Tier A records all live in it."""
        self.a_closed_card()
        worktree.record(self.ctx(), "main-as-a-tree", str(self.repo), "main", True, self.session)
        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue((self.repo / "src" / "app.py").is_file())

    def test_a_tree_this_plugin_did_not_make_is_left_alone(self):
        outside = self.add_worktree("somebody-elses-tree")
        self.a_closed_card()
        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue(outside.is_dir())

    def test_the_founder_can_switch_it_off(self):
        """`remove_finished_trees: false` leaves the tree standing and the line naming it."""
        from claude_bestpractice import config

        self.configure(remove_finished_trees=False)
        self.assertFalse(config.load(self.ctx()).remove_finished_trees)


if __name__ == "__main__":
    unittest.main()


class TestALedgerCopyIsNotWork(TreeCase):
    """Issue #254's other half. A transition run from another tree now moves this tree's
    copy of a card on disk and never in its index, so a tree cut from a trunk that still
    tracks the cards shows that copy as a tracked file deleted — and `git worktree remove`
    refuses the tree over a card the main checkout holds. Every such tree would have stood
    forever, which is #220 coming back through the fix for #254."""

    def setUp(self) -> None:
        super().setUp()
        worktree.hide(self.ctx())
        self.tracked = plan.add(self.ctx(), "a card the trunk tracks", paths=["src/app.py"],
                                done_when="stated")
        git(["add", "-f", "--", str(self.tracked.path)], self.repo)
        self.commit("commit the ledger, as this repository's founder had")
        self.trunk()

    def a_finished_tree_holding_a_copy(self) -> tuple:
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()
        plan.complete(self.ctx(), self.tracked.id)
        self.assertEqual("", git(["diff", "--cached", "--name-only"], tree),
                         "precondition: nothing of the move reached the tree's index")
        self.assertIn(self.tracked.path.name, git(["ls-files", "--deleted"], tree),
                      "precondition: the copy moved on the tree's disk")
        return tree, branch

    def test_the_finished_tree_is_still_removed(self):
        tree, branch = self.a_finished_tree_holding_a_copy()
        self.assertEqual((str(tree), branch), worktree.release_mine(self.ctx(), self.session)[:2])
        self.assertFalse(tree.is_dir())

    def test_a_real_file_beside_the_copy_still_keeps_it(self):
        tree, _branch = self.a_finished_tree_holding_a_copy()
        (tree / "notes.txt").write_text("half an idea\n", encoding="utf-8")

        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue((tree / "notes.txt").is_file(), "it deleted somebody's file")

    def test_a_tree_that_stays_keeps_its_index_as_it_was(self):
        """Nothing is set aside for a removal git is going to refuse anyway."""
        tree, branch = self.a_finished_tree_holding_a_copy()
        (tree / "notes.txt").write_text("half an idea\n", encoding="utf-8")
        worktree.release_now(self.ctx(), tree)

        copy = self.tracked.path.relative_to(self.repo).as_posix()
        self.assertTrue(git(["ls-files", "-v", "--", copy], tree).startswith("H "),
                        "the copy was marked in the index of a tree that stayed")

    def test_a_card_this_tree_added_to_git_keeps_it(self):
        """Only what the trunk handed the tree is a copy. A card added here is not, even one
        the main checkout holds under the same name."""
        tree, branch = self.a_tree()
        self.work_in(tree)
        self.merge(branch)
        self.a_closed_card()
        held = next(card for card in plan.load_all(self.ctx(), plan.DONE)
                    if card.id != self.tracked.id)
        added = tree / held.path.relative_to(self.repo)
        added.parent.mkdir(parents=True, exist_ok=True)
        added.write_text("added here\n", encoding="utf-8")
        git(["add", "-f", "--", str(added)], tree)

        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue(tree.is_dir())

    def test_a_card_the_main_checkout_does_not_hold_keeps_it(self):
        """Only a COPY is set aside. A tracked card nowhere in the ledger is not one."""
        tree, _branch = self.a_finished_tree_holding_a_copy()
        for state in plan.STATES:
            for card in (plan.plan_dir(self.ctx(), state)).glob(f"{self.tracked.id}-*.md"):
                card.unlink()

        self.assertIsNone(worktree.release_mine(self.ctx(), self.session))
        self.assertTrue(tree.is_dir())


class TestTheBoardNamesWhatNobodyWillComeBackTo(TreeCase):
    """The other half of #220's first two sections: what the plugin may NOT remove, it says
    out loud — a tree another tool made, a branch that never became a pull request, a pull
    request nobody has touched in a month."""

    def a_tree_nobody_made_for_us(self, name: str = "hand-rolled") -> object:
        tree = self.add_worktree(name)
        (tree / "src").mkdir(parents=True, exist_ok=True)
        (tree / "src" / "hand.py").write_text("z = 3\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", "by hand"], tree)
        git(["merge", "--no-ff", "-q", "-m", f"merge {name}", name], self.repo)
        self.trunk()
        self.left_alone(tree)
        return tree

    def test_a_merged_tree_that_is_not_ours_is_named(self):
        tree = self.a_tree_nobody_made_for_us()
        found = worktree.needs_a_decision(self.ctx())
        self.assertEqual([(str(tree), "hand-rolled", "")], found)

    def a_squashed_tree_nobody_made_for_us(self, name: str) -> object:
        """A tree over a branch whose work reached the trunk as one squash commit, as this
        founder's pull requests do: its tip is an ancestor of nothing."""
        tree = self.add_worktree(name)
        (tree / "src").mkdir(parents=True, exist_ok=True)
        (tree / "src" / f"{name}.py").write_text("z = 3\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", "the work"], tree)
        git(["merge", "--squash", "-q", name], self.repo)
        git(["commit", "-qm", f"the work (#{len(name)})"], self.repo)
        self.trunk()
        self.left_alone(tree)
        return tree

    def test_a_squash_merged_tree_that_is_not_ours_is_named(self):
        """24 trees of a founder's clone, 22 GB, stood over squash-merged branches, and the
        board named none: their tips were an ancestor of nothing."""
        tree = self.a_squashed_tree_nobody_made_for_us("agent-a5e34e9c")
        self.assertEqual([(str(tree), "agent-a5e34e9c", "")],
                         worktree.needs_a_decision(self.ctx()))

    def test_sweep_removes_what_the_board_names_and_nothing_else(self):
        named = self.a_squashed_tree_nobody_made_for_us("agent-done")
        working = self.add_worktree("still-working")
        (working / "wip.py").write_text("q = 1\n", encoding="utf-8")
        git(["add", "-A"], working)
        git(["commit", "-qm", "wip"], working)
        self.left_alone(working)
        removed, kept, left = worktree.sweep_named(self.ctx())
        self.assertEqual([str(named)], removed)
        self.assertFalse(named.exists())
        self.assertTrue(working.is_dir())
        self.assertEqual(([], []), (kept, left))
        self.assertNotIn("agent-done", git(["branch", "--format=%(refname:short)"], self.repo))

    def test_sweep_says_why_it_keeps_each_tree_the_board_named(self):
        """It said "nothing to remove" over six named trees, and every one was kept for
        ignored files the message never mentioned (#285)."""
        tree = self.a_squashed_tree_nobody_made_for_us("agent-export")
        self.an_ignored_export(tree)
        self.left_alone(tree)
        detached = self.add_worktree("was-a-branch")
        git(["checkout", "-q", "--detach"], detached)
        self.left_alone(detached)

        removed, _kept, left = worktree.sweep_named(self.ctx())
        self.assertEqual([], removed)
        said = dict(left)
        self.assertIn("holds ignored files no other tree has", said[str(tree)])
        self.assertIn("data/", said[str(tree)])
        self.assertIn("detached HEAD", said[str(detached)])
        out = subprocess.run([sys.executable, str(BIN / "claude-bp"), "sweep"], cwd=self.repo,
                             capture_output=True, text=True, timeout=300).stdout
        self.assertIn(f"kept {tree}: holds ignored files", out)
        self.assertNotIn("nothing to remove", out)

    def test_an_edit_git_was_told_not_to_show_keeps_the_tree(self):
        """A local edit kept out of every commit with `--skip-worktree`: `git status` reads
        the tree as clean and `git worktree remove` takes the edit with it."""
        tree = self.a_squashed_tree_nobody_made_for_us("agent-local-settings")
        tracked = "src/agent-local-settings.py"
        git(["update-index", "--skip-worktree", "--", tracked], tree)
        (tree / tracked).write_text("a local setting nothing else has\n", encoding="utf-8")
        self.left_alone(tree)
        self.assertEqual("", git(["status", "--porcelain"], tree))

        removed, _kept, left = worktree.sweep_named(self.ctx())

        self.assertEqual([], removed)
        self.assertTrue((tree / tracked).is_file())
        self.assertIn(f"{tracked} (changed, and marked for git not to show)", dict(left)[str(tree)])

    def test_a_file_marked_and_left_as_it_was_keeps_nothing(self):
        tree = self.a_squashed_tree_nobody_made_for_us("agent-marked-only")
        tracked = "src/agent-marked-only.py"
        git(["update-index", "--assume-unchanged", "--", tracked], tree)
        self.left_alone(tree)

        removed, _kept, _left = worktree.sweep_named(self.ctx())

        self.assertEqual([str(tree)], removed)

    def test_build_output_its_tool_tagged_does_not_keep_a_finished_tree(self):
        """Cargo's `target/` carries the cache tag, so it is built again (#285). A folder
        named `logs` or `build` with no mark of the tool that made it is data, and keeps its
        tree: the name is what anybody may call their files (card 0039)."""
        tree = self.a_squashed_tree_nobody_made_for_us("agent-built")
        exclude = self.repo / ".git" / "info" / "exclude"
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write("logs/\ntarget/\n")
        (tree / "target" / "debug").mkdir(parents=True)
        (tree / "target" / "debug" / "app").write_bytes(b"\x7fELF")
        (tree / "target" / "CACHEDIR.TAG").write_bytes(
            b"Signature: 8a477f597d28d172789f06886806bc55\n")
        self.left_alone(tree)
        self.assertEqual([], worktree.lost_with(self.ctx(), tree))

        (tree / "logs").mkdir()
        (tree / "logs" / "scrape.txt").write_bytes(b"output\n")
        self.left_alone(tree)
        self.assertEqual(["logs/"], worktree.lost_with(self.ctx(), tree))
        removed, _kept, _left = worktree.sweep_named(self.ctx())
        self.assertEqual([], removed)

    def test_a_directory_git_reports_whole_is_read_down_to_what_is_in_it(self):
        """Nothing tracked in `backend/`, so git reports it whole: bytecode under it regrows,
        a photo under it does not."""
        tree = self.a_squashed_tree_nobody_made_for_us("agent-whole")
        exclude = self.repo / ".git" / "info" / "exclude"
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write("__pycache__/\nexports/\n")
        (tree / "backend" / "__pycache__").mkdir(parents=True)
        (tree / "backend" / "__pycache__" / "run.cpython-313.pyc").write_bytes(b"\x00")
        self.assertEqual([], worktree.lost_with(self.ctx(), tree))

        (tree / "backend" / "exports").mkdir()
        (tree / "backend" / "exports" / "listing.jpg").write_bytes(b"\xff\xd8")
        self.assertIn("backend/exports/", worktree.lost_with(self.ctx(), tree))

    def test_a_detached_tree_is_named_with_no_branch(self):
        """Its commits are on no branch, so the directory is the only thing holding them."""
        tree = self.add_worktree("was-a-branch")
        git(["checkout", "-q", "--detach"], tree)
        self.left_alone(tree)
        self.assertEqual([(str(tree), "", "")], worktree.needs_a_decision(self.ctx()))

    def test_a_tree_made_a_moment_ago_is_not_named(self):
        """Measured live: a branch cut from the trunk one second before is "already in the
        trunk", and the board told a second session that removing the first one's tree lost
        nothing while that session was writing into it."""
        self.add_worktree("feat-just-started")
        self.assertEqual([], worktree.needs_a_decision(self.ctx()))

    def test_a_tree_with_uncommitted_work_is_not_called_nobodys(self):
        tree = self.a_tree_nobody_made_for_us("half-done")
        (tree / "src" / "hand.py").write_text("z = 4  # not committed\n", encoding="utf-8")
        self.left_alone(tree)
        self.assertEqual([], worktree.needs_a_decision(self.ctx()))

    def test_a_tree_holding_ignored_data_is_named_as_holding_it(self):
        """`worktree remove` takes them without a word, so "lose nothing" would be false."""
        tree = self.a_tree_nobody_made_for_us("with-an-export")
        self.an_ignored_export(tree)
        self.left_alone(tree)
        self.assertEqual([(str(tree), "with-an-export", worktree.IGNORED)],
                         worktree.needs_a_decision(self.ctx()))

    def test_an_unmerged_tree_is_not(self):
        tree = self.add_worktree("still-working")
        (tree / "wip.py").write_text("q = 1\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", "wip"], tree)
        self.assertEqual([], worktree.needs_a_decision(self.ctx()))
        self.assertTrue(tree.is_dir())

    def test_a_tree_a_live_session_is_in_is_not(self):
        from claude_bestpractice import sessions

        tree = self.a_tree_nobody_made_for_us("occupied")
        record = self.session_record("s2")
        record.worktree = tree.as_posix()
        sessions.register(self.ctx(), record)
        self.assertEqual([], worktree.needs_a_decision(self.ctx()))

    def test_the_main_checkout_is_never_named(self):
        self.assertEqual([], worktree.needs_a_decision(self.ctx()))

    def test_naming_them_is_all_it_does(self):
        tree = self.a_tree_nobody_made_for_us()
        worktree.needs_a_decision(self.ctx())
        self.assertTrue(tree.is_dir(), "it removed a tree this plugin did not make")


class TestBranchesAndPullRequestsNothingIsMoving(TreeCase):
    def a_branch_with_commits(self, name: str, hours_ago: float = 48.0) -> None:
        """A branch whose last commit is `hours_ago` old, committer date included — which is
        the date `for-each-ref` reports and therefore the one under test."""
        import os
        import time

        when = time.strftime("%Y-%m-%dT%H:%M:%S+0000",
                             time.gmtime(time.time() - hours_ago * 3600))
        git(["checkout", "-q", "-b", name], self.repo)
        self.write("src/orphan.py", f"# {name}\n")
        git(["add", "-A"], self.repo)
        os.environ["GIT_COMMITTER_DATE"] = when
        try:
            git(["commit", "-qm", f"work on {name}", f"--date={when}"], self.repo)
        finally:
            os.environ.pop("GIT_COMMITTER_DATE", None)
        git(["checkout", "-q", "main"], self.repo)

    def test_a_branch_with_commits_and_no_pull_request_is_named(self):
        self.a_branch_with_commits("chore/untrack-ledger", hours_ago=96)
        found = pullrequest.branches_without_one(self.ctx(), hours=12)
        self.assertEqual(["chore/untrack-ledger"], [name for name, _age in found])

    def test_a_branch_whose_pull_request_is_recorded_is_not(self):
        self.a_branch_with_commits("feat/has-a-pr", hours_ago=96)
        pullrequest.opened(self.ctx(), "feat/has-a-pr", "main", "s1", number=7)
        self.assertEqual([], pullrequest.branches_without_one(self.ctx(), hours=12))

    def test_a_branch_from_ten_minutes_ago_is_left_alone(self):
        self.a_branch_with_commits("feat/just-started", hours_ago=0)
        self.assertEqual([], pullrequest.branches_without_one(self.ctx(), hours=12))

    def test_a_merged_branch_is_not_unfinished(self):
        self.a_branch_with_commits("feat/landed", hours_ago=96)
        git(["merge", "--no-ff", "-q", "-m", "merge", "feat/landed"], self.repo)
        self.trunk()
        self.assertEqual([], pullrequest.branches_without_one(self.ctx(), hours=12))

    def test_zero_hours_switches_the_question_off(self):
        self.a_branch_with_commits("chore/whatever", hours_ago=96)
        self.assertEqual([], pullrequest.branches_without_one(self.ctx(), hours=0))

    def test_a_month_old_pull_request_is_named(self):
        import time

        import json

        from claude_bestpractice import store

        pullrequest.opened(self.ctx(), "feat/forgotten", "main", "s1", number=542)
        path = store.tier_b(self.ctx(), pullrequest.PR_FILE)
        body = json.loads([line for line in path.read_text(encoding="utf-8").splitlines()
                           if line.strip()][-1])
        body["opened_at"] = time.time() - 20 * 86400
        path.write_text(json.dumps(body) + "\n", encoding="utf-8")

        found = pullrequest.idle(self.ctx(), days=7)
        self.assertEqual([542], [number for number, _branch, _days in found])

    def test_a_pull_request_opened_today_is_not(self):
        pullrequest.opened(self.ctx(), "feat/fresh", "main", "s1", number=600)
        self.assertEqual([], pullrequest.idle(self.ctx(), days=7))


class TestTheBoardSaysIt(TreeCase):
    def board(self) -> str:
        """What `claude-bp status` says after a session start, where trees are named (card 0101):
        read there and not off what the start kept, so a line the start no longer works out is
        still asked about where the founder reads it (card 0158)."""
        self.run_hook("session-start", {
            "session_id": "s9", "hook_event_name": "SessionStart", "source": "startup",
        })
        ran = subprocess.run([sys.executable, str(self.plugin_bin / "claude-bp"), "status"],
                             cwd=str(self.repo), capture_output=True, text=True, timeout=180)
        self.assertEqual(0, ran.returncode, ran.stderr)
        return ran.stdout

    def test_the_merged_tree_is_on_the_board_with_the_command(self):
        tree = self.add_worktree("left-behind")
        git(["merge", "--no-ff", "-q", "-m", "merge", "left-behind"], self.repo)
        self.trunk()
        self.left_alone(tree)
        body = self.board()
        self.assertIn("TREES NOBODY IS IN", body)
        self.assertIn("left-behind", body)
        self.assertIn("worktree remove", body)
        self.assertTrue(tree.is_dir())

    def test_a_quiet_repository_says_neither_thing(self):
        body = self.board()
        self.assertNotIn("TREES NOBODY IS IN", body)
        self.assertNotIn("NOBODY IS COMING BACK", body)

    def test_a_tree_deleted_by_hand_is_named_with_the_prune_that_forgets_it(self):
        """It read as a DETACHED HEAD, and `git -C <path> log` died on `cannot change to`:
        a command named on the board that cannot run here (decision 0020)."""
        import shutil
        import subprocess

        tree = self.add_worktree("deleted-by-hand")
        hostos.remove_tree(tree, ignore_errors=False)

        body = self.board()

        self.assertNotIn("DETACHED HEAD", body)
        named = re.search(r"`(git -C \S+ worktree prune)`", body)
        self.assertIsNotNone(named, body)
        ran = subprocess.run(named.group(1).split(), capture_output=True, text=True)
        self.assertEqual(0, ran.returncode, ran.stderr)
        self.assertNotIn("deleted-by-hand", git(["worktree", "list"], self.repo))

    def test_a_locked_tree_is_not_offered_for_removal(self):
        """Claude Code locks the tree of every agent it is running; `worktree remove` on it
        exits 128, and a lock set by hand says to leave it."""
        tree = self.add_worktree("an-agent-is-in-it")
        git(["worktree", "lock", "--reason", "claude agent agent-a1b2", str(tree)], self.repo)

        self.assertEqual([], worktree.needs_a_decision(self.ctx()))
        self.assertNotIn("TREES NOBODY IS IN", self.board())

    def test_a_tree_holding_a_submodule_is_named_with_what_git_takes(self):
        import subprocess

        from helpers import make_repo

        library = make_repo(self.tmp, "library")
        tree = self.add_worktree("with-a-submodule")
        git(["-c", "protocol.file.allow=always", "submodule", "add", "-q", str(library),
             "vendor/library"], tree)
        git(["commit", "-qm", "vendor the library"], tree)
        git(["merge", "--no-ff", "-q", "-m", "merge", "with-a-submodule"], self.repo)
        self.trunk()
        self.left_alone(tree)

        found = worktree.needs_a_decision(self.ctx())

        self.assertEqual([(str(tree), "with-a-submodule", worktree.SUBMODULES)], found)
        self.assertIn("--force", self.board())
        plain = subprocess.run(["git", "worktree", "remove", str(tree)], cwd=str(self.repo),
                               capture_output=True, text=True)
        self.assertNotEqual(0, plain.returncode, "the fixture proves nothing: git took it")


class TestTheSweepFinishesTheJobToo(TreeCase):
    """The sweep that runs when a session is already dead had the same blind spot: a branch
    merged by squash is an ancestor of nothing, so `git branch -d` refused it and every
    squash merge left a branch behind (#220)."""

    def test_a_dead_sessions_squash_merged_branch_is_deleted(self):
        tree = worktree.provision(self.ctx(), "work that shipped", "dead-session")
        branch = git(["rev-parse", "--abbrev-ref", "HEAD"], tree)
        self.work_in(tree)
        self.merge(branch, squash=True)

        self.assertEqual([str(tree)], worktree.reap_unused(self.ctx(), live=set()))
        self.assertNotIn(branch, git(["branch", "--format=%(refname:short)"], self.repo))

    def test_a_dead_sessions_tree_holding_ignored_data_stays_and_is_named(self):
        tree = worktree.provision(self.ctx(), "work that shipped", "dead-session")
        branch = git(["rev-parse", "--abbrev-ref", "HEAD"], tree)
        self.work_in(tree)
        self.merge(branch, squash=True)
        self.an_ignored_export(tree)

        self.assertEqual([], worktree.reap_unused(self.ctx(), live=set()))
        self.assertTrue((tree / "data" / "photos" / "1.jpg").is_file(), "it deleted the export")
        self.assertEqual([str(tree)], worktree.stranded(self.ctx()))

    def test_an_unmerged_branch_still_survives_its_session(self):
        tree = worktree.provision(self.ctx(), "work nobody merged", "dead-session")
        branch = git(["rev-parse", "--abbrev-ref", "HEAD"], tree)
        self.work_in(tree)

        self.assertEqual([str(tree)], worktree.reap_unused(self.ctx(), live=set()))
        self.assertIn(branch, git(["branch", "--format=%(refname:short)"], self.repo),
                      "it deleted a branch nobody merged")


class TestABranchSomebodyIsOnIsNotAbandoned(TreeCase):
    def test_a_live_sessions_branch_is_never_named(self):
        """The line says nobody is coming back to these. Somebody is on that one now."""
        from claude_bestpractice import sessions

        git(["checkout", "-q", "-b", "feat/in-progress"], self.repo)
        self.write("src/wip.py", "x = 1\n")
        self.commit("work in progress")
        git(["checkout", "-q", "main"], self.repo)
        record = self.session_record(self.session)
        record.branch = "feat/in-progress"
        sessions.register(self.ctx(), record)

        found = pullrequest.branches_without_one(self.ctx(), hours=0.0001)
        self.assertEqual([], [name for name, _age in found])
