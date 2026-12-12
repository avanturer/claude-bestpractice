"""Card 0131, review of 5bc1655: what the git-directory exemption leaves refused, and what
`board.unhide_command` refuses to name.

The exemption is for git's own files (`info/exclude` and a copy of it). It is not for a working
tree that sits inside the git directory (a bare clone with its trees in it), nor for the plugin's
Tier B, whose registry `foreign_tree` reads to tell an occupied tree, nor for a new git hook, which
every tree runs.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest import mock

from helpers import RepoCase, git, pin_full

from claude_bestpractice import board, gitpolicy, store
from claude_bestpractice.gitctx import resolve

RULE = ".claude/claude-bestpractice/*"


class GateCase(RepoCase):
    relax_git_policy = False

    def pre_tool(self, tool: str, tool_input: dict, cwd=None):
        event = {"session_id": "s1", "hook_event_name": "PreToolUse",
                 "tool_name": tool, "tool_input": tool_input}
        return self.run_hook("pre-tool", event, cwd=cwd)

    def write_denied(self, path, cwd=None) -> bool:
        proc = self.pre_tool("Write", {"file_path": str(path), "content": "{}\n"}, cwd=cwd)
        return self.hook_decision(proc) == "deny"


class TestATreeInsideABareCloneIsATree(GateCase):
    """`git clone --bare <url> proj && git -C proj worktree add proj/main main`: the git directory
    holds the working trees, and a path in one of them is that tree's."""

    def setUp(self) -> None:
        super().setUp()
        self.bare = self.tmp / "proj"
        git(["clone", "-q", "--bare", str(self.repo), str(self.bare)], self.tmp)
        git(["worktree", "add", "-q", str(self.bare / "main"), "main"], self.bare)
        self.tree = self.bare / "main"
        pin_full(self.bare)

    def test_a_file_of_the_tree_is_not_in_the_git_directory(self):
        ctx = resolve(self.tree)
        self.assertFalse(gitpolicy.in_git_dir(ctx, self.tree / "src" / "new.py"))
        self.assertFalse(gitpolicy.in_git_dir(ctx, self.tree / "README.md"))
        self.assertTrue(gitpolicy.in_git_dir(ctx, self.bare / "info" / "exclude.bak"))

    def test_a_new_file_on_the_trunk_there_is_still_refused(self):
        self.assertTrue(self.write_denied(self.tree / "src" / "new.py", cwd=self.tree))


class TestTheGitDirectoryExemptionStopsAtThePluginsState(GateCase):
    """Tier B, every name in it and not only the ones pre-tool guards by name, and a new hook."""

    def guarded(self) -> list:
        ctx = self.ctx()
        return [store.tier_b(ctx, "worktrees", "forged.json"), store.tier_b(ctx, "inbox", "x.json"),
                store.tier_b(ctx, "defects-new.jsonl"), ctx.common_dir / "hooks" / "pre-commit"]

    def tree(self):
        refused = self.pre_tool("Write", {"file_path": str(self.repo / "README.md"),
                                          "content": "changed\n"})
        self.assertEqual("deny", self.hook_decision(refused), "precondition: main checkout refused")
        return next(path for path in (self.repo / ".claude" / "worktrees").iterdir() if path.is_dir())

    def test_refused_from_the_main_checkout(self):
        for path in self.guarded():
            with self.subTest(path=str(path)):
                self.assertTrue(self.write_denied(path))

    def test_refused_from_a_tree(self):
        tree = self.tree()
        for path in self.guarded():
            with self.subTest(path=str(path)):
                self.assertTrue(self.write_denied(path, cwd=tree))

    def test_gits_own_file_there_still_goes(self):
        backup = self.ctx().common_dir / "info" / "exclude.bak"
        self.assertFalse(self.write_denied(backup))
        self.assertFalse(self.write_denied(backup, cwd=self.tree()))


class TestTheExemptionIsReadAsGitAndTheFileSystemReadIt(GateCase):
    """Round 2 of the review: a hooks directory git finds from another tree, a name in another
    case where the file system folds it, and another tree's private git directory."""

    def tree(self):
        refused = self.pre_tool("Write", {"file_path": str(self.repo / "README.md"),
                                          "content": "changed\n"})
        self.assertEqual("deny", self.hook_decision(refused), "precondition: main checkout refused")
        return next(path for path in (self.repo / ".claude" / "worktrees").iterdir() if path.is_dir())

    def test_a_relative_hooks_path_is_the_main_checkouts_hooks_from_a_tree(self):
        """`core.hooksPath .git/myhooks`: git runs it from each tree's top, so for the main
        checkout's commits it is `<main>/.git/myhooks`, inside the git directory."""
        git(["config", "core.hooksPath", ".git/myhooks"], self.repo)
        tree = self.tree()
        hook = self.ctx().common_dir / "myhooks" / "pre-commit"
        self.assertFalse(gitpolicy.in_git_dir(resolve(tree), hook))
        self.assertTrue(self.write_denied(hook, cwd=tree))

    def test_a_name_in_another_case_is_the_same_directory(self):
        """macOS and Windows fold case by default: `.git/HOOKS` is `.git/hooks` there."""
        common = self.ctx().common_dir
        for path in (common / "HOOKS" / "pre-commit",
                     common / "Claude-BestPractice" / "worktrees" / "forged.json"):
            with self.subTest(path=str(path)):
                self.assertFalse(gitpolicy.in_git_dir(self.ctx(), path))
                self.assertTrue(self.write_denied(path))

    def test_another_trees_private_git_directory_is_that_trees(self):
        """`<common>/worktrees/<B>/MERGE_HEAD` makes B's next commit a merge; `locked` locks it."""
        tree = self.tree()
        other = self.repo / ".claude" / "worktrees" / "other"
        git(["worktree", "add", "-q", "-b", "other", str(other)], self.repo)
        theirs = resolve(other)
        private = Path(git(["rev-parse", "--absolute-git-dir"], other))
        for name in ("MERGE_HEAD", "locked"):
            with self.subTest(name=name):
                self.assertFalse(gitpolicy.in_git_dir(resolve(tree), private / name))
                self.assertTrue(self.write_denied(private / name, cwd=tree))
        # Not even a tree's own private state: the exemption is the exclude file and its copies.
        own = Path(git(["rev-parse", "--absolute-git-dir"], tree))
        self.assertFalse(gitpolicy.in_git_dir(resolve(tree), own / "MERGE_HEAD"))
        self.assertFalse(gitpolicy.in_git_dir(theirs, private / "MERGE_HEAD"))


class TestOnlyTheExcludeFileAndItsCopiesAreExempt(GateCase):
    """Round 3 of the review: from a linked tree the top of the common directory is the MAIN
    checkout's private state (`MERGE_HEAD` there makes the founder's next commit a merge), and
    `refs/` and `info/attributes` act on every tree. All were refused in 2.29.5 and stay so; what
    the advice writes, `info/exclude` and the copy beside it, goes from both places."""

    PROBES = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "rebase-merge/head-name", "sequencer/todo",
              "info/attributes", "refs/heads/forged")

    def setUp(self) -> None:
        super().setUp()
        exclude = self.ctx().common_dir / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write(RULE + "\n")
        self.exclude = exclude

    def tree(self):
        refused = self.pre_tool("Write", {"file_path": str(self.repo / "README.md"),
                                          "content": "changed\n"})
        self.assertEqual("deny", self.hook_decision(refused), "precondition: main checkout refused")
        return next(path for path in (self.repo / ".claude" / "worktrees").iterdir() if path.is_dir())

    def test_the_main_checkouts_state_is_refused_from_a_linked_tree(self):
        tree = self.tree()
        for rel in self.PROBES:
            with self.subTest(rel=rel):
                self.assertTrue(self.write_denied(self.ctx().common_dir / rel, cwd=tree))

    def test_what_the_advice_writes_goes_from_both_places(self):
        tree = self.tree()
        backup = self.exclude.with_name("exclude.bak")
        for cwd in (None, tree):
            with self.subTest(cwd=str(cwd)):
                self.assertFalse(self.write_denied(backup, cwd=cwd))
                line = board.unhide_command(resolve(cwd or self.repo))
                self.assertTrue(line, "precondition: a command is named")
                proc = self.pre_tool("Bash", {"command": line}, cwd=cwd)
                self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))


class UnhideCase(RepoCase):
    def exclude_with(self, body: bytes) -> None:
        self.exclude = self.ctx().common_dir / "info" / "exclude"
        self.exclude.parent.mkdir(parents=True, exist_ok=True)
        self.exclude.write_bytes(body)

    def run_named(self) -> None:
        line = board.unhide_command(self.ctx())
        self.assertTrue(line, "no command named")
        ran = subprocess.run(["bash", "-c", line], cwd=str(self.repo), capture_output=True, text=True, timeout=60)
        self.assertEqual(0, ran.returncode, ran.stderr)


class TestTheNamedCommandReadsTheFileAsGitDoes(UnhideCase):
    def test_a_crlf_file_loses_its_rule_and_keeps_the_rest(self):
        """A file edited on Windows: git reads the rule through the \\r, so the command must too."""
        self.exclude_with(b"*.log\r\n" + RULE.encode() + b"\r\n/build/\r\n")
        self.assertTrue(store.hidden_from_git(self.ctx()), "precondition: git applies the rule")
        self.run_named()
        self.assertEqual(b"*.log\r\n/build/\r\n", self.exclude.read_bytes())
        self.assertEqual("", store.hidden_from_git(self.ctx()))

    def test_a_line_that_is_not_the_rule_git_named_is_not_touched(self):
        """Git named line 2 and line 2 holds something else (the file changed since): no command."""
        self.exclude_with(b"*.log\n/build/\n")
        with mock.patch.object(store, "hidden_from_git", return_value=f".git/info/exclude:2:{RULE}"):
            self.assertEqual("", board.unhide_command(self.ctx()))

    def test_a_rule_in_a_tracked_gitignore_names_no_command(self):
        """The same text on the same line of this clone's exclude file, but git decides by
        `.gitignore`, which is the project's and not this clone's to change."""
        self.exclude_with((RULE + "\n").encode())
        self.write(".gitignore", RULE + "\n")
        self.assertIn(".gitignore", store.hidden_from_git(self.ctx()), "precondition")
        self.assertEqual("", board.unhide_command(self.ctx()))
