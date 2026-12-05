"""Card 0189, follow-up to #513: every removal names the database it leaves on the server, and the
databases of trees removed before that are listed for the founder.

The first pass made the Stop's removal of an agent's tree say which database stayed. The session
start's reaper (`reap_unused`), `claude-bp sweep` and repair 0017 (`finish_removals`) computed the
same line and dropped it. And the databases of trees removed earlier lost their records with their
trees: nothing here remembered them, dozens on one dev server. `claude-bp database --orphans`
lists them with the statement that drops each, and drops none (decision 0022).
"""

from __future__ import annotations

import contextlib
import io
import json
import time
import unittest
from unittest import mock

from helpers import gate_module, git
from test_a_landed_agents_tree_is_swept import LandedAgentTree
from test_a_removed_trees_database_is_dropped_or_named import SHARED, TreeWithItsOwnDatabase

from claude_bestpractice import board, migrate, store, worktree

def _patched(**values):
    stack = contextlib.ExitStack()
    for name, value in values.items():
        stack.enter_context(mock.patch.object(worktree, name, return_value=value))
    stack.enter_context(mock.patch.object(worktree, "_psql",
                                          side_effect=AssertionError("no psql here")))
    return stack


class TestTheSessionStartNamesIt(TreeWithItsOwnDatabase):

    def test_the_reaper_names_the_database_it_left(self):
        tree, _branch = self.a_tree_with_a_database()
        notes: list[str] = []
        with _patched(has_client=False):
            removed = worktree.reap_unused(self.ctx(), live=set(), notes=notes)

        self.assertEqual([str(tree)], removed)
        line = self.said_about_the_database(notes)
        self.assertIn("stays", line)
        self.assertIn("psql", line)

    def test_the_start_keeps_that_line_in_its_housekeeping(self):
        start = gate_module("session-start")
        stays = "the database repo_x stays on the server: there is no `psql` on this machine"

        line = start._swept_line(["/somewhere/tree"], [stays])

        self.assertIn("removed 1 unused worktree(s)", line)
        self.assertIn(stays, line)


class TestTheRepairNamesIt(TreeWithItsOwnDatabase):
    """Repair 0017: a tree removed by hand, its record still here, its database still there."""

    def removed_by_hand(self):
        tree, branch = self.a_tree_with_a_database()
        git(["worktree", "remove", str(tree)], self.repo)
        return tree, branch

    def test_finish_removals_names_the_database_it_could_not_drop(self):
        tree, _branch = self.removed_by_hand()
        notes: list[str] = []
        with _patched(has_client=False):
            cleaned = worktree.finish_removals(self.ctx(), notes=notes)

        self.assertIn(str(tree), cleaned)
        line = self.said_about_the_database(notes)
        self.assertIn("stays", line)
        self.assertIn("psql", line)

    def test_the_upgrade_line_says_it(self):
        self.removed_by_hand()
        with _patched(has_client=False):
            said = migrate._finish_removals_done_by_hand(self.ctx())

        self.assertIn(f"the database {self.name} stays on the server", said)

    def test_a_server_that_refuses_is_said_too(self):
        self.removed_by_hand()

        def server(_dsn, sql):
            return (False, "") if sql.startswith("drop") else (True, "1")

        notes: list[str] = []
        with mock.patch.object(worktree, "has_client", return_value=True), \
                mock.patch.object(worktree, "_psql", side_effect=server):
            worktree.finish_removals(self.ctx(), notes=notes)

        self.assertIn("refused", self.said_about_the_database(notes))


class TestTheSweepNamesIt(LandedAgentTree):
    """`claude-bp sweep` over a landed agent's tree that has a database of its own."""

    def setUp(self) -> None:
        super().setUp()
        exclude = self.repo / ".git" / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write(".env\n")
        (self.repo / ".env").write_text(f"DATABASE_URL={SHARED}\n", encoding="utf-8")
        _record, body = worktree.record_for(self.ctx(), self.tree)
        self.name = str(body.get("database") or "")
        self.assertTrue(self.name, "precondition: the record names the tree's database")
        worktree.isolate_database(self.tree, worktree.dsn_for(self.ctx(), self.name),
                                  seed_from=self.repo)
        self.assertIn(self.name, (self.tree / ".env").read_text(encoding="utf-8"))
        self.left_alone()
        self.settle(time.time() - 3600)

    def test_sweep_named_names_the_database_it_left(self):
        notes: list[str] = []
        with _patched(has_client=False):
            removed, _kept, left = worktree.sweep_named(self.ctx(), notes=notes)

        self.assertEqual([str(self.tree)], removed, left)
        lines = [line for line in notes if self.name in line]
        self.assertEqual(1, len(lines), notes)
        self.assertIn("psql", lines[0])

    def test_claude_bp_sweep_prints_it(self):
        cli = gate_module("claude-bp")
        out = io.StringIO()
        with _patched(has_client=False), contextlib.redirect_stdout(out):
            cli.cmd_sweep(self.ctx())

        printed = out.getvalue()
        self.assertIn(f"removed {self.tree}", printed)
        self.assertIn(f"the database {self.name} stays on the server", printed)


# What the server holds, by why it is there.
HEAD = "repo"
AN_AGENTS = f"{HEAD}_agent_a0123456789abcdef"
A_SESSIONS = f"{HEAD}_fix_the_sheet_1a2b3c4d"
FROM_A_GONE_TREE = "feature_x_agent_a3333333333333333"
NOT_OURS = ["app_dev", f"{HEAD}_test", f"{HEAD}_backup_20241201",
            "otherproject_agent_a0123456789abcdef", "postgres"]


class TestTheOrphansAreListed(TreeWithItsOwnDatabase):

    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(HEAD, self.repo.name, "precondition: the fixture's clone is named repo")
        self.tree, _branch = self.a_tree_with_a_database()
        # A record of an agent's tree made from a tree called feature-x, itself gone since:
        # all that is left of what that tree made.
        store.write_json(store.tier_b(self.ctx(), "worktrees", "agent-a2222222222222222.json"), {
            "path": str(self.tmp / "gone" / "agent-a2222222222222222"),
            "database": "feature_x_agent_a2222222222222222",
            "provisioned_by_plugin": True,
        })
        self.server = [AN_AGENTS, A_SESSIONS, FROM_A_GONE_TREE, self.name, *NOT_OURS]
        self.asked: list[str] = []

    def psql(self, _dsn, sql):
        self.asked.append(sql)
        if "pg_database" in sql:
            return True, "\n".join(self.server)
        return False, ""

    def listed(self):
        with mock.patch.object(worktree, "has_client", return_value=True), \
                mock.patch.object(worktree, "_psql", side_effect=self.psql):
            return worktree.orphaned_databases(self.ctx())

    def test_only_the_names_this_clone_derives_and_no_tree_names_are_listed(self):
        names, why, _query = self.listed()

        self.assertEqual("", why)
        self.assertEqual(sorted([AN_AGENTS, A_SESSIONS, FROM_A_GONE_TREE]), sorted(names))

    def test_nothing_is_dropped(self):
        self.listed()
        self.assertFalse([sql for sql in self.asked if "drop" in sql.lower()], self.asked)

    def test_the_command_prints_each_with_its_drop_statement(self):
        cli = gate_module("claude-bp")
        out = io.StringIO()
        with mock.patch.object(worktree, "has_client", return_value=True), \
                mock.patch.object(worktree, "_psql", side_effect=self.psql), \
                contextlib.redirect_stdout(out):
            code = cli.cmd_database_orphans(self.ctx())

        printed = out.getvalue()
        self.assertEqual(0, code)
        self.assertIn(f'drop database "{AN_AGENTS}";', printed)
        self.assertIn(f'drop database "{FROM_A_GONE_TREE}";', printed)
        self.assertNotIn(self.name, printed)
        self.assertFalse([sql for sql in self.asked if "drop" in sql.lower()], self.asked)

    def test_with_no_psql_it_says_so_and_gives_the_query_for_the_driver(self):
        cli = gate_module("claude-bp")
        err = io.StringIO()
        with _patched(has_client=False), contextlib.redirect_stderr(err):
            code = cli.cmd_database_orphans(self.ctx())

        said = err.getvalue()
        self.assertEqual(1, code)
        self.assertIn("psql", said)
        self.assertIn("driver", said)
        self.assertIn("select datname from pg_database where datname ~", said)
        # The tree still standing keeps its database out of the query, and the shared one too.
        self.assertIn(f"'{self.name}'", said)
        self.assertIn("'app_dev'", said)

    def test_the_query_and_the_filter_are_one_pattern(self):
        """The query given to the driver is the filter applied here: the same pattern in both."""
        import re

        _names, _why, query = self.listed()
        pattern = re.search(r"datname ~ '([^']*)'", query).group(1)
        kept = set(re.findall(r"'([^']*)'", query.split("not in", 1)[1]))
        by_the_query = [name for name in self.server
                        if re.match(pattern, name) and not re.search(r"_[0-9]{8}$", name)
                        and name not in kept]
        self.assertEqual(sorted([AN_AGENTS, A_SESSIONS, FROM_A_GONE_TREE]), sorted(by_the_query))

    def test_status_housekeeping_mentions_them_once(self):
        with mock.patch.object(worktree, "has_client", return_value=True), \
                mock.patch.object(worktree, "_psql", side_effect=self.psql):
            notes = board.live_housekeeping(self.ctx())

        about = [note for note in notes if "--orphans" in note]
        self.assertEqual(1, len(about), notes)
        self.assertIn("3 database(s)", about[0])

    def test_a_server_out_of_reach_says_nothing_in_status(self):
        with mock.patch.object(worktree, "has_client", return_value=True), \
                mock.patch.object(worktree, "_psql", return_value=(False, "")):
            self.assertEqual("", worktree.orphans_line(self.ctx()))

    def test_a_clone_with_no_postgres_asks_no_server(self):
        (self.repo / ".env").write_text("API=1\n", encoding="utf-8")
        with _patched(has_client=True):
            names, why, _query = worktree.orphaned_databases(self.ctx())

        self.assertEqual([], names)
        self.assertIn("no Postgres URL", why)


if __name__ == "__main__":
    unittest.main()
