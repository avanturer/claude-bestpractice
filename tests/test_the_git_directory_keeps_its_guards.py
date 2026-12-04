"""Card 0131, behaviour that stays: the plugin's own state inside the git directory, and a file
of the main checkout's working tree, are refused as before now that the clone's `info/exclude`,
and a copy of it beside it, are no working tree's file (`gitpolicy.in_git_dir`).

The exemption card 0131 asks for is for git's own files (`info/exclude` and a backup of it). Tier B and
the pre-push hook this plugin installs sit in the same directory and are guarded by their own
rule, which today is never reached from either tree: the tree rules refuse first.
"""

from __future__ import annotations

from helpers import RepoCase
import test_an_exclude_rule_is_fixed_where_the_plugin_says as frozen

from claude_bestpractice import ci, sessions, store


class TestTheGitDirectoryKeepsItsGuards(RepoCase):
    relax_git_policy = False

    # The frozen file's own, so both cards' tests drive pre-tool and find the handed-over tree alike.
    pre_tool = frozen.ExcludeCase.pre_tool
    provisioned_tree = frozen.ExcludeCase.provisioned_tree

    def guarded(self) -> list:
        ctx = self.ctx()
        return [store.tier_b(ctx, sessions.SESSIONS_DIR, "s9.json"), ci.hook_path(ctx)]

    def test_the_plugins_state_there_is_refused_from_the_main_checkout(self):
        for path in self.guarded():
            with self.subTest(path=str(path)):
                proc = self.pre_tool("Write", {"file_path": str(path), "content": "{}\n"})
                self.assertEqual("deny", self.hook_decision(proc))

    def test_the_plugins_state_there_is_refused_from_a_tree(self):
        tree = self.provisioned_tree()
        for path in self.guarded():
            with self.subTest(path=str(path)):
                proc = self.pre_tool("Write", {"file_path": str(path), "content": "{}\n"}, cwd=tree)
                self.assertEqual("deny", self.hook_decision(proc))

    def test_a_new_file_of_the_main_checkouts_tree_is_still_refused_from_a_tree(self):
        tree = self.provisioned_tree()
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "src" / "new.py"),
                                       "content": "x = 1\n"}, cwd=tree)
        self.assertEqual("deny", self.hook_decision(proc))
