"""A URL's password to a host reserved for documentation and tests is no credential, and a line
marked `gitleaks:allow` is not refused (#458, decision 0142).

A test was refused for a fixture URL `https://<name>:<word>@<IP><path>` whose IP was one the
RFCs set aside for examples. The hosts no one can reach, by their RFCs: 192.0.2.0/24,
198.51.100.0/24, 203.0.113.0/24 (RFC 5737), 2001:db8::/32 (RFC 3849), example.com, .net, .org and
their names (RFC 2606), and the `.example`, `.test` and `.invalid` domains. A private range is
somebody's network, and stays refused. The marker is gitleaks' own: `make ci` and the write gate
honour it, `scrub` does not, since what the plugin keeps is no commit a person chose to make.
Every value below that reads as one is put together at run time.
"""

from __future__ import annotations

import unittest

from helpers import RepoCase

from claude_bestpractice import redact

AT = "@"
KEY = "ghp" + "_" + "Zr8Kq2Wm5Np7Tx3Lv9BcXa4Yd6Fh1Jk0Qs5U"
MARK = "gitleaks" + ":allow"
RESERVED = ("192.0.2.10", "198.51.100.7", "203.0.113.5", "203.0.113.5:8443", "[2001:db8::1]",
            "[2001:DB8:0:1::5]:443", "example.com", "git.example.com", "api.example.net",
            "EXAMPLE.ORG", "svc.example", "db.test", "host.invalid")
# Private ranges are somebody's network; the rest are hosts a password could open.
STILL_HOSTS = ("10.0.0.5", "172.16.4.2", "192.168.1.10", "100.64.0.1", "192.0.3.10",
               "198.51.101.7", "203.0.114.5", "[2001:db9::1]", "[fd00::1]", "db.internal",
               "git.acme.io", "example.com.attacker.io", "notexample.com", "example.co", "test",
               "example", "corp.testing",
               # The host ends at the first of /?#\ (#466 review): what follows names no host.
               "api.prod.io?callback=www.example.com", "prod.corp.net?x=a.example.com",
               "rabbit.prod.io?vhost=staging.test", "api.prod.io#frag.test",
               "api.prod.io\\.example.com", "api.prod.io?next=app.localhost",
               "x.example.com\\@api.prod.io")


def url(host: str) -> str:
    return f"https://deploy:s3cretpw{AT}{host}/r.git"


class TestAReservedHostOpensNothing(unittest.TestCase):
    def test_a_reserved_host_is_left_as_written_and_any_other_is_still_refused(self):
        for host in RESERVED:
            with self.subTest(host=host):
                self.assertEqual([], redact.find(url(host)))
                self.assertEqual(url(host), redact.scrub(url(host)))
        for host in STILL_HOSTS:
            with self.subTest(host=host):
                self.assertEqual(["url-credentials"], redact.find(url(host)))
                self.assertNotIn("s3cretpw", redact.scrub(url(host)))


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


class TestTheGateWritesThem(RepoCase):
    def written(self, relpath: str, content: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / relpath), "content": content}})

    def test_a_fixture_on_a_reserved_host_and_a_marked_line_are_written_the_rest_refused(self):
        self.claim_a_task("s1")
        for content in (f'FEED = "https://alice:wonderland{AT}203.0.113.7/sub/feed"\n',
                        f'FEED = "https://alice:wonderland{AT}10.0.0.7/sub/feed"  # {MARK}\n',
                        f'TOKEN = "{KEY}"  # {MARK}\n'):
            with self.subTest(content=content):
                proc = self.written("tests/test_feed.py", content)
                self.assertNotIn("credential", self.hook_reason(proc), proc.stdout)
        for content, name in ((f'FEED = "https://alice:wonderland{AT}10.0.0.7/sub/feed"\n', "url-credentials"),
                              (f'TOKEN = "{KEY}"\n', "github-pat")):
            with self.subTest(content=content):
                self.assertIn(name, self.hook_reason(self.written("tests/test_feed.py", content)))


if __name__ == "__main__":
    unittest.main()
