"""Card 0189, issue #513: removing a tree left its database on the server and said nothing.

A project whose `worktree_setup` creates each tree's database through a Python driver, on a
machine with no `psql`: the plugin removed the tree, its branch and its record, and the
database it had derived and written into the tree's `.env` stayed on the server with no line
saying so. Dozens of them on one clone's dev server. The drop needs `psql`; where it cannot
happen, the removal names the database that stays and why.
"""

from __future__ import annotations

import unittest
from unittest import mock

from helpers import git
from test_closing_the_cleanup import CleanupCase

from claude_bestpractice import worktree

SHARED = "postgresql://localhost:5432/app_dev"


class TreeWithItsOwnDatabase(CleanupCase):
    """A main checkout whose ignored `.env` names the shared database, and a finished tree the
    plugin made, born with a database of its own in its `.env`."""

    def setUp(self) -> None:
        super().setUp()
        self.write(".gitignore", ".env\n")
        self.commit("ignore the env")
        self.trunk()
        (self.repo / ".env").write_text(f"DATABASE_URL={SHARED}\n", encoding="utf-8")

    def a_tree_with_a_database(self) -> tuple:
        tree, branch = self.a_finished_tree()
        _record, body = worktree.record_for(self.ctx(), tree)
        self.name = str(body.get("database") or "")
        self.assertTrue(self.name, "precondition: the record names the tree's database")
        self.assertIn(f"/{self.name}", (tree / ".env").read_text(encoding="utf-8"),
                      "precondition: the tree's .env names its own database")
        return tree, branch

    def released(self) -> list[str]:
        gone = worktree.release_mine(self.ctx(), self.session)
        self.assertIsNotNone(gone, "precondition: the finished tree was released")
        _path, _branch, also = gone
        return also

    def said_about_the_database(self, also: list[str]) -> str:
        lines = [line for line in also if self.name in line]
        self.assertEqual(1, len(lines), also)
        return lines[0]


class TestTheDatabaseThatStaysIsNamed(TreeWithItsOwnDatabase):

    def test_with_no_psql_the_removal_names_the_database_and_why(self):
        """The machine #513 came from: the project's driver made it, nothing here can drop it."""
        self.a_tree_with_a_database()
        with mock.patch.object(worktree, "has_client", return_value=False), \
                mock.patch.object(worktree, "_psql", side_effect=AssertionError("no psql here")):
            also = self.released()

        line = self.said_about_the_database(also)
        self.assertIn("stays", line)
        self.assertIn("psql", line)

    def test_a_server_that_refuses_the_drop_is_said(self):
        """`drop database` without FORCE: a dev server still connected keeps it, and says so."""
        self.a_tree_with_a_database()

        def server(_dsn, sql):
            return (False, "") if sql.startswith("drop") else (True, "1")

        with mock.patch.object(worktree, "has_client", return_value=True), \
                mock.patch.object(worktree, "_psql", side_effect=server):
            also = self.released()

        line = self.said_about_the_database(also)
        self.assertIn("stays", line)
        self.assertIn("refused", line)

    def test_a_server_out_of_reach_is_said(self):
        self.a_tree_with_a_database()
        with mock.patch.object(worktree, "has_client", return_value=True), \
                mock.patch.object(worktree, "_psql", return_value=(False, "")):
            also = self.released()

        line = self.said_about_the_database(also)
        self.assertIn("stays", line)
        self.assertIn("reach", line)

    def test_a_dropped_database_is_said_as_gone(self):
        self.a_tree_with_a_database()
        with mock.patch.object(worktree, "has_client", return_value=True), \
                mock.patch.object(worktree, "_psql", return_value=(True, "")):
            also = self.released()

        self.assertEqual(f"the database {self.name}", self.said_about_the_database(also))

    def test_a_database_the_server_never_had_is_not_named(self):
        """The drop failed because there was nothing to drop: no line for a database that never was."""
        self.a_tree_with_a_database()

        def server(_dsn, sql):
            return (False, "") if sql.startswith("drop") else (True, "")

        with mock.patch.object(worktree, "has_client", return_value=True), \
                mock.patch.object(worktree, "_psql", side_effect=server):
            also = self.released()

        self.assertFalse([line for line in also if self.name in line], also)


class TestAnAgentsTreeSaysItToo(TreeWithItsOwnDatabase):
    """The path #513 took: the tree `worktree-create` made for an agent, removed at the chat's
    Stop by `release_agents_trees`, which collected nothing to say."""

    def test_the_agents_tree_names_the_database_it_left(self):
        tree = self.tmp / "agent-a1"
        git(["worktree", "add", "-q", "-b", "agent-a1", str(tree), "origin/main"], self.repo)
        body = worktree.record(self.ctx(), "agent-a1", tree.as_posix(), "agent-a1", True,
                               harness_id="C")
        self.name = body["database"]
        url = worktree.dsn_for(self.ctx(), self.name)
        (tree / ".env").write_text(f"DATABASE_URL={url}\n", encoding="utf-8")

        notes: list[str] = []
        with mock.patch.object(worktree, "has_client", return_value=False):
            gone = worktree.release_agents_trees(self.ctx(), "C", notes=notes)

        self.assertEqual([str(tree)], gone)
        self.assertIn("psql", self.said_about_the_database(notes))


if __name__ == "__main__":
    unittest.main()
