"""Under lite an agent's tree carries the session's uncommitted work, and `claude-bp take` brings
back only the agent's own.

The ror2_mods chat ran lite on Windows, 06-08.12.2026, and never committed: lite sessions do not.
Every implementer's tree was cut from HEAD, so it lacked everything the session had written; three of
them diffed the main checkout against their tree and copied ~418 files by hand, and the session
hand-merged their branches back in ~700 shell calls, `git merge` refusing over its own uncommitted
files. The tree now starts at one commit of the session's working tree as it is on disk (tracked
changes staged or not, untracked files the ignore rules let through), and the agent commits on it;
`claude-bp take <branch>` merges the agent's commits over the session's files as they are now, from
that commit, so the carried files never conflict with themselves. Full is unchanged.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from helpers import BIN, git
from test_gates import GateCase

from claude_bestpractice import store

PROFILE = "profile.json"


class CarryCase(GateCase):
    """A committed history the trunk has, then the session's uncommitted work on top of it: a staged
    edit, an unstaged one, one staged and edited again, a deletion, an untracked file, an ignored
    one and an untracked file named like a secret."""

    def setUp(self) -> None:
        super().setUp()
        self.write(".gitignore", "build/\n")
        for name in ("staged", "unstaged", "both", "gone"):
            self.write(f"src/{name}.py", f"{name} = 1\nkeep = 1\nend = 1\n")
        self.commit("the app")
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.repo)
        self.start()
        self.write("src/staged.py", "staged = 2\nkeep = 1\nend = 1\n")
        git(["add", "src/staged.py"], self.repo)
        self.write("src/unstaged.py", "unstaged = 2\nkeep = 1\nend = 1\n")
        self.write("src/both.py", "both = 2\nkeep = 1\nend = 1\n")
        git(["add", "src/both.py"], self.repo)
        self.write("src/both.py", "both = 3\nkeep = 1\nend = 1\n")
        (self.repo / "src" / "gone.py").unlink()
        self.write("notes/new.md", "the plan\n")
        self.write("build/out.bin", "built\n")
        self.write("api_token.txt", "not for a commit\n")
        self.head = git(["rev-parse", "HEAD"], self.repo)

    def lite(self) -> None:
        store.write_json(store.tier_b(self.ctx(), PROFILE), {"profile": "lite"})

    def an_agents_tree(self, name: str = "agent-a1b2") -> Path:
        made = self.gate("worktree-create", {"session_id": "s1", "hook_event_name": "WorktreeCreate",
                                             "name": name})
        tree = Path(made.stdout.strip())
        self.assertTrue(tree.is_dir(), made.stdout + made.stderr)
        return tree

    def take(self, branch: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "take", branch],
                              cwd=str(self.repo), capture_output=True, text=True, timeout=120)

    def read(self, where: Path, relpath: str) -> str:
        return (where / relpath).read_text(encoding="utf-8")


class TestTheTreeCarriesTheWork(CarryCase):

    def test_staged_unstaged_deleted_and_untracked_arrive_and_the_ignored_do_not(self):
        self.lite()
        before = git(["status", "--porcelain=v1", "-uall"], self.repo)
        staged = git(["diff", "--cached"], self.repo)

        tree = self.an_agents_tree()

        self.assertEqual("staged = 2\nkeep = 1\nend = 1\n", self.read(tree, "src/staged.py"))
        self.assertEqual("unstaged = 2\nkeep = 1\nend = 1\n", self.read(tree, "src/unstaged.py"))
        self.assertEqual("both = 3\nkeep = 1\nend = 1\n", self.read(tree, "src/both.py"))
        self.assertFalse((tree / "src" / "gone.py").exists())
        self.assertEqual("the plan\n", self.read(tree, "notes/new.md"))
        self.assertFalse((tree / "build" / "out.bin").exists(), "an ignored file was carried")
        self.assertFalse((tree / "api_token.txt").exists(), "a file named like a secret was committed")
        # The work is one commit on the session's HEAD, so the agent starts clean and commits on it.
        self.assertEqual(self.head, git(["rev-parse", "HEAD^"], tree))
        self.assertEqual("", git(["status", "--porcelain=v1"], tree))
        # And the session's own tree is as it was: its index, its files, its HEAD.
        self.assertEqual(before, git(["status", "--porcelain=v1", "-uall"], self.repo))
        self.assertEqual(staged, git(["diff", "--cached"], self.repo))
        self.assertEqual(self.head, git(["rev-parse", "HEAD"], self.repo))

    def test_a_secret_at_any_depth_or_in_a_key_format_is_not_committed(self):
        """Review of 2.32.4: only the last part of a path was asked, so `.secrets/fuddy_vps` went into
        the agent's branch; an App Store key and a service-account key were not secret names at all."""
        self.lite()
        secrets = (".secrets/fuddy_vps", "deploy/gcp-service-account.json", "keys/AuthKey_ABC.p8")
        for relpath in secrets:
            self.write(relpath, "a key would be here\n")

        tree = self.an_agents_tree()

        self.assertEqual("the plan\n", self.read(tree, "notes/new.md"))
        for relpath in secrets:
            with self.subTest(path=relpath):
                self.assertFalse((tree / relpath).exists(), f"{relpath} was committed")
                self.assertEqual("", git(["log", "--all", "--format=%h", "--", relpath], self.repo))

    def test_an_ordinary_folder_or_file_with_a_secret_word_in_its_name_is_carried(self):
        """Delta review of 2.32.4: the substring words asked of every folder dropped whole ordinary
        folders, a Next.js route group and a module of design tokens among them."""
        self.lite()
        ordinary = ("app/(private)/page.tsx", "src/tokens/refresh.ts", "docs/service-accounts.md",
                    "service_account.py")
        for relpath in ordinary:
            self.write(relpath, f"// {relpath}\n")

        tree = self.an_agents_tree()

        for relpath in ordinary:
            with self.subTest(path=relpath):
                self.assertEqual(f"// {relpath}\n", self.read(tree, relpath))

    def test_a_clean_tree_is_cut_as_before(self):
        self.lite()
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "everything"], self.repo)
        self.head = git(["rev-parse", "HEAD"], self.repo)

        tree = self.an_agents_tree()

        self.assertEqual(self.head, git(["rev-parse", "HEAD"], tree))

    def test_full_is_unchanged(self):
        tree = self.an_agents_tree()

        self.assertEqual(self.head, git(["rev-parse", "HEAD"], tree))
        self.assertFalse((tree / "notes" / "new.md").exists())
        self.assertEqual("staged = 1\nkeep = 1\nend = 1\n", self.read(tree, "src/staged.py"))

    def test_four_hundred_files_arrive_in_a_few_seconds(self):
        self.lite()
        for n in range(200):
            self.write(f"many/new_{n}.txt", f"new {n}\n")
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "two hundred more"], self.repo)
        for n in range(200):
            self.write(f"many/new_{n}.txt", f"changed {n}\n")
            self.write(f"more/untracked_{n}.txt", f"untracked {n}\n")

        began = time.monotonic()
        tree = self.an_agents_tree()
        took = time.monotonic() - began

        self.assertEqual("changed 199\n", self.read(tree, "many/new_199.txt"))
        self.assertEqual("untracked 199\n", self.read(tree, "more/untracked_199.txt"))
        self.assertLess(took, 20.0)


class TestTheAgentIsToldHowItComesBack(CarryCase):

    def brief(self, tree: Path) -> str:
        proc = self.gate("subagent-brief", {"cwd": str(tree), "session_id": "s1",
                                            "hook_event_name": "SubagentStart", "agent_id": "a1",
                                            "agent_type": "bestpractice:implementer"})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout or "{}").get("hookSpecificOutput", {}).get("additionalContext", "")

    def test_a_carried_tree_names_the_take(self):
        self.lite()
        tree = self.an_agents_tree()
        branch = git(["branch", "--show-current"], tree)

        self.assertIn(f"claude-bp take {branch}", self.brief(tree))

    def test_what_was_left_out_is_counted_for_the_agent(self):
        self.lite()
        for relpath in (".secrets/fuddy_vps", "deploy/gcp-service-account.json", "keys/AuthKey_ABC.p8"):
            self.write(relpath, "a key would be here\n")
        tree = self.an_agents_tree()

        said = self.brief(tree)

        # The three above and the fixture's `api_token.txt`.
        self.assertIn("4 untracked file(s) named like a secret were not carried", said)

    def test_nothing_left_out_is_not_mentioned(self):
        self.lite()
        (self.repo / "api_token.txt").unlink()
        tree = self.an_agents_tree()

        said = self.brief(tree)

        self.assertIn("claude-bp take", said)
        self.assertNotIn("not carried", said)

    def test_a_tree_that_carries_nothing_says_nothing_of_it(self):
        tree = self.an_agents_tree()

        self.assertNotIn("claude-bp take", self.brief(tree))


class TestTakeBringsOnlyTheAgentsOwn(CarryCase):

    def setUp(self) -> None:
        super().setUp()
        self.lite()
        self.tree = self.an_agents_tree()
        self.branch = git(["branch", "--show-current"], self.tree)

    def agent_commits(self, files: dict[str, str | None], message: str = "the agent's work") -> None:
        for relpath, text in files.items():
            path = self.tree / relpath
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        git(["add", "-A"], self.tree)
        git(["commit", "-qm", message], self.tree)

    def test_the_agents_commits_land_on_the_files_as_they_are_now(self):
        self.agent_commits({"src/unstaged.py": "unstaged = 2\nkeep = 1\nend = 2\n",
                            "src/agent.py": "agent = 1\n", "notes/new.md": None})
        # The session goes on writing while the agent works.
        self.write("src/staged.py", "staged = 3\nkeep = 1\nend = 1\n")
        index = git(["diff", "--cached"], self.repo)

        proc = self.take(self.branch)

        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertEqual("unstaged = 2\nkeep = 1\nend = 2\n", self.read(self.repo, "src/unstaged.py"))
        self.assertEqual("agent = 1\n", self.read(self.repo, "src/agent.py"))
        self.assertFalse((self.repo / "notes" / "new.md").exists())
        self.assertEqual("staged = 3\nkeep = 1\nend = 1\n", self.read(self.repo, "src/staged.py"))
        self.assertEqual("both = 3\nkeep = 1\nend = 1\n", self.read(self.repo, "src/both.py"))
        self.assertFalse((self.repo / "src" / "gone.py").exists())
        self.assertEqual("built\n", self.read(self.repo, "build/out.bin"))
        self.assertEqual("not for a commit\n", self.read(self.repo, "api_token.txt"))
        # Uncommitted, as lite keeps it: HEAD and the index stay where the session left them.
        self.assertEqual(self.head, git(["rev-parse", "HEAD"], self.repo))
        self.assertEqual(index, git(["diff", "--cached"], self.repo))

    def test_the_same_line_changed_on_both_sides_is_left_marked_and_named(self):
        self.agent_commits({"src/unstaged.py": "unstaged = 3\nkeep = 1\nend = 1\n"})
        self.write("src/unstaged.py", "unstaged = 4\nkeep = 1\nend = 1\n")

        proc = self.take(self.branch)

        self.assertNotEqual(0, proc.returncode)
        self.assertIn("src/unstaged.py", proc.stdout + proc.stderr)
        text = self.read(self.repo, "src/unstaged.py")
        self.assertIn("<<<<<<<", text)
        self.assertIn("unstaged = 3", text)
        self.assertIn("unstaged = 4", text)

    def test_a_branch_that_carried_nothing_is_left_to_git_merge(self):
        git(["branch", "plain", self.head], self.repo)

        proc = self.take("plain")

        self.assertNotEqual(0, proc.returncode)
        self.assertIn("git merge plain", proc.stdout + proc.stderr)


class TestASpentCarriedTreeIsPutAway(CarryCase):

    def test_an_agent_that_committed_nothing_leaves_no_tree_and_no_branch(self):
        self.lite()
        tree = self.an_agents_tree()
        branch = git(["branch", "--show-current"], tree)

        proc = self.stop()

        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertFalse(tree.exists(), "a tree holding only the carried work stayed")
        self.assertEqual("", git(["branch", "--list", branch], self.repo))

    def test_one_that_committed_keeps_its_tree(self):
        self.lite()
        tree = self.an_agents_tree()
        (tree / "src" / "agent.py").write_text("agent = 1\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", "the agent's work"], tree)

        self.stop()

        self.assertTrue(tree.is_dir())
