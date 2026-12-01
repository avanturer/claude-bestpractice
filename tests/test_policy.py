"""Who holds the pen on the permission policy.

Two layers answer "may this call proceed unattended" — the classifier from prose in the
founder's settings, this plugin from state it computes — and the only thing joining them
was the founder retyping one half into the other, mid-session, at the moment a prompt had
already interrupted something else. 8,940 bytes of it on one machine (#113).

The tests are split the way the risk is: what may be generated, what may never be, and
that nothing hand-written is touched by either.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import BIN, RepoCase, git

from claude_bestpractice import config, knowledge, policy

HAND_WRITTEN = {
    "permissions": {
        "allow": [
            "Bash(git worktree add:*)",
            "EnterWorktree",
            "Bash(eas build:*)",
        ]
    },
    "autoMode": {
        "allow": ["merging a pull request the agent authored is expected work here"],
        "soft_deny": ["direct push to main"],
        "environment": ["the production ssh key lives in the repository checkout"],
    },
}


class PolicyCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.home = self.tmp / "home"
        (self.home / ".claude").mkdir(parents=True)
        self.settings = self.home / ".claude" / "settings.json"

    def hand_written(self) -> None:
        self.settings.write_text(json.dumps(HAND_WRITTEN), encoding="utf-8")

    def read(self) -> dict:
        return json.loads(self.settings.read_text(encoding="utf-8"))

    def checks(self) -> list:
        return config.load(self.ctx()).test_command


class TestOnlyFactsAreGenerated(PolicyCase):
    def test_every_generated_entry_carries_this_repositorys_marker(self):
        for entry in policy.facts(self.ctx(), ["make", "test"]):
            self.assertTrue(entry.startswith(policy.marker(self.ctx())), entry[:60])

    def test_the_facts_are_about_this_repository(self):
        git(["remote", "add", "origin", "https://github.com/o/r.git"], self.repo)
        joined = " ".join(policy.facts(self.ctx(), ["make", "test"]))
        self.assertIn(self.repo.as_posix(), joined)
        self.assertIn("https://github.com/o/r.git", joined)
        self.assertIn("make test", joined)

    def test_a_fact_is_re_derived_rather_than_remembered(self):
        """The failure this prevents is a live rule stating that a production key lives in
        the checkout, a day after it was moved out and revoked on the server."""
        before = policy.facts(self.ctx(), ["make", "test"])
        git(["remote", "add", "origin", "https://github.com/o/moved.git"], self.repo)
        self.assertNotEqual(before, policy.facts(self.ctx(), ["make", "test"]))

    def test_no_grant_is_ever_written(self):
        """`autoMode.allow` widens what may proceed unattended, and a session that has just
        been interrupted has a direct motive to widen it."""
        self.hand_written()
        policy.apply(self.ctx(), self.checks(), self.home)
        after = self.read()
        self.assertEqual(HAND_WRITTEN["autoMode"]["allow"], after["autoMode"]["allow"])
        self.assertEqual(HAND_WRITTEN["autoMode"]["soft_deny"], after["autoMode"]["soft_deny"])
        self.assertEqual(HAND_WRITTEN["permissions"]["allow"], after["permissions"]["allow"])


class TestOneBlockPerRepository(PolicyCase):
    """A session in a worktree wrote a block about its tree as if it were a repository, telling
    auto mode that sessions work under `<that tree>/.claude/worktrees/`; one clone had twelve."""

    def test_a_session_in_a_worktree_writes_the_repositorys_block(self):
        from claude_bestpractice.gitctx import resolve

        tree = self.add_worktree("feature-tree")
        policy.apply(resolve(tree), self.checks(), self.home)
        written = self.read()["autoMode"]["environment"]
        main = self.repo.resolve().as_posix()
        self.assertTrue(written and all(e.startswith(f"[claude-bestpractice {main}]") for e in written))
        self.assertTrue(any(f"{main}/.claude/worktrees/" in e for e in written))
        self.assertFalse(any(tree.resolve().as_posix() in e for e in written))

    def test_a_block_written_under_a_worktree_is_dropped_and_a_submodules_kept(self):
        tree = self.add_worktree("old-tree")
        module = self.tmp / "vendor-lib"
        module.mkdir()
        (module / ".git").write_text("gitdir: ../.git/modules/vendor-lib\n", encoding="utf-8")
        self.settings.write_text(json.dumps({"autoMode": {"environment": [
            f"[claude-bestpractice {tree.as_posix()}] a fact about a tree",
            f"[claude-bestpractice {module.as_posix()}] a fact about a submodule",
        ]}}), encoding="utf-8")
        self.assertEqual([tree.as_posix()], policy.prune(self.home))
        kept = self.read()["autoMode"]["environment"]
        self.assertEqual([f"[claude-bestpractice {module.as_posix()}] a fact about a submodule"], kept)


class TestNothingHandWrittenIsTouched(PolicyCase):
    def test_the_founders_own_environment_prose_survives_verbatim(self):
        self.hand_written()
        policy.apply(self.ctx(), self.checks(), self.home)
        self.assertIn(
            HAND_WRITTEN["autoMode"]["environment"][0],
            self.read()["autoMode"]["environment"],
        )

    def test_another_repositorys_block_is_left_alone(self):
        """This file governs every repository on the machine while the plugin is installed
        per project, so refreshing one must never drop another's."""
        self.hand_written()
        theirs = "[claude-bestpractice /somewhere/else] their repository is elsewhere"
        current = self.read()
        current["autoMode"]["environment"].append(theirs)
        self.settings.write_text(json.dumps(current), encoding="utf-8")

        policy.apply(self.ctx(), self.checks(), self.home)
        self.assertIn(theirs, self.read()["autoMode"]["environment"])

    def test_keys_this_module_has_never_heard_of_are_carried_through(self):
        self.settings.write_text(json.dumps({"enabledPlugins": {"x": True}}), encoding="utf-8")
        policy.apply(self.ctx(), self.checks(), self.home)
        self.assertEqual({"x": True}, self.read()["enabledPlugins"])

    def test_a_dead_rule_is_named_and_not_removed(self):
        """A rule that is redundant HERE may be why something works in another repository,
        and this module cannot see that one."""
        self.hand_written()
        found = policy.apply(self.ctx(), self.checks(), self.home)
        self.assertTrue(any("git worktree" in entry for entry in found.dead))
        self.assertTrue(any("EnterWorktree" in entry for entry in found.dead))
        self.assertEqual(HAND_WRITTEN["permissions"]["allow"], self.read()["permissions"]["allow"])

    def test_a_rule_the_gate_does_not_answer_is_not_called_dead(self):
        self.hand_written()
        found = policy.delta(self.ctx(), self.checks(), self.home)
        self.assertFalse(any("eas build" in entry for entry in found.dead), found.dead)


class TestItConverges(PolicyCase):
    def test_applying_twice_changes_nothing_the_second_time(self):
        self.hand_written()
        policy.apply(self.ctx(), self.checks(), self.home)
        self.assertTrue(policy.delta(self.ctx(), self.checks(), self.home).in_sync)
        self.assertEqual([], policy.apply(self.ctx(), self.checks(), self.home).add)

    def test_a_fact_that_stopped_being_true_is_dropped_not_stacked(self):
        policy.apply(self.ctx(), ["make", "test"], self.home)
        policy.apply(self.ctx(), ["pytest", "-q"], self.home)
        mine = [e for e in self.read()["autoMode"]["environment"]
                if e.startswith(policy.marker(self.ctx()))]
        self.assertEqual(len(policy.facts(self.ctx(), ["pytest", "-q"])), len(mine))
        self.assertFalse(any("make test" in entry for entry in mine))

    def test_a_missing_settings_file_is_created_rather_than_a_crash(self):
        self.assertFalse(self.settings.exists(), "the fixture proves nothing")
        policy.apply(self.ctx(), self.checks(), self.home)
        self.assertTrue(self.settings.exists())

    def test_an_unreadable_settings_file_is_not_overwritten_blind(self):
        """Whatever is in there, it is the founder's, and half-parsed is not permission.

        This test used to assert `autoMode` was in the file afterwards — which is the file
        having been replaced. A trailing comma left mid-edit cost the founder every
        permission, deny rule, hook and env key in it, on the next session start.
        """
        broken = '{\n  "permissions": {"deny": ["Read(./.env)"]},\n  "env": {"A": "1"},\n}\n'
        for body in ("{ not json", broken, "[]"):
            self.settings.write_text(body, encoding="utf-8")
            found = policy.apply(self.ctx(), self.checks(), self.home)
            self.assertFalse(found.in_sync, "the delta is still worth reporting")
            self.assertTrue(found.unreadable)
            self.assertEqual(body, self.settings.read_text(encoding="utf-8"), body)
            self.assertEqual([], policy.prune(self.home))
            self.assertEqual(body, self.settings.read_text(encoding="utf-8"), body)

    def test_the_board_does_not_claim_a_refresh_it_did_not_write(self):
        """It said "refreshed 4 fact(s)" over a file it had just declined to touch."""
        self.settings.write_text("{ not json", encoding="utf-8")
        changed, standing = policy.refresh(self.ctx(), self.checks(), self.home)
        self.assertEqual("", changed)
        self.assertIn("not valid JSON", standing)

    def test_a_byte_order_mark_is_read_and_carried_through(self):
        """How several Windows editors save UTF-8. The founder's keys survive the write."""
        self.settings.write_bytes(b"\xef\xbb\xbf" + json.dumps(HAND_WRITTEN).encode("utf-8"))
        policy.apply(self.ctx(), self.checks(), self.home)
        written = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertIn("autoMode", written)
        for key in HAND_WRITTEN:
            self.assertIn(key, written)

    def test_the_status_line_is_not_installed_over_a_broken_file(self):
        from claude_bestpractice import limits

        self.settings.write_text("{ not json", encoding="utf-8")
        self.assertEqual((False, ""), limits.install("claude-bp-statusline", self.home))
        self.assertEqual("{ not json", self.settings.read_text(encoding="utf-8"))

    def test_the_board_says_nothing_once_it_is_current(self):
        self.assertNotEqual(("", ""), policy.refresh(self.ctx(), self.checks(), self.home))
        self.assertEqual(("", ""), policy.refresh(self.ctx(), self.checks(), self.home))

    def test_what_it_changed_is_said_once_and_the_founders_dead_rules_never(self):
        """A session start never holds back the first line for room, because no later start
        has it to show (decision 0115). The founder's rules that do nothing are named by
        `claude-bp policy` and at no start: nobody acted on them there (decision 0143)."""
        self.hand_written()
        changed, standing = policy.refresh(self.ctx(), self.checks(), self.home)
        self.assertIn("refreshed", changed)
        self.assertNotIn("permissions.allow", changed + standing)
        self.assertEqual(("", ""), policy.refresh(self.ctx(), self.checks(), self.home))
        self.assertEqual(2, len(policy.delta(self.ctx(), self.checks(), self.home).dead))

    def test_the_refresh_writes_rather_than_asking_for_a_command_to_be_run(self):
        """The command was refused by the classifier it exists to inform, so the founder
        could only reach it by hand-editing the file it exists to stop them editing (#116).
        A hook runs where no classifier stands."""
        self.assertFalse(self.settings.exists())
        said, _standing = policy.refresh(self.ctx(), self.checks(), self.home)
        self.assertIn("refreshed", said)
        self.assertTrue(self.settings.exists())
        mine = [e for e in self.read()["autoMode"]["environment"]
                if e.startswith(policy.marker(self.ctx()))]
        self.assertTrue(mine)


class TestThroughTheCli(PolicyCase):
    def cli(self, *args: str) -> subprocess.CompletedProcess:
        env = {"HOME": str(self.home), "PATH": __import__("os").environ.get("PATH", "")}
        return subprocess.run(
            [sys.executable, str(BIN / "claude-bp"), "policy", *args],
            capture_output=True, text=True, cwd=str(self.repo), timeout=300, env=env,
        )

    def test_showing_writes_nothing(self):
        self.hand_written()
        self.assertEqual(0, self.cli().returncode)
        self.assertEqual(HAND_WRITTEN, self.read())

    def test_applying_writes_and_reports(self):
        self.hand_written()
        proc = self.cli("--apply")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("wrote:", proc.stdout)
        self.assertIn("NO LONGER DO ANYTHING", proc.stdout)
        mine = [e for e in self.read()["autoMode"]["environment"]
                if e.startswith(policy.marker(self.ctx()))]
        self.assertTrue(mine)


class TestAStandingRuleWhoseSubjectIsGone(RepoCase):
    """A rule file has no expiry and no test. One environment rule on a real machine still
    said the production key lived in the checkout, a day after it was moved out and revoked
    on the server — and nothing compared that claim to the world (#113)."""

    def rule(self, text: str) -> None:
        self.write(".claude/rules/security.md", text)

    def test_a_rule_naming_a_path_that_left_is_reported(self):
        self.rule("Always read the production key from ops/prod_key.pem before deploying.\n")
        found = knowledge.stale_rules(self.ctx())
        self.assertEqual(1, len(found), found)
        self.assertIn("ops/prod_key.pem", found[0])

    def test_a_rule_whose_subject_is_still_there_is_not(self):
        self.write("ops/prod_key.pem", "x\n")
        self.rule("Always read the production key from ops/prod_key.pem before deploying.\n")
        self.assertEqual([], knowledge.stale_rules(self.ctx()))

    def test_prose_with_no_subject_to_check_is_left_alone(self):
        """A rule about a concept has nothing to look for, and guessing is how a checker
        starts reporting the founder's own writing back at them."""
        self.rule("Always prefer the smaller change.\nNever guess at intent.\n")
        self.assertEqual([], knowledge.stale_rules(self.ctx()))

    def test_a_line_that_is_not_an_instruction_is_not_judged(self):
        self.rule("The importer used to live in old/importer.py.\n")
        self.assertEqual([], knowledge.stale_rules(self.ctx()))

    def test_two_words_joined_by_a_slash_are_not_a_path(self):
        """«checkpoint save/restore» in a founder's rule was reported on every session start
        as a file that is not here."""
        self.rule("- Every new scraper must have at least: test for parsing response, test for "
                  "checkpoint save/restore\nCI/CD must always pass before release 1.2/1.3.\n"
                  "Never commit package.json/package-lock.json apart.\n")
        self.assertEqual([], knowledge.stale_rules(self.ctx()))

    def test_a_path_under_a_directory_the_tree_has_is_judged_without_an_extension(self):
        self.write("docs/index.md", "x\n")
        self.rule("Always update docs/runbook before a release.\n")
        self.assertIn("docs/runbook", knowledge.stale_rules(self.ctx())[0])

    def test_a_path_that_starts_with_a_dot_is_read_whole(self):
        self.write(".claude/rules/testing.md", "x\n")
        self.rule("Always read .claude/rules/testing.md before writing a test.\n")
        self.assertEqual([], knowledge.stale_rules(self.ctx()))

    def test_a_url_is_not_a_path_in_this_repository(self):
        self.rule("Always open issues at github.com/o/r/issues before starting.\n")
        self.assertEqual([], knowledge.stale_rules(self.ctx()))

    def test_the_status_says_it_and_says_not_to_edit_the_file(self):
        from claude_bestpractice import board

        self.rule("Always read the production key from ops/prod_key.pem before deploying.\n")
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        kept = " ".join(board.housekeeping(self.ctx()))
        self.assertIn("STANDING RULES OUT OF DATE", kept)
        self.assertIn("do not edit their file", kept)

    def test_the_board_is_silent_when_the_rules_match_the_tree(self):
        self.rule("Always prefer the smaller change.\n")
        proc = self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        context = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn("STANDING RULES OUT OF DATE", context)


class TestVerificationNeverWritesToARealPersonsSettings(PolicyCase):
    """One `make check` added 1,052 entries to a real machine's `autoMode.environment`,
    naming 287 directories that no longer existed — 336 KB of prose about temporary
    repositories, read by the classifier on every call in every project (#121).

    Fixed at the cause (every subprocess gets a sandbox HOME, in `tests/conftest.py` and
    in the doctor) and again here, so a call site nobody has written yet cannot repeat it.
    """

    def test_a_fixture_repository_does_not_write_into_a_real_home(self):
        self.assertTrue(policy._would_be_an_accident(self.ctx(), Path("/home/someone")))
        before = policy.read(Path("/home/someone"))
        found = policy.apply(self.ctx(), self.checks(), Path("/home/someone"))
        self.assertEqual(before, policy.read(Path("/home/someone")))
        self.assertTrue(found.add, "the delta is still computed; only the write is refused")

    def test_a_fixture_repository_writing_into_a_sandbox_is_the_doctor_doing_its_job(self):
        self.assertFalse(policy._would_be_an_accident(self.ctx(), self.home))
        policy.apply(self.ctx(), self.checks(), self.home)
        self.assertTrue([e for e in self.read()["autoMode"]["environment"]
                         if e.startswith(policy.marker(self.ctx()))])

    def test_the_sandbox_is_in_place_whichever_runner_is_driving(self):
        """If this fails, every integration test in the suite is writing to whoever ran it.

        It did fail, on the first full run: the sandbox lived in `conftest.py`, and
        `make test` runs unittest, which never loads one — so it worked under pytest while
        the gate that actually decides whether a release ships did not have it."""
        import os
        import tempfile

        self.assertTrue(os.environ["HOME"].startswith(tempfile.gettempdir()), os.environ["HOME"])


class TestABlockForARepositoryThatIsGone(PolicyCase):
    """`--apply` touches only this repository's marker, which is right for two live
    repositories and left no path at all for a dead one — so the founder was hand-editing
    their settings to clean up after the plugin's own test suite (#121)."""

    def written(self, *paths: str) -> None:
        self.settings.write_text(json.dumps({"autoMode": {"environment": [
            "a rule the founder wrote",
            *[f"[claude-bestpractice {p}] a fact about it" for p in paths],
        ]}}), encoding="utf-8")

    def test_a_block_naming_a_path_that_is_gone_is_dropped(self):
        self.written("/tmp/definitely-not-here-12345")
        self.assertEqual(["/tmp/definitely-not-here-12345"], policy.prune(self.home))
        self.assertEqual(["a rule the founder wrote"], self.read()["autoMode"]["environment"])

    def test_a_block_for_a_repository_still_on_disk_is_kept(self):
        self.written(str(self.repo))
        self.assertEqual([], policy.prune(self.home))
        self.assertEqual(2, len(self.read()["autoMode"]["environment"]))

    def test_the_founders_own_lines_are_never_dropped(self):
        """Their dead `permissions.allow` rules are reported and left; these are lines this
        plugin wrote about repositories that are gone, which is why they may be deleted."""
        self.written("/tmp/definitely-not-here-12345")
        policy.prune(self.home)
        self.assertIn("a rule the founder wrote", self.read()["autoMode"]["environment"])

    def test_nothing_to_prune_writes_nothing(self):
        self.written(str(self.repo))
        before = self.settings.read_text(encoding="utf-8")
        self.assertEqual([], policy.prune(self.home))
        self.assertEqual(before, self.settings.read_text(encoding="utf-8"))

    def test_the_count_is_reported_before_anything_is_dropped(self):
        self.written("/tmp/definitely-not-here-12345", "/tmp/also-gone-98765")
        found = policy.delta(self.ctx(), self.checks(), self.home)
        self.assertEqual(2, len(found.vanished))
        self.assertEqual(2, len(self.read()["autoMode"]["environment"]) - 1)

    def test_a_session_start_drops_them_instead_of_asking(self):
        """Asking was the whole defect. `prune` has always argued its own case in its
        docstring, and the board only ever named the command — so nobody ran it, the file
        reached 2.6 MB across 8,712 entries, and every session start parsed all of it to
        print one line about itself."""
        self.written("/tmp/definitely-not-here-12345", "/tmp/also-gone-98765")
        said, _standing = policy.refresh(self.ctx(), self.checks(), self.home)

        self.assertNotIn("yourself", said, "still asking the founder to do it")
        self.assertIn("dropped 2 block(s)", said)
        left = self.read()["autoMode"]["environment"]
        self.assertEqual([], [e for e in left if "not-here-12345" in e or "also-gone" in e])

    def test_it_says_nothing_when_there_was_nothing_to_drop(self):
        """Silent in the steady state, which is every session after the first."""
        self.written(str(self.repo))
        policy.refresh(self.ctx(), self.checks(), self.home)
        self.assertEqual(("", ""), policy.refresh(self.ctx(), self.checks(), self.home))

    def test_a_drop_is_never_silent_just_because_the_facts_were_current(self):
        """The interesting state is in-sync AND something dropped. Writing to the
        founder's settings and saying nothing is indistinguishable from a session that
        edited their file on a whim, which is the rule `repaired_line` exists for."""
        self.written(str(self.repo))
        policy.refresh(self.ctx(), self.checks(), self.home)
        self.assertEqual(("", ""), policy.refresh(self.ctx(), self.checks(), self.home))

        settings = self.read()
        settings["autoMode"]["environment"].append(
            "[claude-bestpractice /tmp/definitely-not-here-12345] a fact about it")
        self.settings.write_text(json.dumps(settings), encoding="utf-8")

        self.assertIn("dropped 1 block(s)", policy.refresh(self.ctx(), self.checks(), self.home)[0])

    def test_the_founders_own_lines_survive_a_session_start(self):
        """The prune became automatic; the line it must never cross did not move."""
        self.written("/tmp/definitely-not-here-12345")
        policy.refresh(self.ctx(), self.checks(), self.home)
        self.assertIn("a rule the founder wrote", self.read()["autoMode"]["environment"])


if __name__ == "__main__":
    unittest.main()
