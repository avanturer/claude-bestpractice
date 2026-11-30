"""Destructive SQL is read by the grammar of the text it is in (card 0042, decision 0133).

The founder: "в целом в плагине не должно быть костыля". The gates read migrations with regular
expressions: `ALTER TABLE public.users DROP email` went through the write gate, so did
`DROP MATERIALIZED VIEW`; `DELETE FROM users /* WHERE id=1 */` merged as guarded, and an UPDATE
whose Python literal was written in two pieces was held for a WHERE it has. Each input of that
audit is here, and the lexer is held to SQLite's own on what it can run.
"""

from __future__ import annotations

import random
import sqlite3
import unittest

from helpers import git
from test_a_merge_is_judged_by_its_diff import DiffCase
from test_airlock import GateCase

from claude_bestpractice import mergecheck, sqlscan

SQL = "migrations/0002_change.sql"
ALEMBIC = "alembic/versions/0002_change.py"


def kinds(text: str, path: str = SQL) -> set[str]:
    return {found.kind for found in sqlscan.findings(text, path)}


class TestWhatLosesSchemaIsReadOffTheStatements(unittest.TestCase):
    def test_the_audits_drops_are_found(self):
        for text in ("ALTER TABLE public.users DROP email;", "ALTER TABLE IF EXISTS u DROP email;",
                     "ALTER TABLE ONLY u DROP COLUMN x;", 'ALTER TABLE "s"."u" DROP "x";',
                     "DROP MATERIALIZED VIEW IF EXISTS stats;", "DROP VIEW v;",
                     "ALTER TABLE u ADD COLUMN a int, DROP COLUMN b;",
                     "ALTER TABLE u ALTER COLUMN a SET DATA TYPE bigint;",
                     "ALTER TABLE u RENAME email TO mail;", "TRUNCATE TABLE u;", "truncate u;"):
            self.assertIn(sqlscan.SCHEMA, kinds(text), text)

    def test_what_loses_no_data_is_not_found(self):
        for text in ("ALTER TABLE u DROP CONSTRAINT u_check, ADD CONSTRAINT u_check CHECK (a IN (1, 2));",
                     "ALTER TABLE u ALTER COLUMN bio DROP NOT NULL;", "ALTER TABLE u ALTER COLUMN a DROP DEFAULT;",
                     "DROP INDEX IF EXISTS u_email;", "ALTER TABLE u RENAME CONSTRAINT a TO b;",
                     "CREATE TRIGGER t AFTER TRUNCATE ON products FOR EACH STATEMENT EXECUTE FUNCTION f();",
                     "GRANT SELECT, TRUNCATE ON u TO app;",
                     "COMMENT ON TABLE u IS 'we DROP TABLE u later; TRUNCATE it';",
                     "-- DROP TABLE u;\nCREATE INDEX i ON u (a);", "/* DROP TABLE u; */ SELECT 1;",
                     'CREATE TABLE "DROP TABLE u" (a int);'):
            self.assertNotIn(sqlscan.SCHEMA, kinds(text), text)

    def test_a_function_body_runs_when_called_and_a_do_block_runs_now(self):
        """fuddy's 0116 defines a trigger function that truncates the search index: creating it
        truncates nothing, and the old reading held the migration for it."""
        function = ("CREATE FUNCTION f() RETURNS trigger LANGUAGE plpgsql AS $$\n"
                    "BEGIN TRUNCATE product_search; RETURN NULL; END $$;")
        self.assertEqual(set(), kinds(function))
        self.assertIn(sqlscan.SCHEMA, kinds("DO $$ BEGIN DROP TABLE legacy; END $$;"))
        self.assertIn(sqlscan.SCHEMA, kinds("DO $body$ BEGIN EXECUTE 'DROP TABLE ' || t; END $body$;"))


class TestSqlIsLexedAsPostgresLexesIt(unittest.TestCase):
    def test_a_comment_holds_no_where(self):
        self.assertIn(sqlscan.ROWS, kinds("DELETE FROM users /* WHERE id=1 */;"))
        self.assertIn(sqlscan.ROWS, kinds("DELETE FROM users -- WHERE id=1\n;"))
        self.assertNotIn(sqlscan.ROWS, kinds("DELETE FROM users /* why */ WHERE id = 1;"))

    def test_block_comments_nest(self):
        self.assertEqual(set(), kinds("/* outer /* inner */ DROP TABLE u; */ SELECT 1;"))

    def test_an_escape_string_ends_at_its_own_quote(self):
        self.assertIn(sqlscan.ROWS, kinds("UPDATE t SET a = E'it\\'s; WHERE x';"))
        self.assertNotIn(sqlscan.ROWS, kinds("UPDATE t SET a = E'it\\'s' WHERE id = 1;"))

    def test_a_dollar_quoted_value_ends_nothing(self):
        self.assertNotIn(sqlscan.ROWS, kinds("UPDATE t SET body = $q$one; WHERE$q$ WHERE id = 1;"))
        self.assertIn(sqlscan.ROWS, kinds("UPDATE t SET body = $q$one; WHERE two$q$;"))

    def test_a_where_of_a_subquery_is_not_the_statements(self):
        self.assertIn(sqlscan.ROWS, kinds("UPDATE t SET a = (SELECT b FROM u WHERE u.id = t.id);"))
        self.assertNotIn(sqlscan.ROWS, kinds("UPDATE t x SET a = 1 FROM u WHERE u.id = x.id;"))
        self.assertIn(sqlscan.ROWS, kinds("WITH gone AS (DELETE FROM t RETURNING id) SELECT 1;"))

    def test_an_upsert_or_a_foreign_key_writes_no_rows_with_no_where(self):
        for text in ("INSERT INTO t VALUES (1) ON CONFLICT (id) DO UPDATE SET a = 1;",
                     "CREATE TABLE c (p int REFERENCES p ON DELETE SET NULL ON UPDATE CASCADE);",
                     "SELECT * FROM t FOR UPDATE;"):
            self.assertNotIn(sqlscan.ROWS, kinds(text), text)

    def test_what_loses_schema_is_what_sqlite_loses(self):
        """The truth is the database: each script SQLite runs whole, in a database with a table,
        a view and an index, loses a table, a view or a column exactly where the reading finds
        it. Postgres nests block comments and SQLite does not, so a script with two openers is
        not asked."""
        if sqlite3.sqlite_version_info < (3, 35):
            self.skipTest("SQLite before 3.35 has no DROP COLUMN")
        pieces = ["DROP TABLE users", "ALTER TABLE users DROP COLUMN email",
                  "ALTER TABLE main.users DROP email", "ALTER TABLE users RENAME TO people",
                  "ALTER TABLE users RENAME COLUMN email TO mail", "ALTER TABLE users ADD nick text",
                  "DROP VIEW names", "DROP INDEX users_id", "SELECT 1", "DELETE FROM users",
                  "UPDATE users SET email = 'x'", ";", ";", ";", "\n", " ", "'", "''", '"', "--",
                  "/*", "*/", "`"]
        rng = random.Random(20261130)
        checked = 0
        for _ in range(6000):
            script = " ".join(rng.choice(pieces) for _ in range(rng.randint(1, 7)))
            if script.count("/*") > 1:
                continue
            lost = _lost_in_sqlite(script)
            if lost is None:
                continue
            checked += 1
            self.assertEqual(lost, sqlscan.SCHEMA in kinds(script), script)
        self.assertGreater(checked, 500)


def _lost_in_sqlite(script: str) -> bool | None:
    """Did SQLite lose a table, a view or a column running `script`? None where it refused it."""
    db = sqlite3.connect(":memory:")
    try:
        db.executescript("CREATE TABLE users (id int, email text, name text);"
                         "CREATE VIEW names AS SELECT name FROM users;"
                         "CREATE INDEX users_id ON users (id);")
        before = _shape(db)
        try:
            db.executescript(script)
        except sqlite3.Error:
            return None
        return bool(before - _shape(db))
    finally:
        db.close()


def _shape(db: sqlite3.Connection) -> set[tuple[str, str]]:
    named = db.execute("SELECT type, name FROM sqlite_master WHERE type IN ('table', 'view')").fetchall()
    columns = {(name, row[1]) for kind, name in named if kind == "table"
               for row in db.execute(f'PRAGMA table_info("{name}")')}
    return {(name, "") for _, name in named} | columns


class TestCodeIsReadByItsOwnGrammar(unittest.TestCase):
    def test_python_joins_what_python_joins(self):
        self.assertNotIn(sqlscan.ROWS, kinds('op.execute("UPDATE users SET a = 1 " "WHERE id = 1")', ALEMBIC))
        self.assertNotIn(sqlscan.ROWS, kinds('op.execute(\n    "UPDATE users SET a = 1 "\n    "WHERE id = 1"\n)', ALEMBIC))
        self.assertNotIn(sqlscan.ROWS, kinds('op.execute(f"DELETE FROM {table} WHERE id = {n}")', ALEMBIC))
        self.assertIn(sqlscan.ROWS, kinds('op.execute("UPDATE users SET a = 1")\nop.execute("SELECT 1 WHERE true")', ALEMBIC))

    def test_a_python_comment_or_docstring_runs_nothing(self):
        text = '"""Drops nothing: DROP TABLE users is the next one."""\n# TRUNCATE users\nop.add_column("u", c)\n'
        self.assertEqual(set(), kinds(text, ALEMBIC))

    def test_the_way_back_is_not_the_change(self):
        self.assertEqual(set(), kinds('def upgrade():\n    op.create_table("t")\n\n'
                                      'def downgrade():\n    op.drop_table("t")\n', ALEMBIC))
        self.assertEqual(set(), kinds('operations = [migrations.RunSQL("CREATE TABLE t (a int)", '
                                      'reverse_sql="DROP TABLE t")]', "app/migrations/0002_t.py"))
        self.assertIn(sqlscan.SCHEMA, kinds('with op.batch_alter_table("u") as batch:\n'
                                            '    batch.drop_column("x")\n', ALEMBIC))
        self.assertIn(sqlscan.SCHEMA, kinds('op.alter_column("u", "x", new_column_name="y")', ALEMBIC))

    def test_other_languages_by_their_literals(self):
        self.assertEqual(set(), kinds("// DROP TABLE users\nawait knex.schema.createTable('t', f)",
                                      "migrations/0002_t.js"))
        self.assertIn(sqlscan.SCHEMA, kinds("await knex.raw('ALTER TABLE public.users DROP email')",
                                            "migrations/0002_t.js"))
        self.assertNotIn(sqlscan.ROWS, kinds('db.Exec("UPDATE t SET a = 1 " +\n  "WHERE id = 1")',
                                             "migrations/0002_t.go"))
        self.assertIn(sqlscan.SCHEMA, kinds("execute <<~SQL\n  DROP TABLE users;\nSQL\n",
                                            "db/migrate/20260101_drop.rb"))
        self.assertEqual(set(), kinds("Never DROP TABLE users here.", "migrations/README.md"))

    def test_what_a_change_adds_is_what_the_file_gained(self):
        before = "DROP TABLE legacy;\nCREATE TABLE a (id int);\n"
        self.assertEqual([], sqlscan.added(before, before + "-- a note\n", SQL))
        gained = sqlscan.added(before, before + "DROP TABLE legacy;\n", SQL)
        self.assertEqual(["DROP TABLE"], [found.what for found in gained])


class TestTheWriteGateReadsTheStatements(GateCase):
    def setUp(self) -> None:
        super().setUp()
        self.reach_traction()
        self.start()

    def writing(self, tool: str, tool_input: dict) -> bool:
        proc = self.gate("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                      "tool_name": tool, "tool_input": tool_input})
        return "destructive DDL" in self.hook_reason(proc)

    def test_the_audits_drops_are_refused(self):
        for body in ("ALTER TABLE public.users DROP email;", "ALTER TABLE IF EXISTS u DROP email;",
                     "ALTER TABLE ONLY u DROP COLUMN x;", "DROP MATERIALIZED VIEW stats;"):
            with self.subTest(body=body):
                self.assertTrue(self.writing("Write", {"file_path": str(self.repo / SQL), "content": body}))

    def test_a_drop_written_through_the_shell_is_refused(self):
        self.assertTrue(self.writing("Bash", {"command": f'echo "ALTER TABLE public.users DROP email;" >> {SQL}'}))
        self.assertTrue(self.writing("Bash", {"command": f"cat > {SQL} <<'EOF'\nDROP MATERIALIZED VIEW s;\nEOF\n"}))

    def test_an_edit_is_read_with_the_file_it_lands_in(self):
        """An Edit's new text alone cannot be lexed: inside `downgrade()` a drop is the way back,
        and the old reading refused it."""
        migration = self.repo / ALEMBIC
        migration.parent.mkdir(parents=True, exist_ok=True)
        migration.write_text('def upgrade():\n    op.create_table("t")\n\n\n'
                             'def downgrade():\n    pass\n', encoding="utf-8")
        edit = {"file_path": str(migration), "old_string": "    pass\n", "new_string": '    op.drop_table("t")\n'}
        self.assertFalse(self.writing("Edit", edit))
        edit = {"file_path": str(migration), "old_string": '    op.create_table("t")\n',
                "new_string": '    op.drop_column("users", "email")\n'}
        self.assertTrue(self.writing("Edit", edit))

    def test_a_comment_naming_a_drop_is_no_drop(self):
        body = "/* DROP TABLE users once nothing reads it */\nCREATE INDEX i ON users (id);"
        self.assertFalse(self.writing("Write", {"file_path": str(self.repo / SQL), "content": body}))


class TestTheMergeGateReadsTheStatements(DiffCase):
    def migrated(self, body: str, name: str = SQL) -> None:
        self.ready({name: body})
        self.reviewed()

    def test_a_where_in_a_comment_does_not_guard_a_delete(self):
        self.migrated("DELETE FROM users /* WHERE id=1 */;\n")
        self.assertIn(mergecheck.DESTRUCTIVE, self.refused())

    def test_a_python_literal_in_two_pieces_is_one_statement(self):
        self.migrated('def upgrade():\n    op.execute("UPDATE users SET active = false " "WHERE id = 1")\n',
                      name=ALEMBIC)
        self.assert_merges()

    def test_a_drop_the_trunk_already_has_is_not_the_pull_requests(self):
        self.write(SQL, "DROP TABLE legacy;\n")
        self.commit("an old migration")
        git(["branch", "-f", "main", "HEAD"], self.repo)
        self.migrated("DROP TABLE legacy;\n-- why: nothing reads it since 2.0\n")
        self.assert_merges()


if __name__ == "__main__":
    unittest.main()
