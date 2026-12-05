"""A DSN whose whole host is one shell variable and whose password is its user's own name is no
credential (card 0182, #507).

Refused live on fuddy, 2.30.0: a CI smoke script built the DSN of a throwaway Postgres container
on a private docker network, the user `fuddy`, its password `fuddy`, the host `$db`, set three
lines above to the container's name. The same default to a compose service named `db` passes
(#75, `redact._COMPOSE_DEFAULTS`); the shell variable holding such a name did not, and the only
way through the gate was a `gitleaks:allow` mark on a line that holds no key. What lets it through
is the pair: a password that is not the user's name, or a host a reader can name, is refused as
before. Every URL below is put together at run time, so no line of this file reads as one.
"""

from __future__ import annotations

import unittest

from helpers import RepoCase

from claude_bestpractice import redact

AT = "@"
WORDS = "Zq8vLx2p"  # a password that is not its user's name
# One shell variable, the whole host, in each way a shell script spells it.
VARIABLES = ("$db", "${db}", "$DB_HOST", "${PGHOST}")
# Hosts a reader can name: a domain, an address, a variable inside a domain, a variable whose
# fallback is a domain.
NAMED = ("db.internal", "10.0.0.7", "$region.db.acme.io", "db-$env.acme.io", "${DB_HOST:-db.acme.io}")


def dsn(user: str, password: str, host: str, scheme: str = "postgresql") -> str:
    return f"{scheme}://{user}:{password}{AT}{host}:5432/fuddy"


def smoke_script(password: str) -> str:
    """The lines of fuddy's `infra/scripts/ci_smoke.sh` around the refused one, line 24 there."""
    return ("#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            'run="fuddy-smoke-$$"\n'
            'db="$run-db"\n'
            f'dsn="{dsn("fuddy", password, "$db")}"\n'
            'env=(-e ENVIRONMENT=production -e "DATABASE_URL=$dsn")\n'
            'docker run -d --rm --name "$db" -e POSTGRES_USER=fuddy postgres:16\n')


class TestTheLiveLine(unittest.TestCase):
    LINE = f'dsn="{dsn("fuddy", "fuddy", "$db")}"'

    def test_it_is_not_refused_named_or_scrubbed(self):
        self.assertEqual([], redact.find(self.LINE))
        self.assertEqual([], redact.find(self.LINE, "infra/scripts/ci_smoke.sh"))
        self.assertEqual([], redact.locate(self.LINE))
        self.assertEqual(self.LINE, redact.scrub(self.LINE))


class TestOneShellVariableAsTheHost(unittest.TestCase):
    def test_the_users_own_name_passes_and_any_other_password_is_refused(self):
        for host in VARIABLES:
            for scheme, user in (("postgresql", "fuddy"), ("postgres", "postgres"), ("mysql", "app")):
                with self.subTest(host=host, scheme=scheme, user=user):
                    placeholder = dsn(user, user, host, scheme)
                    self.assertEqual([], redact.find(placeholder))
                    self.assertEqual(placeholder, redact.scrub(placeholder))
                    real = dsn(user, WORDS, host, scheme)
                    self.assertEqual(["url-credentials"], redact.find(real))
                    self.assertNotIn(WORDS, redact.scrub(real))


class TestAHostAReaderCanNameIsStillJudged(unittest.TestCase):
    """The variable is what lets the placeholder through: written out, the host is judged as
    before, and the user's own name as its password is refused there."""

    def test_the_variable_lets_it_through_and_a_host_written_out_does_not(self):
        self.assertEqual([], redact.find(dsn("fuddy", "fuddy", "$db")))
        for host in NAMED:
            with self.subTest(host=host):
                self.assertEqual(["url-credentials"], redact.find(dsn("fuddy", "fuddy", host)))


class TestTheGateWritesTheSmokeScript(RepoCase):
    def written(self, content: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "infra" / "scripts" / "ci_smoke.sh"),
                           "content": content}})

    def test_the_script_is_written_and_the_same_script_with_a_password_is_refused(self):
        self.claim_a_task("s1")
        proc = self.written(smoke_script("fuddy"))
        self.assertNotIn("credential", self.hook_reason(proc), proc.stdout)
        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)
        refused = self.written(smoke_script(WORDS))
        self.assertEqual("deny", self.hook_decision(refused), refused.stdout)
        self.assertIn("url-credentials", self.hook_reason(refused))


if __name__ == "__main__":
    unittest.main()
