"""Card 0198, #521: `claude-bp database --orphans` lists where there is no `psql`.

On the machine #513 came from there is no `psql`: the project makes each tree's database through
`psycopg` from its own virtualenv (`worktree_setup`). There `--orphans` exited 1 with a query to
run by hand and one flat list of names "made for trees of this clone", no drop commands; and two
of those names (a tree named with no session hash, `app_feedback_word_word`) were ones the printed
query could not return, its pattern wanting such a hash.

Now the interpreter of the main checkout's virtualenv that has a driver is found by what is
installed in it, and the one command that lists through it is given; that command
(`--python`) lists exactly as `psql` does, drop commands included. The query given for the driver
returns every name the message calls this clone's.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import stat
import unittest
from unittest import mock

from helpers import gate_module
from test_a_removed_trees_database_is_dropped_or_named import TreeWithItsOwnDatabase

from claude_bestpractice import worktree

HEAD = "repo"
AN_AGENTS = f"{HEAD}_agent_a0123456789abcdef"
# A tree named with no session hash: recorded here, and no pattern of derived names matches it.
NAMED_PLAINLY = f"{HEAD}_feedback_word_word"
RECORDED_AND_GONE_FROM_THE_SERVER = f"{HEAD}_agent_a9999999999999999"
A_SESSIONS = f"{HEAD}_fix_the_sheet_1a2b3c4d"
NOT_OURS = ["app_dev", f"{HEAD}_test", f"{HEAD}_backup_20241201", "postgres"]


def by_the_query(query: str, server: list[str]) -> list[str]:
    """What Postgres returns for the query `orphaned_databases` gives, over these names: the
    statement's own clauses, read back out of it and applied."""
    found = re.fullmatch(
        r"select datname from pg_database where \((?:datname in \((?P<mine>[^)]*)\) or )?"
        r"datname ~ '(?P<pattern>[^']*)' and datname !~ '(?P<dated>[^']*)'\) "
        r"and datname not in \((?P<kept>[^)]*)\) order by 1", query)
    assert found, query
    mine = set(re.findall(r"'([^']*)'", found["mine"] or ""))
    kept = set(re.findall(r"'([^']*)'", found["kept"]))
    return sorted(name for name in server if name not in kept and (
        name in mine or (re.search(found["pattern"], name)
                         and not re.search(found["dated"], name))))


@unittest.skipIf(os.name == "nt", "the stand-in interpreter is a shell script")
class TestWithNoPsql(TreeWithItsOwnDatabase):

    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(HEAD, self.repo.name, "precondition: the fixture's clone is named repo")
        self.tree, _branch = self.a_tree_with_a_database()
        for name in (AN_AGENTS, NAMED_PLAINLY, RECORDED_AND_GONE_FROM_THE_SERVER):
            worktree.remember_database(self.ctx(), name)
        self.server = [AN_AGENTS, NAMED_PLAINLY, A_SESSIONS, self.name, *NOT_OURS]
        self.python = ""

    def a_virtualenv_with(self, driver: str, exits: int = 0) -> str:
        """The main checkout's `.venv`, `driver` installed in it; its interpreter answers what
        the server holds, and only to a listing of `pg_database` on the maintenance database."""
        venv = self.repo / ".venv"
        (venv / "lib" / "python3.12" / "site-packages" / driver).mkdir(parents=True)
        python = venv / "bin" / "python"
        python.parent.mkdir(parents=True, exist_ok=True)
        names = "\n".join(self.server)
        python.write_text(
            "#!/bin/sh\n"
            f"[ {exits} = 0 ] || {{ echo \"ModuleNotFoundError: No module named 'psycopg'\" >&2;"
            f" exit {exits}; }}\n"
            'case "$CLAUDE_BP_DSN" in */postgres) ;; *) echo "wrong dsn: $CLAUDE_BP_DSN" >&2; '
            "exit 3;; esac\n"
            'case "$CLAUDE_BP_SQL" in *pg_database*) ;; *) exit 4;; esac\n'
            f"printf '%s\\n' '{names}'\n", encoding="utf-8")
        python.chmod(python.stat().st_mode | stat.S_IXUSR)
        self.python = str(python)
        return self.python

    def run_it(self, python: str = ""):
        cli = gate_module("claude-bp")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(worktree, "has_client", return_value=False), \
                mock.patch.object(worktree, "_psql", side_effect=AssertionError("no psql here")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.cmd_database_orphans(self.ctx(), python=python)
        return code, out.getvalue(), err.getvalue()

    def test_the_one_command_that_lists_here_is_given(self):
        python = self.a_virtualenv_with("psycopg")

        code, _out, said = self.run_it()

        self.assertEqual(1, code)
        self.assertIn(f"claude-bp database --orphans --python {python}", said)

    def test_a_psycopg2_virtualenv_is_found_too(self):
        python = self.a_virtualenv_with("psycopg2")

        self.assertEqual(python, worktree.python_with_a_driver(self.ctx()))

    def test_a_virtualenv_with_no_driver_is_not_offered(self):
        self.a_virtualenv_with("requests")

        self.assertEqual("", worktree.python_with_a_driver(self.ctx()))

    def test_that_command_lists_with_a_drop_for_each_of_this_clones(self):
        python = self.a_virtualenv_with("psycopg")

        code, printed, said = self.run_it(python)

        self.assertEqual(0, code, said)
        for name in (AN_AGENTS, NAMED_PLAINLY):
            self.assertIn(f'drop database "{name}";', printed)
        self.assertIn(f"  {A_SESSIONS}\n", printed)
        self.assertNotIn(f'drop database "{A_SESSIONS}"', printed)
        self.assertNotIn(RECORDED_AND_GONE_FROM_THE_SERVER, printed)
        self.assertNotIn(self.name, printed)
        for name in NOT_OURS:
            self.assertNotIn(f'"{name}"', printed)

    def test_what_it_lists_is_what_its_query_returns(self):
        python = self.a_virtualenv_with("psycopg")
        with mock.patch.object(worktree, "has_client", return_value=False):
            found = worktree.orphaned_databases(self.ctx(), python=python)

        self.assertEqual("", found.why)
        self.assertEqual(sorted(found.ours + found.unrecorded),
                         by_the_query(found.query, self.server))

    def test_every_name_called_this_clones_is_one_the_query_returns(self):
        code, _out, said = self.run_it()

        self.assertEqual(1, code)
        query = re.search(r"(select datname from pg_database .* order by 1)", said).group(1)
        returned = by_the_query(query, self.server)
        mine = said.split("made for trees of this clone", 1)[1]
        called_ours = re.findall(r'drop database "([^"]+)";', mine)
        self.assertEqual(sorted([AN_AGENTS, NAMED_PLAINLY, RECORDED_AND_GONE_FROM_THE_SERVER]),
                         sorted(called_ours))
        on_the_server = [name for name in called_ours if name in self.server]
        self.assertEqual(on_the_server, [name for name in on_the_server if name in returned])
        self.assertIn(NAMED_PLAINLY, returned)

    def test_an_interpreter_that_fails_says_why(self):
        python = self.a_virtualenv_with("psycopg", exits=1)

        code, _out, said = self.run_it(python)

        self.assertEqual(1, code)
        self.assertIn("No module named 'psycopg'", said)


if __name__ == "__main__":
    unittest.main()
