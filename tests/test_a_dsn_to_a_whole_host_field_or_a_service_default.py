"""A DSN whose whole host is a Python f-string field, or a shell variable whose default is a compose
service's name, and whose password is its user's own name, is no credential (card 0191, #517).

Refused live, 2.30.1: a Postgres URL with user and password the same word (`app`/`app`), its host
written as the f-string field `{PGHOST}`, and the same URL with its host the shell default
`${DB_HOST:-db}`, while `${PGHOST}` and `$db` passed (card 0182). Each holds the name of the
service the bare variable holds, so each is judged as the bare variable is. What lets it through is
the pair, as for 0182: a password that is not the user's name is refused, and so is a field with
literal text beside it or a default a reader can name (`${DB_HOST:-db.acme.io}`). Every URL below
is put together at run time, so no line of this file reads as one.
"""

from __future__ import annotations

import unittest

from helpers import RepoCase

from claude_bestpractice import redact

PASSWORD = "Zq8vLx2p"  # not the user's name: refused whatever the host
AT = "@"
# The whole host one f-string field, or one shell variable whose default is a compose service.
FIELDS = ("{PGHOST}", "{db_host}", "{DB}")
DEFAULTS = ("${DB_HOST:-db}", "${DB_HOST:-postgres}", "${PGHOST-db}", "${DB_HOST:-DB}")
# Hosts a reader can name: a field or a default with a domain or an address in it.
NAMED = ("{PGHOST}.acme.io", "db-{env}.acme.io", "${DB_HOST:-db.acme.io}", "${DB_HOST:-10.0.0.7}",
         "${DB_HOST:-dbx}", "${DB_HOST:-db}.acme.io")


def dsn(user: str, password: str, host: str, scheme: str = "postgresql") -> str:
    return f"{scheme}://{user}:{password}{AT}{host}:5432/app"


class TestAWholeHostFieldOrAServiceDefault(unittest.TestCase):
    def test_the_users_own_name_passes_and_any_other_password_is_refused(self):
        for host in FIELDS + DEFAULTS:
            for scheme, user in (("postgresql", "app"), ("postgres", "postgres"), ("mysql", "app")):
                with self.subTest(host=host, scheme=scheme, user=user):
                    placeholder = dsn(user, user, host, scheme)
                    self.assertEqual([], redact.find(placeholder))
                    self.assertEqual([], redact.locate(placeholder))
                    self.assertEqual(placeholder, redact.scrub(placeholder))
                    real = dsn(user, PASSWORD, host, scheme)
                    self.assertEqual(["url-credentials"], redact.find(real))
                    self.assertNotIn(PASSWORD, redact.scrub(real))

    def test_without_a_port_or_a_path_too(self):
        for host in ("{PGHOST}", "${DB_HOST:-db}"):
            with self.subTest(host=host):
                self.assertEqual([], redact.find(f'url = "postgresql://app:app{AT}{host}"'))
                self.assertEqual([], redact.find(f"postgresql://app:app{AT}{host}/app"))


class TestAHostAReaderCanNameIsStillJudged(unittest.TestCase):
    def test_a_field_or_default_beside_or_naming_a_domain_is_refused(self):
        for host in NAMED:
            with self.subTest(host=host):
                self.assertEqual(["url-credentials"], redact.find(dsn("app", "app", host)))


class TestTheGateWritesTheLiveLines(RepoCase):
    def written(self, name: str, content: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / name), "content": content}})

    def test_both_files_are_written_and_with_a_password_both_are_refused(self):
        self.claim_a_task("s1")
        files = {
            "app/settings.py": lambda pw: f'URL = f"{dsn("app", pw, "{PGHOST}")}"\n',
            "infra/up.sh": lambda pw: f'DATABASE_URL="{dsn("app", pw, "${DB_HOST:-db}")}"\n',
        }
        for name, content in files.items():
            with self.subTest(name=name):
                proc = self.written(name, content("app"))
                self.assertNotIn("credential", self.hook_reason(proc), proc.stdout)
                self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)
                refused = self.written(name, content(PASSWORD))
                self.assertEqual("deny", self.hook_decision(refused), refused.stdout)
                self.assertIn("url-credentials", self.hook_reason(refused))


if __name__ == "__main__":
    unittest.main()
