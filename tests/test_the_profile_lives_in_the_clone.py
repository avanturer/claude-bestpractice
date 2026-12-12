"""Card 0220: one profile a clone, `lite` or `full`, switched both ways by `claude-bp profile`.

The founder, 06.12.2026: «нужно так же сделать смену прафиле максимально ааптвино что бы нчиего не
ломалось их легко можно было переключать и все как надо работало»; «в fuddy мы буквально оставляем
все что есть сейчас». The profile is the clone's, kept in Tier B as `profile.json` holding
`{"profile": "lite"}` or `{"profile": "full"}`, and never in a committed file: a branch checkout
cannot flip it, an older plugin never reads it and so works as full, and no file is full. Every
hook reads it at every call (what a running session does under each is card 0221's), and a switch
changes nothing but that file: cards, trees and pull requests are found where they were.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys

from helpers import BIN, RepoCase, git, sid

from claude_bestpractice import config, migrate, plan, pullrequest, store

PROFILE = "profile.json"
CONFIG = ".claude/claude-bestpractice/config.json"


class ProfileCase(RepoCase):

    def bp(self, *args: str, cwd=None, session: str = "", claude_code: bool = False
           ) -> subprocess.CompletedProcess:
        """`claude-bp` as a terminal runs it: no Claude Code above it, unless `claude_code`, which
        puts CLAUDECODE on its environment as Claude Code and an IDE's own terminal do."""
        env = {key: value for key, value in os.environ.items()
               if key not in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID")}
        if claude_code:
            env["CLAUDECODE"] = "1"
        if session:
            env["CLAUDE_CODE_SESSION_ID"] = session
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), *args], cwd=str(cwd or self.repo),
                              capture_output=True, text=True, timeout=120, env=env)

    def switch(self, name: str, **how) -> subprocess.CompletedProcess:
        proc = self.bp("profile", name, **how)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        return proc

    def shown(self, cwd=None) -> str:
        """The first line `claude-bp profile` prints, with no profile named."""
        proc = self.bp("profile", cwd=cwd)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        return (proc.stdout.splitlines() or [""])[0].strip()

    def kept(self):
        return store.tier_b(self.ctx(), PROFILE)

    def say(self, line: str, session: str = "s1") -> None:
        """The founder's message, as `prompt-capture` hears it."""
        proc = self.run_hook("prompt-capture", {"session_id": session, "hook_event_name": "UserPromptSubmit",
                                                "prompt": line})
        self.assertEqual(0, proc.returncode, proc.stderr)

    def state(self) -> dict[str, str]:
        """Every file of Tier B but the profile and the locks, and of the committed state folder,
        by its hash: what a switch must leave as it found it."""
        ctx = self.ctx()
        found = {}
        for root in (store.tier_b(ctx), self.repo / ".claude" / "claude-bestpractice"):
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*")):
                if path.is_file() and path.name != PROFILE and not path.name.endswith(".lock"):
                    found[path.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        return found


class TestATerminalSwitchesTheClone(ProfileCase):

    def test_with_no_word_it_writes_the_profile_file_and_nothing_else(self):
        committed = (self.repo / CONFIG).read_bytes()
        self.assertEqual("profile: full", self.shown())

        said = self.switch("lite")

        self.assertEqual("profile: lite", said.stdout.splitlines()[0].strip())
        self.assertEqual({"profile": "lite"}, json.loads(self.kept().read_text(encoding="utf-8")))
        self.assertEqual("profile: lite", self.shown())
        self.assertEqual(committed, (self.repo / CONFIG).read_bytes(), "the founder's config.json was written")
        self.assertEqual("", git(["status", "--porcelain"], self.repo), "a tracked file changed")
        self.assertEqual([], config.load_checked(self.ctx())[1])

        self.switch("full")
        self.assertEqual("profile: full", self.shown())
        self.assertEqual({"profile": "full"}, json.loads(self.kept().read_text(encoding="utf-8")))

    def test_no_file_or_one_it_cannot_read_is_lite_and_only_a_pin_is_full(self):
        """Card 0266: lite is the default; the fixture's pin is what `claude-bp profile full` writes."""
        self.assertEqual("profile: full", self.shown())
        self.kept().unlink()
        self.assertEqual("profile: lite", self.shown())
        store.ensure_dir(store.tier_b(self.ctx()))
        self.kept().write_text("{full", encoding="utf-8")
        self.assertEqual("profile: lite", self.shown())
        self.kept().write_text(json.dumps({"profile": "medium"}), encoding="utf-8")
        self.assertEqual("profile: lite", self.shown())

    def test_where_the_plugin_is_off_an_ide_terminal_needs_no_word_either(self):
        """ror2_mods: the plugin is off in its project settings, so no hook records the founder's
        line, and VS Code's terminal carries CLAUDECODE. The switch is made there before the plugin
        is turned on, so the first start is already lite."""
        self.write(".claude/settings.json", json.dumps({"enabledPlugins": {config.PLUGIN_KEYS[0]: False}}))
        self.commit("the plugin is off here")

        self.switch("lite", claude_code=True)

        self.assertEqual("profile: lite", self.shown())


class TestUnderClaudeCodeOnlyTheFoundersLineSwitches(ProfileCase):

    def test_the_line_is_asked_for_and_spent_once(self):
        refused = self.bp("profile", "lite", claude_code=True, session="s1")
        self.assertEqual(1, refused.returncode, refused.stdout)
        self.assertIn("`profile lite`", refused.stdout + refused.stderr)
        self.assertEqual({"profile": "full"}, json.loads(self.kept().read_text(encoding="utf-8")),
                         "written with no word")

        self.say("profile full")
        self.assertEqual(1, self.bp("profile", "lite", claude_code=True, session="s1").returncode,
                         "the line for full switched to lite")
        self.assertEqual("profile: full", self.shown())

        self.say("profile lite")
        self.switch("lite", claude_code=True, session="s1")
        self.assertEqual("profile: lite", self.shown())

        again = self.bp("profile", "full", claude_code=True, session="s1")
        self.assertEqual(1, again.returncode, "one line switched twice")
        self.assertEqual("profile: lite", self.shown())


class TestTheProfileIsTheClones(ProfileCase):

    def test_every_tree_and_branch_reads_the_same_one(self):
        tree = self.add_worktree("feat-x")

        self.switch("lite", cwd=tree)

        self.assertEqual("profile: lite", self.shown())
        self.assertEqual("profile: lite", self.shown(cwd=tree))
        git(["checkout", "-q", "-b", "elsewhere"], self.repo)
        self.assertEqual("profile: lite", self.shown(), "a branch checkout flipped it")
        self.switch("full")
        self.assertEqual("profile: full", self.shown(cwd=tree))

    def test_a_reset_of_tier_b_keeps_it(self):
        """Decision 0168: a clone last repaired before RESET_BEFORE has its Tier B reset."""
        self.switch("lite")
        store.write_json(store.tier_b(self.ctx(), migrate.LEDGER),
                         {"0001-task-paths": {"at": "2026-10-01T00:00:00Z", "revision": 1, "detail": ""}})

        said = migrate.repair(self.ctx())

        self.assertTrue(any(line.startswith("reset Tier B") for line in said), said)
        self.assertEqual("profile: lite", self.shown())


class TestSwitchingMidWorkLosesNothing(ProfileCase):

    def test_lite_and_back_finds_the_card_the_tree_and_the_pull_request(self):
        ctx = self.ctx()
        tree = self.add_worktree("feat-x")
        me = sid(tree, "S")
        card = plan.add(ctx, "the export", paths=["src/app.py"], done_when="it writes a csv")
        plan.claim(ctx, card.id, me, "feat-x")
        pullrequest.opened(ctx, "feat-x", "main", me, number=7, url="https://github.com/o/r/pull/7")
        before, status = self.state(), git(["status", "--porcelain"], self.repo)

        to_lite = self.switch("lite")
        self.switch("full")

        self.assertIn("#7", to_lite.stdout, "the switch to lite did not name the pull request it leaves")
        self.assertEqual(before, self.state())
        back = plan.find(self.ctx(), card.id)
        self.assertEqual((plan.DOING, me), (back.state, back.owner))
        self.assertTrue(tree.is_dir())
        self.assertIn(tree.as_posix(), git(["worktree", "list", "--porcelain"], self.repo))
        self.assertEqual(status, git(["status", "--porcelain"], self.repo))

