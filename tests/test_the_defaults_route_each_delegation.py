"""The founder's defaults route each delegation where the 04.12 audits found it went wrong (card 0137).

A competitor survey went to web-researcher, which has no shell to read code with `gh`, and the
line called general-purpose Opus when the line below it runs it on Sonnet. Two agents fired ~40
and ~80 `gh` searches through Promise.all into HTTP 403. An agent told to run `make demo` left
its files in the founder's tree. The main session said it read everything when 37% of the docs
were read by nobody. A push and `gh pr create` chained in a `.then` never ran. A reviewer named a
commit sha where the merge gate wanted the diff id, and no command printed that id.
"""

from __future__ import annotations

import unittest

from helpers import REPO_ROOT

SKILL = REPO_ROOT / "plugin" / "skills" / "founder-defaults" / "SKILL.md"


def paragraphs() -> list[str]:
    """Each bullet or paragraph of the skill as one line, so a test reads a rule whole."""
    found: list[str] = []
    for line in SKILL.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            found.append("")
        elif stripped.startswith(("- ", "#", "1.", "2.", "3.")) or not found or not found[-1]:
            found.append(stripped)
        else:
            found[-1] += " " + stripped
    return [p for p in found if p]


def the_one(*words: str) -> str:
    hits = [p for p in paragraphs() if all(w in p for w in words)]
    if len(hits) != 1:
        raise AssertionError(f"{len(hits)} paragraphs carry {words}: {hits}")
    return hits[0]


class TestTheDefaultsRouteEachDelegation(unittest.TestCase):
    def test_web_researcher_is_not_sent_to_read_code_and_general_purpose_is_not_called_opus(self):
        researcher = the_one("vibecode-bestway:web-researcher")
        self.assertNotIn("on Opus", researcher)
        self.assertNotIn("competitor survey", researcher)
        self.assertIn("`gh`", researcher)
        self.assertIn("general-purpose", researcher)

    def test_github_is_searched_by_one_agent_one_call_at_a_time(self):
        rule = the_one("gh search")
        for said in ("one agent", "promise.all", "403"):
            self.assertIn(said, rule.lower())

    def test_an_agent_that_runs_the_app_runs_in_its_own_tree(self):
        rule = the_one('isolation: "worktree"')
        self.assertIn("make demo", rule)

    def test_a_summary_names_what_nobody_read(self):
        self.assertIn("read everything", the_one("nobody read"))

    def test_a_push_and_its_pull_request_are_awaited_in_the_script(self):
        rule = the_one("gh pr create")
        self.assertIn("awaited", rule)
        self.assertIn(".then", rule)

    def test_the_reviewer_line_names_the_command_that_prints_the_diff_id(self):
        rule = the_one("vibecode-bestway:independent-reviewer` (Opus")
        self.assertIn("vbw diff-id", rule)
        self.assertIn("commit sha", rule)

    def test_the_lead_can_recover_evidence_without_repeating_the_owners_work(self):
        handoff = the_one("Who writes what")
        self.assertRegex(handoff, r"logs local[^.]*\. [^.]*excerpts")
        review = the_one("vibecode-bestway:independent-reviewer` (Opus")
        self.assertRegex(review, r"fresh [^.]*delta[^.]*callers[^.]*tests[^.]*findings")
        self.assertRegex(review, r"whole diff[^.]*unverified")


if __name__ == "__main__":
    unittest.main()
