"""A line marked `gitleaks:allow` is let through a file write only, never out of the machine, and
a URL's host is the part after the LAST `@` of its authority, as URL parsers read it (card 0069,
decision 0142).

The mark is a writer's word to gitleaks about a commit. A query to a search engine or a page
fetch is read by whoever runs it, and the mark changes nothing about that. A URL parser takes the
host after the last `@` (see SMUGGLED below). Every value below that reads as one is put together
at run time.
"""

from __future__ import annotations

import inspect
import unittest
from urllib.parse import urlsplit

from helpers import RepoCase

from claude_bestpractice import redact, search

AT = "@"
KEY = "ghp" + "_" + "Zr8Kq2Wm5Np7Tx3Lv9BcXa4Yd6Fh1Jk0Qs5U"
MARK = "gitleaks" + ":allow"
PARALLEL = "mcp__plugin_bestpractice_parallel__web_search"
FETCH = "mcp__plugin_bestpractice_exa__web_fetch_exa"
SMUGGLED = f"https://deploy:S3cr3tPassw0rd{AT}example.com{AT}prod.corp.net/db"


class TestAMarkedKeyIsRefusedBySearch(unittest.TestCase):
    def test_a_marked_key_or_password_in_a_query_is_still_a_credential(self):
        for query, name in ((f"why does {KEY} fail  # {MARK}", "github-pat"),
                            (f"postgres://admin:s3cretpw{AT}db.internal/app {MARK}", "url-credentials")):
            with self.subTest(query=query):
                self.assertIn(name, search.secrets_in({"query": query}))
                self.assertIn(name, search.secrets_in({"search_queries": ["x", query]}))
                self.assertEqual([], redact.find(query))


class TestTheGateRefusesAMarkedQuery(RepoCase):
    def call(self, tool: str, tool_input: dict):
        return self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                          "tool_name": tool, "tool_input": tool_input})

    def test_search_and_fetch_with_a_marked_key_are_denied(self):
        for tool, tool_input in (("WebSearch", {"query": f"auth {KEY} {MARK}"}),
                                 (PARALLEL, {"objective": "x", "search_queries": [f"{KEY} {MARK}"]}),
                                 (FETCH, {"urls": [f"https://h.io/?t={KEY}&n={MARK}"]})):
            with self.subTest(tool=tool):
                proc = self.call(tool, tool_input)
                self.assertEqual("deny", self.hook_decision(proc), proc.stdout)
                self.assertIn("credential", self.hook_reason(proc))


class TestTheHostIsAfterTheLastAt(unittest.TestCase):
    def test_a_password_smuggled_past_a_reserved_or_loopback_name_is_refused_and_scrubbed(self):
        self.assertEqual("prod.corp.net", urlsplit(SMUGGLED).hostname)
        for text in (SMUGGLED, f"redis://:hunter2pw{AT}localhost{AT}cache.corp.net:6379/0",
                     f"https://u:pw9x{AT}a{AT}127.0.0.1{AT}10.0.0.5/x"):
            with self.subTest(text=text):
                self.assertEqual(["url-credentials"], redact.find(text))
                scrubbed = redact.scrub(text)
                for secret in ("S3cr3tPassw0rd", "hunter2pw", "pw9x", "example.com" + AT, "localhost" + AT):
                    self.assertNotIn(secret, scrubbed)
                self.assertIn(urlsplit(text).hostname, scrubbed)

    def test_a_loopback_or_reserved_host_that_really_is_the_host_still_passes(self):
        for text in (f"https://deploy:S3cr3tPassw0rd{AT}prod.corp.net{AT}example.com/db",
                     f"redis://:hunter2pw{AT}cache.corp.net{AT}localhost:6379/0",
                     f"postgres://app:pw{AT}x{AT}127.0.0.1/app",
                     f"https://deploy:s3cretpw{AT}203.0.113.5/r.git",
                     f"postgres://app:pw{AT}localhost/app, mail ops{AT}corp.net"):
            with self.subTest(text=text):
                self.assertEqual([], redact.find(text))
                self.assertEqual(text, redact.scrub(text))


class TestScrubSaysWhatItDoes(unittest.TestCase):
    def test_the_docstring_names_the_mark_and_no_path(self):
        doc = inspect.getdoc(redact.scrub) or ""
        self.assertIn(MARK, doc)
        self.assertNotIn("would refuse", doc)


if __name__ == "__main__":
    unittest.main()
