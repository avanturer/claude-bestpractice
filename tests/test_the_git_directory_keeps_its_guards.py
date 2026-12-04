"""Card 0131, behaviour that stays: the plugin's own state inside the git directory, and a file
of the main checkout's working tree, are refused as before once a new file in the git directory
is no working tree's file.

The exemption card 0131 asks for is for git's own files (`info/exclude` and a backup of it). Tier B and
the pre-push hook this plugin installs sit in the same directory and are guarded by their own
rule, which today is never reached from either tree: the tree rules refuse first.
"""

from __future__ import annotations

from helpers import RepoCase

from claude_bestpractice import ci, sessions, store


class TestTheGitDirectoryKeepsItsGuards(RepoCase):
    relax_git_policy = False

    def pre_tool(self, tool: str, tool_input: dict, cwd=None):
        return self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                          "tool_name": tool, "tool_input": tool_input}, cwd=cwd)

    def provisioned_tree(self):
        refused = self.pre_tool("Write", {"file_path": str(self.repo / "README.md"),
                                          "content": "changed\n"})
        self.assertEqual("deny", self.hook_decision(refused), "precondition: main checkout refused")
        home = self.repo / ".claude" / "worktrees"
        return [path for path in home.iterdir() if path.is_dir()][0]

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
