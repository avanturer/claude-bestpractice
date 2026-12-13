"""A line marked `gitleaks:allow` is let through a file write only, never out of the machine
(#458, card 0069, decision 0142).

The mark is a writer's word to gitleaks about a commit: `make ci` and the write gate honour it,
`scrub` does not, since what the plugin keeps is no commit a person chose to make. A query to a
search engine or a page fetch is read by whoever runs it, and the mark changes nothing about that.
Every value below that reads as one is put together at run time.
"""

from __future__ import annotations

import inspect
import unittest

from helpers import RepoCase

from vibecode_bestway import redact, search

AT = "@"
KEY = "ghp" + "_" + "Zr8Kq2Wm5Np7Tx3Lv9BcXa4Yd6Fh1Jk0Qs5U"
MARK = "gitleaks" + ":allow"
PARALLEL = "mcp__plugin_vibecode-bestway_parallel__web_search"
FETCH = "mcp__plugin_vibecode-bestway_exa__web_fetch_exa"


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


class TestAMarkedLineIsNotRefused(unittest.TestCase):
    DSN = f"postgres://admin:s3cretpw{AT}db.internal/app"

    def test_the_mark_lets_its_line_through_find_and_locate_but_not_scrub(self):
        for line, secret in ((f'DSN = "{self.DSN}"  # {MARK}', "s3cretpw"),
                             (f'token = "{KEY}"  // {MARK}', KEY)):
            with self.subTest(line=line):
                self.assertEqual([], redact.find(line))
                self.assertEqual([], redact.find(line, "tests/test_feed.py"))
                self.assertEqual([], redact.locate(line))
                self.assertNotIn(secret, redact.scrub(line))

    def test_the_mark_holds_its_own_line_only(self):
        text = f'A = "{KEY}"  # {MARK}\nB = "{KEY}"\n'
        self.assertEqual(["github-pat"], redact.find(text))
        self.assertEqual([("github-pat", 2)], [(name, number) for name, number, _ in redact.locate(text)])


class TestTheGateWritesAMarkedLine(RepoCase):
    def written(self, relpath: str, content: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / relpath), "content": content}})

    def test_a_marked_line_is_written_and_the_same_line_unmarked_refused(self):
        self.claim_a_task("s1")
        for content in (f'FEED = "https://alice:wonderland{AT}10.0.0.7/sub/feed"  # {MARK}\n',
                        f'TOKEN = "{KEY}"  # {MARK}\n'):
            with self.subTest(content=content):
                proc = self.written("tests/test_feed.py", content)
                self.assertNotIn("credential", self.hook_reason(proc), proc.stdout)
        for content, name in ((f'FEED = "https://alice:wonderland{AT}10.0.0.7/sub/feed"\n', "url-credentials"),
                              (f'TOKEN = "{KEY}"\n', "github-pat")):
            with self.subTest(content=content):
                self.assertIn(name, self.hook_reason(self.written("tests/test_feed.py", content)))


class TestScrubSaysWhatItDoes(unittest.TestCase):
    def test_the_docstring_names_the_mark_and_no_path(self):
        doc = inspect.getdoc(redact.scrub) or ""
        self.assertIn(MARK, doc)
        self.assertNotIn("would refuse", doc)


if __name__ == "__main__":
    unittest.main()
