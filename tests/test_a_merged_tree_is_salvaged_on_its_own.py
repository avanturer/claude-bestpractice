"""Card 0219 (#534): a merged tree nobody is in, kept only for gitignored files no other tree has,
has them moved to the plugin's salvage folder in the git common dir and is removed, without anyone
running `claude-bp sweep --salvage <dir>`.

fuddy, 06.12: `.claude/worktrees/test-card-probe-plan`, its branch squash-merged in PR #1358, nobody in
it, stood only for `backend/logs/` from its CI runs, caches and a `.env`; it went when the sweep was run
by hand with `--salvage`. bp-2300 counted 13 such trees in one repository.

A secret never goes there on its own: a tree whose unique ignored files include a .env-like file or
anything `redact.find` flags stays as it is today, for `claude-bp sweep --salvage <dir>`. A `.env` the main
checkout holds byte for byte, or the plugin seeded, is no unique file and keeps nothing.

What the start may spend on it is decision 0182's: no tree is read in the start's own process. The
start claims a run at most once per `worktree.PUT_AWAY_EVERY_SECONDS` and hands it to a process it
does not wait for (`worktree.put_away_soon`); that process runs `worktree.put_away_merged`, which
the tests here call directly. Synthetic fixtures only: throwaway repositories, the suite's sandbox
HOME, and in the one test through the session-start gate a `claude` stub first on PATH that writes
down every call it gets.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, git, session_record_for, stub_program
from test_closing_the_work import TreeCase

from claude_bestpractice import sessions, store, worktree
from claude_bestpractice.gitctx import resolve

LOG = b"2026-12-05 18:01:12 CI run 1: 412 passed\n"
ENV = b"SECRET_KEY=only-this-tree-has-it\n"
DAY = 86_400.0
STAMPED = re.compile(r"-\d{8}-\d{4}$")


def stamp(moment: float) -> str:
    """The minute an entry was made, as its name carries it: `<tree>-<YYYYMMDD-HHMM>`, local time."""
    return time.strftime("%Y%m%d-%H%M", time.localtime(moment))


class PutAwayCase(TreeCase):
    """A repository with a trunk on its remote, its worktree home excluded as `worktree.hide` excludes
    it, and the ignore rules fuddy's tree stood under."""

    def setUp(self) -> None:
        super().setUp()
        with (self.repo / ".git" / "info" / "exclude").open("a", encoding="utf-8") as handle:
            handle.write("/.claude/worktrees/\nbackend/logs/\n.env\n.env.*\n*.env\n__pycache__/\n")
        # The project's local settings, which every tree gets a copy of (.worktreeinclude, or the
        # plugin's seeding): a copy is no file only that tree has.
        (self.repo / ".env").write_bytes(ENV)
        self.salvage = store.tier_b(self.ctx(), "salvage")

    def in_home(self, name: str) -> Path:
        """A tree where Claude Code and this plugin make theirs: `.claude/worktrees/<name>`."""
        target = worktree.home_of(self.ctx()) / name
        git(["worktree", "add", "-q", "-b", name, str(target)], self.repo)
        return target

    def finished_tree(self, name: str = "test-card-probe-plan", squash: bool = True,
                      home: bool = True, merged: bool = True) -> Path:
        """fuddy's tree: one commit, squash-merged as its pull request was, then its CI logs, its
        copy of the main checkout's `.env` and a bytecode cache written, and nothing touched since."""
        tree = self.in_home(name) if home else self.add_worktree(name)
        (tree / "backend").mkdir(exist_ok=True)
        (tree / "backend" / f"{name.replace('-', '_')}.py").write_text("ok = True\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", f"the work of {name}"], tree)
        if merged:
            self.merge(name, squash=squash)
        self.plant(tree)
        self.left_alone(tree)
        return tree

    def plant(self, tree: Path, log: bytes = LOG) -> None:
        logs = tree / "backend" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        (logs / "ci-1.log").write_bytes(log)
        (tree / ".env").write_bytes(ENV)
        cache = tree / "src" / "__pycache__"
        cache.mkdir(parents=True, exist_ok=True)
        (cache / "app.cpython-312.pyc").write_bytes(b"\x00")

    def assert_named_for_its_ignored_files(self, tree: Path, branch: str) -> None:
        """Precondition: the board names the tree as one whose removal takes ignored files only it
        has, and the sweep keeps it for exactly that."""
        named = {(Path(path).name, on, said) for path, on, said in worktree.needs_a_decision(self.ctx())}
        self.assertIn((tree.name, branch, worktree.IGNORED), named,
                      f"precondition: the fixture is a tree kept for its ignored files: {named}")
        why = worktree._why_it_stays(self.ctx(), tree, branch, worktree.IGNORED)
        self.assertTrue(why.startswith(worktree.HOLDS_IGNORED), f"precondition: {why}")

    def entries_of(self, tree: Path) -> list[Path]:
        return sorted(self.salvage.glob(f"{tree.name}-*")) if self.salvage.is_dir() else []

    def assert_untouched(self, tree: Path, log: bytes = LOG) -> None:
        """The tree stands, its own files where they were, and no salvage entry was made for it."""
        self.assertTrue(tree.is_dir(), f"{tree.name} was removed")
        self.assertEqual(log, (tree / "backend" / "logs" / "ci-1.log").read_bytes(),
                         "its ignored files were moved")
        self.assertEqual(ENV, (tree / ".env").read_bytes())
        self.assertEqual([], self.entries_of(tree), "a salvage entry was made for a tree that stays")

    def settle_children(self, timeout: float = 60.0) -> None:
        """Best effort, asserting nothing: wait for any process still working in this fixture,
        such as the run a start set off, so the fixture is not removed from under it."""
        procs = Path("/proc")
        if not procs.is_dir():
            time.sleep(3)
            return
        mark = str(self.tmp)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            busy = False
            for entry in procs.iterdir():
                if not entry.name.isdigit() or int(entry.name) == os.getpid():
                    continue
                try:
                    said = (entry / "cmdline").read_bytes().decode("utf-8", "replace")
                    where = os.readlink(entry / "cwd")
                except OSError:
                    continue
                if mark in said or where.startswith(mark):
                    busy = True
                    break
            if not busy:
                return
            time.sleep(0.1)

    def gone_within(self, tree: Path, seconds: float = 90.0) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if not tree.exists():
                return True
            time.sleep(0.2)
        return not tree.exists()

    def assert_salvaged(self, tree: Path) -> Path:
        """The tree is gone, and its own ignored files are in one entry named for it, byte for byte."""
        self.assertFalse(tree.exists(), f"{tree.name} still stands")
        entries = self.entries_of(tree)
        self.assertEqual(1, len(entries), f"one entry for {tree.name}: {entries}")
        entry = entries[0]
        self.assertRegex(entry.name, STAMPED)
        self.assertEqual(LOG, (entry / "backend" / "logs" / "ci-1.log").read_bytes())
        self.assertFalse((entry / ".env").exists(), "a copy of the main checkout's .env is no unique "
                                                    "file, and a secret never enters the salvage")
        return entry


class TestAMergedTreeGoesOnItsOwn(PutAwayCase):
    """Criterion 1."""

    def test_its_own_ignored_files_move_to_the_salvage_and_the_tree_and_its_branch_go(self):
        tree = self.finished_tree()
        self.assert_named_for_its_ignored_files(tree, tree.name)
        now = time.time()

        worktree.put_away_merged(self.ctx(), now=now)

        entry = self.assert_salvaged(tree)
        self.assertEqual(self.salvage / f"{tree.name}-{stamp(now)}", entry)
        self.assertFalse((entry / "src").exists(), "a bytecode cache regrows and is not salvaged")
        self.assertNotIn(tree.name, git(["worktree", "list", "--porcelain"], self.repo))
        self.assertNotIn(tree.name, git(["branch", "--format=%(refname:short)"], self.repo),
                         "its branch's work is in the trunk; the sweep would have taken it")

    def test_every_such_tree_goes_in_one_run_each_in_an_entry_of_its_own(self):
        trees = [self.finished_tree("agent-a1", squash=True), self.finished_tree("agent-b2", squash=False)]

        worktree.put_away_merged(self.ctx())

        for tree in trees:
            self.assert_salvaged(tree)


class TestWhatStaysWhereItIs(PutAwayCase):
    """Criterion 2: every other tree, and every other file, as the sweep without `--salvage` leaves it."""

    def test_a_tree_over_the_size_cap_keeps_its_files(self):
        tree = self.finished_tree("big-export")
        # Apparent size, which a move across filesystems copies; sparse, so it costs no disk here.
        with (tree / "backend" / "logs" / "export.bin").open("wb") as handle:
            handle.truncate(worktree.SALVAGE_CAP_BYTES + 1)
        self.left_alone(tree)
        self.assert_named_for_its_ignored_files(tree, tree.name)

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)
        self.assertEqual(worktree.SALVAGE_CAP_BYTES + 1,
                         (tree / "backend" / "logs" / "export.bin").stat().st_size)

    def test_a_branch_with_work_the_trunk_lacks_keeps_its_tree(self):
        tree = self.finished_tree("not-merged", merged=False)

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)
        self.assertIn("not-merged", git(["branch", "--format=%(refname:short)"], self.repo))

    def test_a_detached_head_keeps_its_tree(self):
        """What was committed there is on no branch: removing the directory loses it."""
        tree = self.finished_tree("was-a-branch")
        git(["checkout", "-q", "--detach"], tree)
        self.left_alone(tree)

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)

    def test_a_tree_touched_in_the_last_two_hours_stays(self):
        tree = self.finished_tree("just-used")
        os.utime(tree)  # an entry at its top was written a moment ago

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)

    def test_a_tree_a_live_session_is_in_stays(self):
        tree = self.finished_tree("someone-is-here")
        sessions.register(self.ctx(), session_record_for(resolve(tree), "s2", os.getpid()))

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)

    @unittest.skipUnless(Path("/proc/self/cwd").exists(), "reads which processes run in a tree off /proc")
    def test_a_tree_a_sessions_command_runs_in_stays(self):
        tree = self.finished_tree("a-server-runs-here")
        waiting = subprocess.Popen(["sleep", "300"], cwd=str(tree), env={
            **os.environ, "CLAUDE_CODE_SESSION_ID": "S", "CLAUDE_CODE_CHILD_SESSION": "1",
            "CLAUDECODE": "1"})
        self.addCleanup(waiting.wait)
        self.addCleanup(waiting.kill)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not Path(f"/proc/{waiting.pid}/cmdline").read_bytes().startswith(b"sleep"):
            time.sleep(0.01)

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)
        self.assertIsNone(waiting.poll(), "a session's command was ended")

    def test_a_locked_tree_stays(self):
        """Claude Code locks the tree of every agent it is running."""
        tree = self.finished_tree("agent-running")
        git(["worktree", "lock", "--reason", "claude agent agent-a1b2", str(tree)], self.repo)

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)

    def test_an_untracked_file_keeps_the_tree(self):
        tree = self.finished_tree("left-a-note")
        (tree / "notes.txt").write_text("not ignored, not committed\n", encoding="utf-8")
        self.left_alone(tree)

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)
        self.assertTrue((tree / "notes.txt").is_file())

    def test_an_edit_git_was_told_not_to_show_keeps_the_tree_and_nothing_moves(self):
        tree = self.finished_tree("local-setting")
        tracked = "backend/local_setting.py"
        git(["update-index", "--skip-worktree", "--", tracked], tree)
        (tree / tracked).write_text("a local setting nothing else has\n", encoding="utf-8")
        self.left_alone(tree)

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)

    def test_a_tree_outside_the_worktree_home_stays(self):
        """Made by hand beside the repository: the founder's, which decision 0019 leaves to them,
        even where `claude-bp sweep --salvage <dir>` would take it when asked."""
        tree = self.finished_tree("by-hand", home=False)
        self.assert_named_for_its_ignored_files(tree, tree.name)

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)

    def test_the_main_checkouts_ignored_files_are_never_moved(self):
        main_log = self.repo / "backend" / "logs" / "main.log"
        main_log.parent.mkdir(parents=True)
        main_log.write_bytes(LOG)
        tree = self.finished_tree()

        worktree.put_away_merged(self.ctx())

        self.assert_salvaged(tree)
        self.assertEqual(LOG, main_log.read_bytes())
        self.assertEqual(ENV, (self.repo / ".env").read_bytes())
        self.assertEqual([tree.name], [Path(entry).name.rsplit("-", 2)[0]
                                       for entry in sorted(self.salvage.iterdir())])

    def test_remove_finished_trees_false_moves_and_removes_nothing(self):
        """The founder's switch for the plugin removing trees on its own (decision 0019)."""
        tree = self.finished_tree()
        self.configure(remove_finished_trees=False)

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)

    def test_an_entry_already_there_is_never_written_over(self):
        tree = self.finished_tree()
        now = time.time()
        there = self.salvage / f"{tree.name}-{stamp(now)}" / "backend" / "logs" / "ci-1.log"
        there.parent.mkdir(parents=True)
        there.write_bytes(b"saved earlier")

        worktree.put_away_merged(self.ctx(), now=now)

        self.assertEqual(b"saved earlier", there.read_bytes())
        kept = (tree / "backend" / "logs" / "ci-1.log")
        elsewhere = [entry / "backend" / "logs" / "ci-1.log" for entry in self.entries_of(tree)
                     if entry != there.parents[2]]
        self.assertTrue(kept.is_file() or any(path.is_file() for path in elsewhere),
                        "the tree's log is in neither the tree nor an entry of its own")
        if kept.is_file():
            self.assertTrue(tree.is_dir(), "the tree went without its log")


class TestASecretIsNeverSalvagedOnItsOwn(PutAwayCase):
    """Criterion 2a (the main session's amendment after an adversarial review): the automatic path
    never moves or copies a secret-bearing file into Tier B; such a tree stays as it is today."""

    def assert_no_secret_copied(self) -> None:
        copied = [path for path in self.salvage.rglob("*")] if self.salvage.is_dir() else []
        self.assertEqual([], [path for path in copied if path.is_file()], "something was copied")

    def test_a_non_seeded_env_local_keeps_the_tree_and_nothing_is_copied(self):
        tree = self.finished_tree("with-env-local")
        (tree / ".env.local").write_bytes(b"API_TOKEN=only-this-tree-has-it\n")
        self.left_alone(tree)
        self.assert_named_for_its_ignored_files(tree, tree.name)

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)
        self.assertEqual(b"API_TOKEN=only-this-tree-has-it\n", (tree / ".env.local").read_bytes())
        self.assert_no_secret_copied()

    def test_an_env_named_file_inside_what_would_move_keeps_the_tree(self):
        """By its name, at any depth: `.env`, `.env.<anything>` and `<anything>.env`."""
        shapes = {"env-in-a-dir": "backend/logs/.env", "env-with-a-suffix": "backend/logs/prod.env",
                  "env-variant-in-a-dir": "backend/logs/.env.production"}
        trees = {}
        for name, rel in shapes.items():
            tree = self.finished_tree(name)
            (tree / rel).write_bytes(b"DB_PASSWORD=only-here\n")
            self.left_alone(tree)
            trees[name] = tree

        worktree.put_away_merged(self.ctx())

        for name, tree in trees.items():
            with self.subTest(file=shapes[name]):
                self.assert_untouched(tree)
                self.assertTrue((tree / shapes[name]).is_file())
        self.assert_no_secret_copied()

    def test_a_file_the_secret_scanner_flags_keeps_the_tree(self):
        tree = self.finished_tree("a-log-with-a-dsn")
        with (tree / "backend" / "logs" / "ci-1.log").open("ab") as handle:
            handle.write(b"connecting to postgres://ci:s3cretPa55@db.example.com/app\n")  # gitleaks:allow
        self.left_alone(tree)

        worktree.put_away_merged(self.ctx())

        self.assertTrue(tree.is_dir(), "a tree whose log holds a credential was removed")
        self.assertIn(b"s3cretPa55", (tree / "backend" / "logs" / "ci-1.log").read_bytes())
        self.assertEqual([], self.entries_of(tree))
        self.assert_no_secret_copied()


class TestOldSalvageGoes(PutAwayCase):
    """Criterion 3."""

    def test_an_entry_past_30_days_goes_and_everything_else_stays(self):
        now = time.time()

        def made(path: Path, age_days: float, body: bytes = b"x") -> Path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            moment = now - age_days * DAY
            for touched in (path, path.parent):
                os.utime(touched, (moment, moment))
            return path

        old = made(self.salvage / f"old-tree-{stamp(now - 31 * DAY)}" / "backend" / "logs" / "a.log", 31)
        os.utime(old.parents[2], (now - 31 * DAY, now - 31 * DAY))
        young = made(self.salvage / f"young-tree-{stamp(now - 29 * DAY)}" / "b.log", 29)
        by_hand = made(self.salvage / "kept-by-hand" / "c.log", 90)
        loose = made(self.salvage / "README.txt", 90)
        founders = made(self.tmp / "founders-salvage" / "some-tree" / "data" / "board.json", 90)

        worktree.put_away_merged(self.ctx(), now=now)

        self.assertFalse(old.parents[2].exists(), "an entry 31 days old is still there")
        for path in (young, by_hand, loose, founders):
            self.assertTrue(path.is_file(), f"{path} went")


class TestStatusNamesTheSalvage(PutAwayCase):
    """Criterion 4."""

    def status(self) -> str:
        ran = subprocess.run([sys.executable, str(BIN / "claude-bp"), "status"], cwd=str(self.repo),
                             capture_output=True, text=True, timeout=180)
        self.assertEqual(0, ran.returncode, ran.stderr[-2000:])
        return ran.stdout

    def test_status_names_the_folder_its_size_and_its_entries(self):
        for name, size in ((f"agent-a1-{stamp(time.time() - DAY)}", 1), (f"agent-b2-{stamp(time.time())}", 2)):
            path = self.salvage / name / "backend" / "logs" / "ci.log"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"\x00" * (size * 1024 * 1024))

        said = self.status()

        self.assertTrue(str(self.salvage) in said or str(self.salvage.resolve()) in said,
                        f"the salvage folder is not named:\n{said[-3000:]}")
        line = next(line for line in said.splitlines() if "salvage" in line)
        self.assertRegex(line, r"\b2 entr|entries:? 2\b", f"how many entries it holds: {line}")
        self.assertRegex(line, r"\b(3(\.[01])? ?Mi?B|3,?072 ?Ki?B|3,?145,?728 bytes)\b",
                         f"its size, 3 MiB: {line}")
        # Tier B is ephemeral (glossary) and decision 0168 resets it on a clone past its repairs.
        self.assertRegex(line, r"(?i)best[- ]effort", f"that it is no backup: {line}")

    def test_nothing_is_said_of_an_empty_or_absent_salvage(self):
        self.assertEqual("", worktree.salvage_line(self.ctx()), "no folder at all")
        self.salvage.mkdir(parents=True)
        self.assertEqual("", worktree.salvage_line(self.ctx()), "an empty folder")
        self.assertNotIn(str(self.salvage), self.status())


class TestTheStartDoesNotWait(PutAwayCase):
    """Criterion 5: decision 0182 keeps every tree out of the start's own process."""

    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The suite sets it so no other test's start sets a run off (tests/helpers.py); these do.
        os.environ.pop(worktree.PUT_AWAY_OFF_ENV, None)
        self.addCleanup(self.settle_children)

    def test_a_start_with_no_run_due_adds_under_50_ms(self):
        now = time.time()
        self.assertTrue(worktree.put_away_soon(self.ctx(), now=now), "a fresh clone's first start is due")
        ctx = self.ctx()
        spent = []
        for n in range(5):
            began = time.perf_counter()
            self.assertFalse(worktree.put_away_soon(ctx, now=now + 60 + n))
            spent.append(time.perf_counter() - began)
        self.assertLess(min(spent), 0.050, f"a start with no run due spent {min(spent) * 1000:.1f} ms on it")

    def test_a_due_start_returns_before_the_tree_is_touched_and_the_run_finishes_it(self):
        tree = self.finished_tree()
        ctx = self.ctx()

        began = time.perf_counter()
        self.assertTrue(worktree.put_away_soon(ctx))
        spent = time.perf_counter() - began

        self.assertTrue((tree / "backend" / "logs" / "ci-1.log").is_file(),
                        "the start did the work itself instead of handing it on")
        self.assertLess(spent, 0.25, f"setting the run off took {spent * 1000:.0f} ms of the start")
        self.assertTrue(self.gone_within(tree), "the run the start set off never removed the tree")
        self.settle_children()
        self.assert_salvaged(tree)

    def test_starts_within_the_hour_set_off_one_run(self):
        now = time.time()
        ctx = self.ctx()
        said = [worktree.put_away_soon(ctx, now=now), worktree.put_away_soon(ctx, now=now + 60),
                worktree.put_away_soon(ctx, now=now + worktree.PUT_AWAY_EVERY_SECONDS + 1)]
        self.assertEqual([True, False, True], said)

    def test_the_suites_switch_sets_nothing_off(self):
        os.environ[worktree.PUT_AWAY_OFF_ENV] = "1"
        self.assertFalse(worktree.put_away_soon(self.ctx()))


class TestASessionStartPutsItAway(PutAwayCase):
    """Criteria 1 and 5 through the gate itself, as Claude Code runs it."""

    def test_a_session_start_salvages_and_removes_the_merged_tree(self):
        tree = self.finished_tree()
        stubs = self.tmp / "stubs"
        stubs.mkdir()
        calls = self.tmp / "claude-calls.log"
        stub_program(stubs, "claude", f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {shlex.quote(str(calls))}\nexit 0\n")
        env = {key: value for key, value in os.environ.items() if key != worktree.PUT_AWAY_OFF_ENV}
        env["PATH"] = f"{stubs}{os.pathsep}{env.get('PATH', '')}"
        self.addCleanup(self.settle_children)

        proc = self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                               "source": "startup"}, env=env)

        self.assertEqual(0, proc.returncode, proc.stderr[-2000:])
        self.assertIn("additionalContext", proc.stdout)
        self.assertTrue(self.gone_within(tree), "a session start left the merged tree standing")
        self.settle_children()
        self.assert_salvaged(tree)
        self.assertFalse(calls.exists(), f"claude was run: {calls.read_text() if calls.exists() else ''}")


if __name__ == "__main__":
    unittest.main()
