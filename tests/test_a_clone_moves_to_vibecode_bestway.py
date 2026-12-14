"""Card 0319: a clone 3.8.5 left goes on working under the new name, and moves without losing state.

Tier B (`<git-common-dir>/claude-bestpractice/`) is the plugin's: a session start moves it whole, once,
and the repairs recorded in it are not run again. Tier A (`.claude/claude-bestpractice/`) is committed:
no repair moves it, every read and write stays there until the session runs the one command its start
names, `vbw move-here`, and ships the move; what git never held there (the ledger) follows the
committed move by itself (decision 0209, product.md "Every change ships its repair").
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from helpers import BIN, RepoCase, git

OLD_A, NEW_A = ".claude/claude-bestpractice", ".claude/vibecode-bestway"
OLD_B, NEW_B = "claude-bestpractice", "vibecode-bestway"
TEST_COMMAND = "echo the-old-folders-own-check"
CARD = "finish the importer"
CARD_FILE = "plan/next/0042-finish-the-importer.md"
KEPT = "kept/what-a-3x-session-wrote.json"
RAN = {"at": "2026-12-01T00:00:00Z", "revision": 1, "detail": "ran under 3.8.5"}


def a_card(folder: Path, number: str, title: str) -> Path:
    """A card in the ledger under `folder`, as `plan` writes one."""
    path = folder / "plan" / "next" / f"{number}-{'-'.join(title.split())}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nid: {number}\ntitle: {title}\nstate: next\nowner: \nbranch: \npaths: src/app.py\n"
                    "source: \ndone_when: stated\nblocker: \nafter: \nwith: \n---\n\nwhat the work is\n",
                    encoding="utf-8")
    return path


class AClone3x(RepoCase):
    """A clone as 3.8.5 left it: Tier A and Tier B under the old names, a test command configured."""

    def setUp(self) -> None:
        super().setUp()
        self.old_a, self.new_a = self.repo / OLD_A, self.repo / NEW_A
        self.old_b, self.new_b = self.repo / ".git" / OLD_B, self.repo / ".git" / NEW_B
        if self.new_a.is_dir() and not self.old_a.exists():
            git(["mv", NEW_A, OLD_A], self.repo)
        config = self.old_a / "config.json"
        config.parent.mkdir(parents=True, exist_ok=True)
        values = json.loads(config.read_text(encoding="utf-8")) if config.is_file() else {}
        config.write_text(json.dumps({**values, "test_command": TEST_COMMAND}), encoding="utf-8")
        self.commit("the clone as 3.8.5 left it")
        if self.new_b.is_dir() and not self.old_b.exists():
            self.new_b.rename(self.old_b)
        self.old_b.mkdir(exist_ok=True)

    def cli(self, name: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / name), *args], cwd=str(self.repo), capture_output=True,
                              text=True, timeout=180, stdin=subprocess.DEVNULL)

    def listed(self) -> str:
        """What `vbw-plan list` shows, which has to run."""
        listed = self.cli("vbw-plan", "list")
        self.assertEqual(0, listed.returncode, listed.stdout + listed.stderr)
        return listed.stdout

    def said_at_start(self, session: str = "s1") -> str:
        proc = self.run_hook("session-start", {"session_id": session, "hook_event_name": "SessionStart",
                                               "source": "startup"})
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        except (ValueError, KeyError, TypeError):
            return proc.stdout + proc.stderr

    def state_3x_wrote(self) -> bytes:
        """What a 3.8.5 session left in Tier B: a record, and the ledger of the repairs it ran."""
        payload = json.dumps({"said": "a word the founder gave under 3.8.5", "here": "żółć"}).encode("utf-8")
        (self.old_b / "kept").mkdir(parents=True, exist_ok=True)
        (self.old_b / KEPT).write_bytes(payload)
        (self.old_b / "migrations.json").write_text(json.dumps({"0087-drop-the-risky-path-notes": RAN}),
                                                    encoding="utf-8")
        return payload


class TestTheGitDirsStateMovesOnce(AClone3x):
    def test_a_session_start_moves_it_whole(self):
        payload = self.state_3x_wrote()
        self.said_at_start()
        self.assertFalse(self.old_b.exists(), f".git/{OLD_B} is still there")
        self.assertEqual(payload, (self.new_b / KEPT).read_bytes())
        self.assertEqual({"profile": "full"}, json.loads((self.new_b / "profile.json").read_text(encoding="utf-8")))

    def test_a_repair_the_clone_had_is_not_run_again(self):
        self.state_3x_wrote()
        self.said_at_start()
        moved = self.new_b / "migrations.json"
        self.assertTrue(moved.is_file(), f"no ledger at .git/{NEW_B}")
        ledger = json.loads(moved.read_text(encoding="utf-8"))
        self.assertEqual(RAN, ledger.get("0087-drop-the-risky-path-notes"))

    def test_a_second_start_changes_nothing_and_nests_nothing(self):
        payload = self.state_3x_wrote()
        self.said_at_start()
        self.said_at_start("s2")
        self.assertFalse(self.old_b.exists())
        self.assertFalse((self.new_b / OLD_B).exists())
        self.assertEqual(payload, (self.new_b / KEPT).read_bytes())

    def test_what_an_old_chat_wrote_after_the_move_is_carried_and_the_newer_copy_kept(self):
        self.state_3x_wrote()
        self.said_at_start()
        (self.old_b / "kept").mkdir(parents=True, exist_ok=True)
        (self.old_b / "kept" / "only-the-old-chat-wrote-this.json").write_text('{"late": true}', encoding="utf-8")
        (self.old_b / KEPT).write_text('{"stale": true}', encoding="utf-8")
        self.said_at_start("s2")
        self.assertFalse(self.old_b.exists())
        self.assertEqual('{"late": true}', (self.new_b / "kept" / "only-the-old-chat-wrote-this.json").read_text())
        self.assertNotIn("stale", (self.new_b / KEPT).read_text(encoding="utf-8"))


class TestTheCommittedFolderStaysUntilTheSessionMovesIt(AClone3x):
    def test_its_ledger_and_config_are_read_and_written_where_they_are(self):
        a_card(self.old_a, "0042", CARD)
        self.assertIn(CARD, self.listed())
        self.assertIn(TEST_COMMAND, self.cli("vbw-ci", "--print-test-command").stdout)
        added = self.cli("vbw-plan", "add", "a card added after the upgrade", "--paths", "src/app.py",
                         "--done-when", "stated")
        self.assertEqual(0, added.returncode, added.stdout + added.stderr)
        self.assertTrue(list((self.old_a / "plan").rglob("*card-added-after-the-upgrade*.md")))
        self.assertFalse(self.new_a.exists(), "a second Tier A folder was made beside the old one")

    def test_a_session_start_names_the_one_command_that_moves_it(self):
        said = self.said_at_start()
        self.assertIn("vbw move-here", said)
        self.assertIn(OLD_A, said)

    def test_the_command_moves_the_folder_and_the_project_settings_and_the_line_goes(self):
        a_card(self.old_a, "0042", CARD)
        config = (self.old_a / "config.json").read_bytes()
        self.write(".claude/settings.json", json.dumps({
            "enabledPlugins": {"bestpractice@claude-bestpractice": True,
                               "landing-not-slop@claude-bestpractice": False, "other@elsewhere": True},
            "extraKnownMarketplaces": {"claude-bestpractice": {
                "source": {"source": "github", "repo": "avanturer/claude-bestpractice"}}}}))
        self.commit("project settings naming the old ids")
        gate = self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                                          "tool_input": {"command": "vbw move-here"}})
        self.assertNotEqual("deny", self.hook_decision(gate), self.hook_reason(gate))

        moved = self.cli("vbw", "move-here")

        self.assertEqual(0, moved.returncode, moved.stdout + moved.stderr)
        self.assertFalse(self.old_a.exists())
        self.assertEqual(config, (self.new_a / "config.json").read_bytes())
        self.assertTrue((self.new_a / CARD_FILE).is_file())
        staged = git(["diff", "--cached", "--name-only"], self.repo)
        self.assertIn(f"{NEW_A}/config.json", staged)
        self.assertIn(".claude/settings.json", staged)
        settings = json.loads((self.repo / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual({"vibecode-bestway@vibecode-bestway": True, "landing-not-slop@vibecode-bestway": False,
                          "other@elsewhere": True}, settings["enabledPlugins"])
        self.assertEqual({"vibecode-bestway": {"source": {"source": "github", "repo": "avanturer/vibecode-bestway"}}},
                         settings["extraKnownMarketplaces"])
        git(["commit", "-qm", "moved"], self.repo)
        self.assertNotIn("vbw move-here", self.said_at_start("s2"))
        self.assertIn(CARD, self.listed())

    def test_the_ledger_stays_out_of_git_after_the_move(self):
        self.said_at_start()
        a_card(self.old_a, "0042", CARD)
        moved = self.cli("vbw", "move-here")
        self.assertEqual(0, moved.returncode, moved.stdout + moved.stderr)
        git(["commit", "-qm", "moved"], self.repo)
        self.said_at_start("s2")
        status = git(["status", "--porcelain", "--untracked-files=all"], self.repo)
        self.assertEqual([], [line for line in status.splitlines() if "/plan/" in line])
        self.assertEqual("", git(["ls-files", f"{NEW_A}/plan"], self.repo))

    def test_what_git_never_held_follows_the_committed_move(self):
        a_card(self.old_a, "0042", CARD)
        self.new_a.mkdir(parents=True)
        git(["mv", f"{OLD_A}/config.json", f"{NEW_A}/config.json"], self.repo)
        git(["commit", "-qm", "the move, as the trunk brings it to the main checkout"], self.repo)
        self.said_at_start()
        self.assertIn(CARD, self.listed())
        self.assertTrue((self.new_a / CARD_FILE).is_file())
        self.assertFalse(self.old_a.exists())


class TestBothStateFoldersStayGuarded(RepoCase):
    def test_removing_either_name_of_the_plugins_state_is_refused(self):
        lines = ("rm -rf .git/claude-bestpractice", "rm -rf .git/vibecode-bestway",
                 "rm .claude/claude-bestpractice/config.json", "rm .claude/vibecode-bestway/config.json")
        decided = {}
        for line in lines:
            proc = self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                                              "tool_input": {"command": line}})
            decided[line] = self.hook_decision(proc)
        self.assertEqual(dict.fromkeys(lines, "deny"), decided)


class TestAPrePushHookFrom3xIsOurs(RepoCase):
    LEGACY = ("#!/bin/sh\n# claude-bestpractice pre-push gate\n# claude-bestpractice hook version: 3.8.5\n"
              '_original="$(dirname "$0")/pre-push.claude-bestpractice-original"\n'
              "if [ -x \"$_original\" ] && ! grep -q '# claude-bestpractice pre-push gate' \"$_original\"; then\n"
              '    "$_original" "$@" || exit $?\nfi\nexec make check\n')

    def test_it_is_rewritten_in_place_and_the_hook_it_chained_still_runs(self):
        from vibecode_bestway import ci
        from vibecode_bestway.gitctx import resolve

        ctx = resolve(self.repo)
        path = ci.hook_path(ctx)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.LEGACY)
        path.chmod(0o755)
        theirs = ci.hooks_dir(ctx) / "pre-push.claude-bestpractice-original"
        theirs.write_text("#!/bin/sh\necho THEIR-CHECK-RAN\nexit 0\n")
        theirs.chmod(0o755)
        self.assertTrue(ci.installed(ctx), "the 3.x hook is not known as ours")

        ci.ensure(ctx)

        body = path.read_text()
        self.assertIn(ci.MARKER, body)
        self.assertNotIn("claude-bestpractice", body)
        self.assertFalse(theirs.exists())
        self.assertTrue((ci.hooks_dir(ctx) / ci.DISPLACED_NAME).is_file())
        ran = subprocess.run(["sh", str(path)], stdin=subprocess.DEVNULL, cwd=str(self.repo), capture_output=True,
                             text=True, timeout=120)
        self.assertIn("THEIR-CHECK-RAN", ran.stdout)
