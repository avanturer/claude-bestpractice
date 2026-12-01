"""A crash already filed is a `+1` on its issue, not a second issue (card 0107, B5).

Each machine keeps its own store of reports, so one crash seen on three machines, or on one after a
reinstall, was filed three times. The issue body carries the crash's signature
(`defects.signature`), and `claude-bp-report send` looks for an open issue with it before filing.
A refusal a session reported is filed as before: two sessions' words are two reports.
"""

from __future__ import annotations

import os
import subprocess
from unittest import mock

from helpers import stub_program
from test_defects_seen_on_this_version import SeenOnVersionsCase

from claude_bestpractice import __version__, defects

FOUND = "https://github.invalid/issues/7"


class SendCase(SeenOnVersionsCase):
    def setUp(self) -> None:
        super().setUp()
        # The same `gh`, which also answers `issue list` with `$FAKE_FOUND` as JSON.
        stub_program(self.stubs, "gh",
            "#!/bin/sh\n"
            f"echo \"$*\" >> '{self.calls.as_posix()}'\n"
            'case "$1 $2" in\n'
            f'  "release view") echo "v{__version__}";;\n'
            '  "issue list") [ "$FAKE_FOUND" = fail ] && echo "HTTP 502" >&2 && exit 1; [ -n "$FAKE_FOUND" ] && echo "[{\\"url\\": \\"$FAKE_FOUND\\"}]" || echo "[]";;\n'
            f"  \"issue create\") cat > '{self.body_sent.as_posix()}'; echo https://github.invalid/issues/9;;\n"
            "esac\n"
        )
        self.found("")

    def found(self, url: str) -> None:
        # A HOME of its own: another file's test puts a newer copy in the shared one's plugin
        # cache for a moment, and a send then holds everything back.
        home = self.tmp / "home"
        home.mkdir(exist_ok=True)
        patched = mock.patch.dict(os.environ, {"FAKE_FOUND": url, "HOME": str(home)})
        patched.start()
        self.addCleanup(patched.stop)

    def crashed(self) -> dict:
        try:
            raise KeyError("artifact_globs")
        except KeyError as exc:
            with mock.patch.object(defects, "mode", return_value="ask"):
                defects.record(self.ctx(), "pre-tool", exc)
        return defects.unsent(self.ctx())[0]

    def send(self) -> subprocess.CompletedProcess:
        return self.report("send")

    def gh_calls(self, verb: str) -> list[str]:
        lines = self.calls.read_text().splitlines() if self.calls.exists() else []
        return [line for line in lines if line.startswith(verb)]


class TestACrashFiledBeforeIsAPlusOne(SendCase):
    def test_the_body_carries_the_signature(self):
        report = self.crashed()
        self.assertIn(f"signature {report['signature']}", defects.body(report))

    def test_an_open_issue_with_its_signature_gets_a_plus_one(self):
        report = self.crashed()
        self.found(FOUND)
        proc = self.send()
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([], self.gh_calls("issue create"))
        searched = self.gh_calls("issue list")
        self.assertEqual(1, len(searched))
        self.assertIn(f"{report['signature']} in:body", searched[0])
        commented = self.gh_calls("issue comment")
        self.assertEqual(1, len(commented))
        self.assertIn(FOUND, commented[0])
        self.assertIn(f"+1, version {__version__}", commented[0])
        self.assertEqual([], defects.unsent(self.ctx()))

    def test_with_no_issue_open_it_is_filed_with_its_signature(self):
        report = self.crashed()
        proc = self.send()
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(1, len(self.gh_calls("issue create")))
        self.assertEqual([], self.gh_calls("issue comment"))
        self.assertIn(report["signature"], self.body_sent.read_text())


class TestASearchThatFailsFilesANewIssue(SendCase):
    def test_a_failed_search_is_no_issue_found(self):
        """Better a second issue than a crash left unfiled because the search did not answer."""
        self.crashed()
        self.found("fail")
        proc = self.send()
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(1, len(self.gh_calls("issue list")))
        self.assertEqual(1, len(self.gh_calls("issue create")))
        self.assertEqual([], self.gh_calls("issue comment"))
        self.assertEqual([], defects.unsent(self.ctx()))


class TestARefusalIsFiledAsBefore(SendCase):
    def test_a_reported_refusal_is_never_searched_for(self):
        recorded, said = defects.observed(self.ctx(), "the merge gate refused a merge it was told",
                                          "pre-tool")
        self.assertTrue(recorded, said)
        self.found(FOUND)
        proc = self.send()
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([], self.gh_calls("issue list"))
        self.assertEqual(1, len(self.gh_calls("issue create")))
