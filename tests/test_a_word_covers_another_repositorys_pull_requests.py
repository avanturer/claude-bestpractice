"""Card 0207: one `+merge` covers each pull request of another repository it names.

A dialog named https://github.com/avanturer/fuddy/pull/1355 and /1356 and was answered `+merge`.
`gh pr merge 1355 -R avanturer/fuddy` merged on the one merge a word naming nothing allows, and
1356 was refused, naming this clone's #408, #409, #412 and #463: nothing kept another
repository's pull requests, so the word could not name them, and the refusal listed this clone's.
"""

from __future__ import annotations

from helpers import git
from test_the_word_picked_in_a_dialog import DialogCase, question

from claude_bestpractice import pullrequest

LINK = "https://github.com/other/x/pull/{}"


class AnotherRepositoryCase(DialogCase):
    """This chat has its own #48 open, as the incident's chat had #408 and others."""

    def say(self, prompt: str) -> None:
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": prompt})

    def stop(self, message: str) -> None:
        self.gate("evidence-gate", {"session_id": "s1", "hook_event_name": "Stop",
                                    "stop_hook_active": False, "last_assistant_message": message})

    def theirs(self, number: int, command: str = ""):
        return self.ran("Bash", {"command": command or f"gh pr merge {number} --squash -R other/x"})

    def merged_there(self, number: int, command: str = "") -> None:
        proc = self.theirs(number, command)
        self.assertNotEqual("deny", self.decision(proc), self.reason(proc))

    def refused_there(self, number: int, command: str = "") -> str:
        proc = self.theirs(number, command)
        self.assertEqual("deny", self.decision(proc))
        return self.reason(proc)

    def clone(self) -> str:
        """Another clone on this machine, of another repository."""
        there = self.tmp / "elsewhere"
        there.mkdir()
        git(["init", "-q", "-b", "main"], there)
        git(["remote", "add", "origin", "https://github.com/other/x.git"], there)
        return str(there)


class TestTheWordNamesAnotherRepositorysPullRequests(AnotherRepositoryCase):
    def test_the_incident_a_dialog_naming_two_links(self):
        asked = f"Merge {LINK.format(1355)} and {LINK.format(1356)}?"
        self.answered({asked: "+merge"}, question(asked, "+merge", "Not yet"))
        self.merged_there(1355)
        self.merged_there(1356)
        self.refused_there(1355)
        self.merged()

    def test_each_one_the_message_links_merges_once(self):
        """The incident: two links in the message the founder answered."""
        self.say("что с PR в other/x?")
        self.stop(f"Ready: {LINK.format(1355)} and {LINK.format(1356)}.")
        self.accept()
        self.merged_there(1355)
        self.merged_there(1356)
        self.refused_there(1355)
        self.refused_there(1357)

    def test_one_looked_at_with_gh_or_the_tool_is_named(self):
        self.say("что висит у соседей?")
        self.ran("Bash", {"command": "gh pr view 1356 -R other/x"})
        self.ran("mcp__github__pull_request_read",
                 {"method": "get", "owner": "other", "repo": "x", "pullNumber": 1355})
        self.accept()
        self.assertNotEqual(pullrequest.POOLED, pullrequest.acceptance(self.ctx(), None, 1356),
                            "this repository's #1356 is not theirs")
        self.merged_there(1355)
        self.merged_there(1356, "gh pr merge https://github.com/other/x/pull/1356 --squash")

    def test_a_merge_refused_names_only_that_one_and_the_next_word_covers_it(self):
        self.say("что с 941?")
        self.tool("Bash", {"command": "gh pr view 941"})
        self.accept()
        why = self.refused_there(1356)
        self.assertIn("other/x#1356", why)
        self.assertNotIn("#941", why)
        self.accept()
        self.merged_there(1356)

    def test_a_reference_in_prose_names_nothing(self):
        """Another repository's `#n` may be an issue, and nothing here records its pull requests."""
        self.say("что там?")
        self.stop(f"other/x#1140 is the issue; {LINK.format(1141)} fixes it.")
        self.accept()
        self.refused_there(1140)
        self.merged_there(1141)

    def test_what_was_shown_before_the_message_before_is_not(self):
        self.say("а 1355?")
        self.ran("Bash", {"command": "gh pr view 1355 -R other/x"})
        self.say("а 1356?")
        self.ran("Bash", {"command": "gh pr view 1356 -R other/x"})
        self.accept()
        self.refused_there(1355)
        self.merged_there(1356)

    def test_a_merge_run_in_another_clone_is_that_repositorys(self):
        """`cd <its clone> && gh pr merge 48` merges the other repository's #48, and this clone's
        #48 was judged, covered and settled as merged in its place."""
        there = self.clone()
        self.say("и их 48?")
        self.ran("Bash", {"command": f"cd {there} && gh pr view {self.PR_NUMBER}"})
        self.accept()
        theirs = f"cd {there} && gh pr merge {self.PR_NUMBER} --squash"
        self.merged_there(self.PR_NUMBER, theirs)
        self.assertEqual(pullrequest.OPEN,
                         pullrequest.named_by(self.ctx(), self.PR_NUMBER)["state"])
        self.refused_there(self.PR_NUMBER, theirs)
        self.merged()
