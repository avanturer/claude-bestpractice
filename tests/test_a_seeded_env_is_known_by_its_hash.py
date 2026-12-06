"""Card 0224: a .env this plugin seeded into a tree is known by the hash of what it wrote, so the
tree goes when its work has landed, whatever the main checkout's .env says since.

dovodchik, 05.12.2026, plugin 2.31.0. The main checkout's `.env` was edited at 16:40 мск, three
lines. Of the nine trees `worktree-create` had made for agents, the six seeded before that edit
held a `.env` the plugin had written and nobody had touched since (its mtime is the tree's birth
minute), yet `worktree.lost_with` listed it: `_seeded_envs` rebuilds what the plugin "could have
written" from the main checkout's .env as it is NOW. Three of the six were merged, one of them
(agent-ab07f7799aac84dfd) kept for that .env alone. The put-away never salvages a .env (a secret),
and the sweep keeps a tree for it, so each stays until somebody removes it by hand. The three trees
seeded after 16:40 read as the plugin's and went.

The fix asked for: when the plugin seeds a tree's .env, it keeps the hash of the text it wrote, read
back from the file (Windows writes CRLF in text mode), and a .env whose text has that hash is the
plugin's own at removal. A tree recorded before that (no hash) is left as it is today, and so is a
.env anyone changed after the seeding.

Synthetic fixtures only: throwaway repositories, the suite's sandbox HOME, the `worktree-create`
gate run as Claude Code runs it, and a DATABASE_URL on a port nothing listens on.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from helpers import git, sid
from test_closing_the_work import TreeCase
from test_gates import GateCase

from claude_bestpractice import store, worktree

# The main checkout's .env as dovodchik's had it: a database the plugin renames per tree, and keys.
MAIN_ENV = ("DATABASE_URL=postgresql://dev:dev@127.0.0.1:1/dovodchik\n"
            "YOOKASSA_SHOP_ID=100500\n"
            "LLM_MODEL=sonnet\n")
# The founder's edit after the trees were made: one value changed and two keys added.
MAIN_ENV_EDITED = ("DATABASE_URL=postgresql://dev:dev@127.0.0.1:1/dovodchik\n"
                   "YOOKASSA_SHOP_ID=100777\n"
                   "LLM_MODEL=sonnet\n"
                   "YOOKASSA_SECRET=set-later\n"
                   "WEBHOOK_URL=https://example.invalid/hook\n")

_REAL_WRITE_TEXT = Path.write_text


def _as_windows_writes(self: Path, data: str, encoding=None, errors=None, newline=None):
    """`Path.write_text` as Windows runs it for a .env: text mode turns each \\n into \\r\\n. Any
    other file, or a write that names its own newline, is written as asked."""
    if self.name == worktree.ENV_FILE and newline is None:
        newline = "\r\n"
    return _REAL_WRITE_TEXT(self, data, encoding=encoding, errors=errors, newline=newline)


class SeededEnvCase(GateCase, TreeCase):
    """A repository whose main checkout holds a gitignored .env, with a trunk on its remote."""

    def setUp(self) -> None:
        super().setUp()
        with (self.repo / ".git" / "info" / "exclude").open("a", encoding="utf-8") as handle:
            handle.write("/.claude/worktrees/\n.env\n")
        (self.repo / ".env").write_text(MAIN_ENV, encoding="utf-8")

    def an_agents_tree(self, name: str) -> Path:
        """What Claude Code asks of the hook when it spawns an agent with `isolation: worktree`."""
        made = self.gate("worktree-create", {"session_id": "chat-1",
                                             "hook_event_name": "WorktreeCreate", "name": name})
        tree = Path(made.stdout.strip())
        self.assertTrue(tree.is_dir(), f"precondition: worktree-create made a tree: {made.stderr}")
        self.assertIn(worktree.derive_db_name(self.repo.name, name),
                      (tree / ".env").read_text(encoding="utf-8"),
                      "precondition: the plugin seeded the tree's .env on its own database")
        return tree

    def landed(self, tree: Path, name: str) -> None:
        """The agent's work, squash-merged into the trunk as its pull request was, and nothing
        has touched the tree since."""
        (tree / "src").mkdir(exist_ok=True)
        (tree / "src" / f"{name.replace('-', '_')}.py").write_text("done = True\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", f"the work of {name}"], tree)
        self.merge(git(["rev-parse", "--abbrev-ref", "HEAD"], tree), squash=True)
        self.left_alone(tree)

    def the_main_env_is_edited(self) -> None:
        (self.repo / ".env").write_text(MAIN_ENV_EDITED, encoding="utf-8")

    def as_2_31_0_recorded_it(self, tree: Path) -> None:
        """Rewrite the tree's record with only the keys 2.31.0's `worktree.record` wrote: a tree
        made before this card, whose seeding nobody wrote down."""
        path, body = worktree.record_for(self.ctx(), tree)
        self.assertTrue(body, "precondition: the plugin recorded the tree")
        kept = ("path", "branch", "port", "database", "trusted", "session_id",
                "provisioned_by_plugin", "harness_id")
        store.write_json(path, {key: body[key] for key in kept if key in body})


class TestASeededEnvIsThePluginsAfterTheMainOneChanges(SeededEnvCase):

    def test_an_agents_tree_seeded_before_the_edit_loses_nothing(self):
        tree = self.an_agents_tree("agent-ab07f779")
        self.the_main_env_is_edited()

        self.assertEqual([], worktree.lost_with(self.ctx(), tree))

    def test_a_sessions_own_tree_seeded_before_the_edit_loses_nothing(self):
        """The other path that seeds: the tree the gate provisions for a session refused in the
        main checkout."""
        tree, _branch = self.a_tree()
        self.assertIn(worktree.record_for(self.ctx(), tree)[1].get("database") or "?",
                      (tree / ".env").read_text(encoding="utf-8"),
                      "precondition: the plugin seeded the tree's .env on its own database")
        self.the_main_env_is_edited()

        self.assertEqual([], worktree.lost_with(self.ctx(), tree))

    def test_a_seeded_env_windows_wrote_with_crlf_is_still_the_plugins(self):
        """On Windows the seeding's text-mode write puts \\r\\n on disk. The hash is of the text read
        back, so the same seeding counts there as it does here."""
        session = sid(self.repo, "s1")
        with mock.patch.object(Path, "write_text", _as_windows_writes):
            tree = worktree.provision(self.ctx(), "the work", session)
        self.assertIsNotNone(tree, "precondition: the plugin provisioned a tree")
        self.the_main_env_is_edited()

        self.assertEqual([], worktree.lost_with(self.ctx(), tree))


class TestAMergedAgentsTreeGoes(SeededEnvCase):
    """dovodchik's agent-ab07f: merged, nothing in it but what the plugin seeded and caches."""

    def test_the_put_away_takes_it_and_leaves_the_ones_it_must(self):
        """Three merged agent trees, the main .env edited after all three were seeded: the one
        nobody changed goes; one whose .env a session added a line to stays; one recorded by
        2.31.0, before the plugin kept any hash, stays as it does today."""
        seeded = self.an_agents_tree("agent-seeded")
        edited = self.an_agents_tree("agent-edited")
        older = self.an_agents_tree("agent-older")
        for tree in (seeded, edited, older):
            self.landed(tree, tree.name)
        with (edited / ".env").open("a", encoding="utf-8") as handle:
            handle.write("STRIPE_KEY=set-by-hand-in-this-tree\n")
        self.left_alone(edited)
        self.as_2_31_0_recorded_it(older)
        self.the_main_env_is_edited()

        went = {Path(path).name for path, _entry, _moved in worktree.put_away_merged(self.ctx())}

        self.assertEqual({"agent-seeded"}, went)
        self.assertFalse(seeded.exists(), "the merged tree the plugin seeded stayed")
        self.assertTrue(edited.is_dir())
        self.assertEqual("STRIPE_KEY=set-by-hand-in-this-tree\n",
                         (edited / ".env").read_text(encoding="utf-8").splitlines(True)[-1])
        self.assertTrue(older.is_dir())

    def test_the_sweep_removes_it(self):
        """`claude-bp sweep`, the way a merged tree goes on Windows, where nothing goes on its own."""
        tree = self.an_agents_tree("agent-af8b4393")
        self.landed(tree, tree.name)
        self.the_main_env_is_edited()

        removed, _kept, left = worktree.sweep_named(self.ctx())

        self.assertEqual([str(tree)], removed, left)
        self.assertFalse(tree.exists())


if __name__ == "__main__":
    unittest.main()
