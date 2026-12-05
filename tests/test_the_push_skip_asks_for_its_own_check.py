"""Card 0159: the push's skip asks for the push's own check, on the tree that check ran on.

Found by card 0156's planner. `evidence.green_covers_tree` compared trees and never commands, so a
green of another command on the pushed tree, the Stop gate's `pytest` or a `make test`, let the
pre-push hook skip its `make check`: in fuddy that skips the mobile checks and the secrets scan.
And the hook's own `record-green` stamped the tree read after its run, so a commit that landed
while the check ran was recorded green unchecked; `claude-bp-ci run` already stamps the tree read
as its run began (`ran_on`).
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest

from helpers import RepoCase, git
from test_a_run_before_the_push_spares_its_rerun import CLI, PushCheckCase


class PushCase(PushCheckCase):
    """`PushCheckCase`, pushing any ref: a second push of one tree goes to a new branch."""

    def push(self, ref: str = "main") -> subprocess.CompletedProcess:
        return subprocess.run(["git", "push", "origin", ref], capture_output=True, text=True,
                              cwd=str(self.repo), timeout=180)


class TestAGreenOfAnotherCommandSparesNoPush(PushCase):
    def test_the_stop_gates_pytest_green_does_not_skip_make_check(self):
        """The fuddy case: a Stop's pytest passed on the very tree the push carries."""
        from claude_bestpractice import evidence

        self.makefile("check:\n" + self.counts("check"))
        evidence.record_green(self.ctx(), ["pytest"])
        self.assertTrue(evidence.green_covers_tree(self.ctx()),
                        "precondition: a green of this gate on exactly this tree")
        pushed = self.push()
        self.assertEqual(0, pushed.returncode, pushed.stdout + pushed.stderr)
        self.assertEqual(["check"], self.counted(),
                         "the push skipped make check over a green of pytest")

    def test_a_make_test_green_does_not_skip_make_check(self):
        from claude_bestpractice import evidence

        self.makefile("test:\n" + self.counts("test") + "check:\n" + self.counts("check"))
        evidence.record_green(self.ctx(), ["make", "test"])
        self.assertNotEqual(0, self.cli("green-covers-tree").returncode,
                            "a make test green covered the tree for make check")
        self.push()
        self.assertEqual(["check"], self.counted())

    def test_a_make_check_green_does_not_skip_check_fast(self):
        """The hook runs `check-fast` where the Makefile names it (#383)."""
        from claude_bestpractice import evidence

        self.makefile("check:\n" + self.counts("check") + "check-fast:\n" + self.counts("fast"))
        evidence.record_green(self.ctx(), ["make", "check"])
        self.push()
        self.assertEqual(["fast"], self.counted())

    def test_a_green_of_the_push_check_still_spares_it(self):
        """What the skip is for stays: the same command, the same tree."""
        from claude_bestpractice import evidence

        self.makefile("check:\n" + self.counts("check"))
        evidence.record_green(self.ctx(), ["make", "check"])
        self.assertEqual(0, self.cli("green-covers-tree").returncode)
        pushed = self.push()
        self.assertEqual(0, pushed.returncode, pushed.stdout + pushed.stderr)
        self.assertEqual([], self.counted(), "a green of make check on this tree did not spare it")

    def test_a_green_that_names_no_command_spares_no_push(self):
        """A record without a command cannot say it was the push's check. `last_green` already
        reads one as no green at all, so no record written before this card spares a push
        through it; this holds that line."""
        from claude_bestpractice import evidence

        self.makefile("check:\n" + self.counts("check"))
        evidence.record_green(self.ctx(), ["make", "check"])
        path = evidence._green_path(self.ctx())
        record = json.loads(path.read_text())
        record.pop("command")
        path.write_text(json.dumps(record))
        self.assertNotEqual(0, self.cli("green-covers-tree").returncode)
        self.push()
        self.assertEqual(["check"], self.counted())


class TestTheCoverAsksForACommand(RepoCase):
    def test_a_named_command_must_be_the_one_that_passed(self):
        from claude_bestpractice import evidence

        self.write("src/app.py", "x = 1\n")
        self.commit("the app")
        evidence.record_green(self.ctx(), ["pytest"])
        self.assertFalse(evidence.green_covers_tree(self.ctx(), command=["make", "check"]))
        self.assertTrue(evidence.green_covers_tree(self.ctx(), command=["pytest"]))

    def test_no_command_to_run_is_covered_by_nothing(self):
        """The hook would run nothing here, so a green of anything else stands in for nothing."""
        from claude_bestpractice import evidence

        self.write("src/app.py", "x = 1\n")
        self.commit("the app")
        evidence.record_green(self.ctx(), ["pytest"])
        self.assertFalse(evidence.green_covers_tree(self.ctx(), command=[]))


class TestTheHooksGreenIsOfTheTreeItRanOn(PushCase):
    def test_a_commit_landing_during_the_hooks_check_is_not_recorded_green(self):
        from claude_bestpractice import evidence

        self.makefile("check:\n" + self.counts("check")
                      + "\t@echo moved >> moved.txt && git add moved.txt && git commit -qm moved\n")
        pushed = self.push()
        self.assertEqual(0, pushed.returncode, pushed.stdout + pushed.stderr)
        self.assertEqual(["check"], self.counted())
        self.assertEqual("moved", git(["log", "-1", "--format=%s"], self.repo).strip(),
                         "precondition: a commit landed while the check ran")
        self.assertEqual("", (evidence.last_green(self.ctx()) or {}).get("tree"),
                         "the hook stamped its green with a tree it never ran on")
        self.assertNotEqual(0, self.cli("green-covers-tree").returncode)

    def test_a_tree_that_stood_still_is_spared_its_next_push(self):
        from claude_bestpractice import evidence

        self.makefile("check:\n" + self.counts("check"))
        self.assertEqual(0, self.push().returncode)
        self.assertEqual(evidence.tree_hash(self.ctx()),
                         (evidence.last_green(self.ctx()) or {}).get("tree"))
        again = self.push("main:refs/heads/again")
        self.assertEqual(0, again.returncode, again.stdout + again.stderr)
        self.assertEqual(["check"], self.counted(), "the same tree ran its check twice")

    def test_the_baked_test_command_is_recorded_as_the_command_it_is(self):
        """The baked tier hands `record-green` the command shell-quoted. Split on spaces, a
        quoted argument came apart and the green named a command nobody runs."""
        from claude_bestpractice import evidence

        script = f"open({str(self.count)!r}, 'a').write('suite\\n')"
        self.configure(test_command=[sys.executable, "-c", script])
        self.commit("the founder's test command")
        self.assertEqual(0, self.cli("local").returncode)
        self.assertEqual(0, self.push().returncode)
        self.assertEqual([sys.executable, "-c", script],
                         (evidence.last_green(self.ctx()) or {}).get("command"))
        self.assertEqual(0, self.push("main:refs/heads/again").returncode)
        self.assertEqual(["suite"], self.counted())

    def test_a_recorder_that_names_no_start_stamps_no_tree(self):
        """A hook body from before this card calls `record-green` without the tree it began on;
        its stamp would be the one read after its run."""
        from claude_bestpractice import evidence

        self.write("src/app.py", "x = 1\n")
        self.commit("the app")
        recorded = self.cli("record-green", "make check")
        self.assertEqual(0, recorded.returncode, recorded.stdout + recorded.stderr)
        self.assertEqual("", (evidence.last_green(self.ctx()) or {}).get("tree"))


class TestAFlagsValueHidesNoVerb(RepoCase):
    """`--ran-on` takes a value, and the first word after the program that is not a flag was
    read as the verb: `claude-bp-ci --ran-on H record-green` read as `H`, so a session forged
    the green that lets the push skip its check, and `--ran-on x off` passed the founder's
    switch (decision 0006)."""

    def bash(self, command: str) -> subprocess.CompletedProcess:
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse",
            "tool_name": "Bash", "tool_input": {"command": command},
        })

    def test_the_spaced_form_is_refused(self):
        proc = self.bash(f"{CLI} --ran-on 4b825dc642cb6eb9a060e54bf8d69288fbee4904 "
                         "record-green 'make check'")
        self.assertEqual("deny", self.hook_decision(proc))

    def test_a_value_from_a_substitution_is_refused(self):
        proc = self.bash(f"{CLI} --ran-on $(git rev-parse HEAD^{{tree}}) record-green 'make check'")
        self.assertEqual("deny", self.hook_decision(proc))

    def test_the_founders_switch_behind_a_flag_is_refused(self):
        proc = self.bash(f"{CLI} --ran-on x off")
        self.assertEqual("deny", self.hook_decision(proc))
        self.assertIn("`pre_push off`", self.hook_reason(proc))

    def test_a_command_inside_a_substitution_or_a_subshell_is_read_as_one(self):
        from claude_bestpractice import ci

        for line, verb in (("claude-bp-ci --ran-on $(pwd) off", "off"),
                           ("claude-bp-ci --ran-on `pwd` record-run x", "record-run"),
                           ("(cd /tmp && claude-bp-ci --ran-on H record-green x)", "record-green")):
            with self.subTest(line=line):
                self.assertIn(verb, ci.verbs_run(line))

    def test_looking_with_a_flag_is_still_allowed(self):
        self.assertEqual("allow", self.hook_decision(self.bash(f"{CLI} --ran-on x status")))
        self.assertEqual("allow", self.hook_decision(self.bash(f"{CLI} github --off")))


class TestTheRecorderIsStillTheHooksAlone(unittest.TestCase):
    def test_a_quoted_flag_before_the_verb_hides_no_record_green(self):
        """The hook spells it `claude-bp-ci "--ran-on=…" record-green`, flags first for argparse
        before 3.12. A line the tokeniser declines is read from its text, and a quoted flag there
        hid the verb a session may not call."""
        from claude_bestpractice import ci

        line = 'claude-bp-ci "--ran-on=$x" record-green "make check" && echo $('
        self.assertIn("record-green", ci.verbs_run(line))


if __name__ == "__main__":
    unittest.main()
