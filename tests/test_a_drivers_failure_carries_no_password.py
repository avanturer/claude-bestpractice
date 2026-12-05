"""A driver's failure under `claude-bp database --orphans --python` carries no password (card 0202).

The message was the last line the interpreter wrote to stderr: the traceback's, which for a URL the
client library cannot parse is the URL itself, password and all, printed to the session. It is now
the first line of the exception, with the password taken out.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from claude_bestpractice import worktree

SECRET = "s3cr/et#1"
DSN = f"postgresql://app:{SECRET}@db.example:5432/postgres?sslmode=require"


def a_driver_that_raises(where: Path, message: str) -> None:
    """A `psycopg` whose `connect` raises `message`, as libpq words a URL it cannot read."""
    package = where / "psycopg"
    package.mkdir()
    (package / "__init__.py").write_text(
        f"class ProgrammingError(Exception):\n    pass\n\n\n"
        f"def connect(dsn, **_options):\n    raise ProgrammingError({message!r}.replace('DSN', dsn))\n",
        encoding="utf-8")


class TestADriversFailure(unittest.TestCase):
    def failed_with(self, message: str) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            a_driver_that_raises(Path(tmp), message)
            with mock.patch.dict(os.environ, {"PYTHONPATH": tmp}):
                answered, said = worktree._through(sys.executable, DSN, "select 1")
        self.assertFalse(answered)
        return said

    def test_a_url_it_cannot_parse_is_said_without_its_password(self):
        said = self.failed_with('invalid dsn: missing "=" after "DSN" in connection info string')

        self.assertNotIn(SECRET, said)
        self.assertIn("invalid dsn", said)
        self.assertIn("db.example", said)

    def test_the_exceptions_first_line_is_what_is_said(self):
        said = self.failed_with('connection to server at "db.example" failed: refused\n'
                                "\tIs the server running on that host?")

        self.assertEqual('connection to server at "db.example" failed: refused', said)


if __name__ == "__main__":
    unittest.main()
