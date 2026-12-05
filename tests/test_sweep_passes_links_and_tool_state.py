"""A merged tree whose only ignored entries are links or a tool's own state is swept (card 0177).

fuddy, 05.12.2026 (#503): `claude-bp sweep` kept 13 of 14 merged trees, naming only
`mobile/.expo/`, `backend/logs/`, `logs/` and a `mobile/node_modules` that was a link to another
tree's. A link is no content of the tree: `git worktree remove` unlinks it and leaves what it
points at. Expo's `.expo` and Gradle's `.gradle` are the directories those tools write at the
root of the project they run, beside the manifest they run from, as every package manager writes
`node_modules` beside its `package.json` (decision 0132). A log is still data and keeps its tree.
"""

from __future__ import annotations

import os

from helpers import git
from test_closing_the_work import TreeCase
from test_regrows_by_marker import MarkerCase

from claude_bestpractice import worktree


class TestALinkIsNoContent(MarkerCase):
    def test_a_node_modules_linked_to_another_trees_is_not_lost(self):
        """The input #503 named: a symlinked `mobile/node_modules`, git lists it as one entry."""
        self.ignore("node_modules")
        elsewhere = self.repo.parent / "other-tree-node_modules"
        (elsewhere / "left-pad").mkdir(parents=True)
        (elsewhere / "left-pad" / "index.js").write_text("module.exports = 1\n", encoding="utf-8")
        (self.tree / "mobile").mkdir()
        os.symlink(elsewhere, self.tree / "mobile" / "node_modules")
        self.assertEqual([], self.lost())

    def test_a_link_to_a_file_is_not_lost(self):
        self.ignore("current.log")
        self.put("history/run-1.txt")
        os.symlink(self.tree / "history" / "run-1.txt", self.tree / "current.log")
        self.ignore("history/")
        self.assertEqual(["history/"], self.lost())

    def test_a_directory_holding_only_links_is_not_lost(self):
        self.ignore("logs/")
        (self.tree / "logs").mkdir()
        os.symlink("fuddy.2026-11-12.log", self.tree / "logs" / "fuddy.log")
        os.symlink(self.repo.parent, self.tree / "logs" / "archive")
        self.assertEqual([], self.lost())

    def test_a_log_beside_the_links_still_keeps_the_tree(self):
        self.ignore("logs/")
        self.put("logs/fuddy.2026-11-12.log", "a run nothing else recorded\n")
        os.symlink("fuddy.2026-11-12.log", self.tree / "logs" / "fuddy.log")
        self.assertEqual(["logs/"], self.lost())


class TestTheStateAToolKeepsBesideItsManifest(MarkerCase):
    def commit_in_tree(self, rel: str, body: str) -> None:
        self.put(rel, body)
        git(["add", rel], self.tree)
        git(["commit", "-qm", f"add {rel}"], self.tree)

    def test_an_expo_beside_its_package_json(self):
        """What `expo lint` left in every one of the 13 trees: an ESLint cache and nothing else."""
        self.ignore(".expo/")
        self.commit_in_tree("mobile/package.json", '{"name": "mobile"}')
        self.put("mobile/.expo/cache/eslint/.cache_z36tt9", "[{}]")
        self.put("mobile/.expo/README.md", '> Why do I have a folder named ".expo" in my project?\n')
        self.put("mobile/.expo/devices.json", '{"devices": []}')
        self.assertEqual([], self.lost())

    def test_an_expo_with_no_package_json_beside_it_is_kept(self):
        self.ignore(".expo/")
        self.put("exports/.expo/listing.jpg", b"\xff\xd8")
        self.assertIn("exports/.expo/", self.lost())

    def test_a_gradle_beside_its_build_script(self):
        self.ignore(".gradle/")
        for script in ("build.gradle", "settings.gradle.kts"):
            self.commit_in_tree(f"{script}-project/{script}", "// a build\n")
            self.put(f"{script}-project/.gradle/9.8.1/checksums/checksums.lock", b"\x00")
            self.put(f"{script}-project/.gradle/buildOutputCleanup/cache.properties",
                     "gradle.version=9.8.1\n")
        self.assertEqual([], self.lost())

    def test_a_gradle_with_no_build_script_beside_it_is_kept(self):
        self.ignore(".gradle/")
        self.put("notes/.gradle/todo.txt")
        self.assertIn("notes/.gradle/", self.lost())


class TestTheSweepTakesThem(TreeCase):
    def test_a_merged_tree_of_links_and_tool_state_is_swept_and_the_link_target_stays(self):
        tree = self.add_worktree("agent-ci-ran")
        (tree / "mobile").mkdir()
        (tree / "mobile" / "package.json").write_text('{"name": "mobile"}', encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", "the work"], tree)
        git(["merge", "--no-ff", "-q", "-m", "merge agent-ci-ran", "agent-ci-ran"], self.repo)
        self.trunk()
        exclude = self.repo / ".git" / "info" / "exclude"
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write("node_modules\n.expo/\n")
        shared = self.repo.parent / "shared-node_modules"
        (shared / "react").mkdir(parents=True)
        (shared / "react" / "index.js").write_text("module.exports = {}\n", encoding="utf-8")
        os.symlink(shared, tree / "mobile" / "node_modules")
        (tree / "mobile" / ".expo" / "cache" / "eslint").mkdir(parents=True)
        (tree / "mobile" / ".expo" / "cache" / "eslint" / ".cache_1").write_text("[]")
        self.left_alone(tree)

        removed, _kept, left = worktree.sweep_named(self.ctx())

        self.assertEqual(([str(tree)], []), (removed, left))
        self.assertFalse(tree.exists())
        self.assertTrue((shared / "react" / "index.js").is_file(),
                        "removing the tree unlinks the link, never what it points at")

    def test_a_merged_tree_holding_a_log_is_still_kept_and_said(self):
        tree = self.add_worktree("agent-logged")
        (tree / "src" / "logged.py").write_text("x = 1\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", "the work"], tree)
        git(["merge", "--no-ff", "-q", "-m", "merge agent-logged", "agent-logged"], self.repo)
        self.trunk()
        with (self.repo / ".git" / "info" / "exclude").open("a", encoding="utf-8") as handle:
            handle.write("logs/\n")
        (tree / "backend" / "logs").mkdir(parents=True)
        (tree / "backend" / "logs" / "fuddy.2026-11-12.log").write_text("a run\n")
        os.symlink("fuddy.2026-11-12.log", tree / "backend" / "logs" / "fuddy.log")
        self.left_alone(tree)

        removed, _kept, left = worktree.sweep_named(self.ctx())

        self.assertEqual([], removed)
        self.assertIn("holds ignored files no other tree has", dict(left)[str(tree)])
        self.assertIn("backend/", dict(left)[str(tree)])
