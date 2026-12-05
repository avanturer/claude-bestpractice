"""Card 0213: the url-credentials refusal offers the `gitleaks:allow` mark for an example in docs or
a CHANGELOG, as well as for a test, and says how a Markdown line carries it.

Live incident: a CHANGELOG entry describing a DSN example was refused, and the refusal offered the
mark for a test alone, as a `#` comment, which Markdown would print. The mark already lets any
line through (`redact._refused`); only the refusal's words were short of it.
"""

from __future__ import annotations

from helpers import RepoCase

MARK = "gitleaks" + ":allow"
# A DSN as a CHANGELOG would show one, the address one RFC 5737 keeps for examples.
DSN_EXAMPLE = "- A DSN such as `postgres://app:" + "s3cretpw" + "@203.0.113.7/shop` is now read whole."


class TestADocsExampleIsWrittenByItsMark(RepoCase):
    def write_it(self, name: str, content: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / name), "content": content}})

    def test_the_refusal_offers_the_mark_for_docs_and_a_changelog_in_markdown(self):
        self.claim_a_task("s1")
        refused = self.hook_reason(self.write_it("CHANGELOG.md", DSN_EXAMPLE + "\n"))
        self.assertIn("credential", refused)
        self.assertIn("CHANGELOG", refused)
        self.assertIn("docs", refused)
        self.assertIn("<!-- " + MARK + " -->", refused)

    def test_a_changelog_line_marked_in_an_html_comment_is_written(self):
        self.claim_a_task("s1")
        proc = self.write_it("CHANGELOG.md", DSN_EXAMPLE + " <!-- " + MARK + " -->\n")
        self.assertNotIn("credential", self.hook_reason(proc), proc.stdout)


if __name__ == "__main__":
    import unittest

    unittest.main()
