"""Card 0219, fix round (independent review of 2.31.0): the run a session start sets off reads each
tree again before it acts on it, keeps a tree any process runs in, and keeps one holding a file named
as a secret is kept.

1. `put_away_merged` listed the trees once, at its start, and then salvaged and removed each in turn: a
   session that came into a tree after the listing, or a command started there after its files moved,
   did not keep it. Each tree is now read again, with the guards of the listing, before its files move
   and right before its removal.
2. Only a process a Claude Code session started kept a tree; the removal then stopped every other one
   (a dev server the founder started in his terminal among them). The automatic run stops nothing:
   any process whose directory is in the tree keeps it. `claude-bp sweep` is unchanged.
3. Only `.env`-shaped names kept a tree from the salvage by name: `.envrc`, `credentials.json`,
   `id_rsa` and `secrets.yaml` went to Tier B unasked when the credential scan flagged nothing in them.

Synthetic fixtures only (`PutAwayCase` of the frozen card test): throwaway repositories, `sleep`.
"""

from __future__ import annotations

import os
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import session_record_for
from test_a_merged_tree_is_salvaged_on_its_own import LOG, PutAwayCase

from claude_bestpractice import sessions, worktree
from claude_bestpractice.gitctx import resolve

PROC = Path("/proc/self/cwd").exists()


def running_in(pid: int, tree: Path) -> bool:
    """Has `pid` become `sleep`, standing in `tree`?"""
    try:
        return os.readlink(f"/proc/{pid}/cwd").startswith(str(resolve(tree))) and \
            Path(f"/proc/{pid}/cmdline").read_bytes().startswith(b"sleep")
    except OSError:
        return False


class ReadAgainCase(PutAwayCase):
    def come_in(self, tree: Path, session_id: str = "s-late") -> None:
        """A chat's record in `tree`, as a session that `cd`s there writes it."""
        sessions.register(self.ctx(), session_record_for(resolve(tree), session_id, os.getpid()))

    def a_process_in(self, tree: Path, env: dict | None = None) -> subprocess.Popen:
        """`sleep` started in `tree` as the founder's terminal starts it: no session's variables."""
        plain = {key: value for key, value in os.environ.items()
                 if not key.startswith(("CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION", "CLAUDECODE"))}
        waiting = subprocess.Popen(["sleep", "300"], cwd=str(tree), env=env or plain)
        self.addCleanup(waiting.wait)
        self.addCleanup(waiting.kill)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not running_in(waiting.pid, tree):
            time.sleep(0.01)
        return waiting


class TestEachTreeIsReadAgain(ReadAgainCase):
    """Review finding 1."""

    def test_a_session_that_came_in_after_the_listing_keeps_its_tree(self):
        trees = [self.finished_tree("agent-a1"), self.finished_tree("agent-b2")]
        release = worktree._release

        def and_then_someone_comes_in(ctx, tree, *args, **kwargs):
            went = release(ctx, tree, *args, **kwargs)
            for other in trees:
                if other.exists() and other.name != Path(tree[0]).name:
                    self.come_in(other)
            return went

        with mock.patch.object(worktree, "_release", side_effect=and_then_someone_comes_in):
            worktree.put_away_merged(self.ctx())

        gone = [tree for tree in trees if not tree.exists()]
        self.assertEqual(1, len(gone), f"one tree goes before the session comes in: {gone}")
        stays = next(tree for tree in trees if tree.exists())
        self.assert_untouched(stays)

    def test_a_session_that_came_in_after_the_files_moved_keeps_the_tree(self):
        tree = self.finished_tree()
        move = worktree._move_each

        def and_then_someone_comes_in(*args, **kwargs):
            moved = move(*args, **kwargs)
            self.come_in(tree)
            return moved

        with mock.patch.object(worktree, "_move_each", side_effect=and_then_someone_comes_in):
            worktree.put_away_merged(self.ctx())

        self.assertTrue(tree.is_dir(), "a tree a session came into was removed")
        kept = [entry / "backend" / "logs" / "ci-1.log" for entry in self.entries_of(tree)]
        self.assertTrue((tree / "backend" / "logs" / "ci-1.log").is_file() or any(p.is_file() for p in kept),
                        "the log is in neither the tree nor its entry")

    def test_a_tree_nothing_changed_in_still_goes(self):
        tree = self.finished_tree()

        worktree.put_away_merged(self.ctx())

        self.assert_salvaged(tree)


@unittest.skipUnless(PROC, "reads which processes run in a tree off /proc")
class TestAnyProcessKeepsTheTree(ReadAgainCase):
    """Review finding 2: the automatic run stops no process, whoever started it."""

    def test_a_process_no_session_started_keeps_the_tree_and_runs_on(self):
        tree = self.finished_tree("a-dev-server-runs-here")
        waiting = self.a_process_in(tree)

        worktree.put_away_merged(self.ctx())

        self.assert_untouched(tree)
        self.assertIsNone(waiting.poll(), "the put-away ended a process it did not start")

    def test_a_tree_that_loses_nothing_is_kept_for_its_process_too(self):
        tree = self.in_home("nothing-to-lose")
        (tree / "app.py").write_text("ok = True\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=tree, check=True, capture_output=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm",
                        "work"], cwd=tree, check=True, capture_output=True)
        self.merge(tree.name)
        self.left_alone(tree)
        waiting = self.a_process_in(tree)

        worktree.put_away_merged(self.ctx())

        self.assertTrue(tree.is_dir(), "a tree a process runs in was removed")
        self.assertIsNone(waiting.poll(), "the put-away ended a process it did not start")

    def test_a_process_started_after_the_files_moved_keeps_the_tree(self):
        tree = self.finished_tree()
        move = worktree._move_each
        started: list[subprocess.Popen] = []

        def and_then_a_server_starts(*args, **kwargs):
            moved = move(*args, **kwargs)
            started.append(self.a_process_in(tree))
            return moved

        with mock.patch.object(worktree, "_move_each", side_effect=and_then_a_server_starts):
            worktree.put_away_merged(self.ctx())

        self.assertTrue(tree.is_dir(), "a tree a process came to run in was removed")
        self.assertIsNone(started[0].poll(), "the put-away ended a process it did not start")


class TestTheRunStopsNothingAndReadsItsOwnMove(ReadAgainCase):
    """Two paths of `_put_away` that mutation testing found unguarded."""

    def test_the_removal_never_reaches_the_stopping_path(self):
        # `_release` stops what still runs in a removed tree unless told `stop=False`; the
        # automatic run checks for processes itself and must never call that path, even with
        # nothing found there (`claude-bp sweep` does).
        tree = self.finished_tree()

        with mock.patch.object(worktree, "stop_what_ran_in", return_value=[]) as stopping, \
                mock.patch.object(worktree.hostos, "stop") as kill:
            worktree.put_away_merged(self.ctx())

        self.assert_salvaged(tree)
        stopping.assert_not_called()
        kill.assert_not_called()

    def test_files_moved_off_the_trees_top_do_not_make_it_look_touched(self):
        # Moving an entry at the tree's top level rewrites the top directory's mtime; the second
        # reading must take the tree's quiet off its HEAD and reflog alone, or the run's own move
        # keeps every such tree.
        with (self.repo / ".git" / "info" / "exclude").open("a", encoding="utf-8") as handle:
            handle.write("/run-*.log\n")
        tree = self.finished_tree("logs-at-the-top")
        (tree / "run-1.log").write_bytes(LOG)
        self.left_alone(tree)
        self.assert_named_for_its_ignored_files(tree, tree.name)
        before = tree.stat().st_mtime

        worktree.put_away_merged(self.ctx())

        entry = self.assert_salvaged(tree)
        self.assertEqual(LOG, (entry / "run-1.log").read_bytes())
        self.assertLess(before, time.time() - worktree._QUIET_SECONDS, "precondition: the top was quiet")


class TestASecretNameKeepsTheTree(ReadAgainCase):
    """Review finding 3: by name, beside the credential scan, at any depth, file or directory."""

    SHAPES = {
        "envrc": ("backend/logs/.envrc", b"export SECRET_KEY=abc123\n"),
        "credentials": ("backend/logs/credentials.json", b'{"note": "kept"}\n'),
        "ssh-key": ("backend/logs/id_rsa", b"not a key at all\n"),
        "secrets-yaml": ("backend/logs/secrets.yaml", b"name: demo\n"),
        "a-private-dir": ("backend/logs/private/notes.txt", b"plain words\n"),
        "a-keystore": ("backend/logs/release.keystore", b"plain words\n"),
    }

    def test_each_secret_shaped_name_keeps_its_tree_and_nothing_is_copied(self):
        trees = {}
        for name, (rel, body) in self.SHAPES.items():
            tree = self.finished_tree(f"with-{name}")
            (tree / rel).parent.mkdir(parents=True, exist_ok=True)
            (tree / rel).write_bytes(body)
            self.left_alone(tree)
            trees[name] = tree

        worktree.put_away_merged(self.ctx())

        for name, tree in trees.items():
            rel, body = self.SHAPES[name]
            with self.subTest(file=rel):
                self.assert_untouched(tree)
                self.assertEqual(body, (tree / rel).read_bytes())
        copied = [path for path in self.salvage.rglob("*") if path.is_file()] if self.salvage.is_dir() else []
        self.assertEqual([], copied, "something was copied to the salvage")

    def test_what_is_named_as_a_secret_is_kept(self):
        for name in (".env", ".env.local", "prod.env", ".envrc", ".dev.vars", ".netrc", ".npmrc", ".pypirc",
                     "id_rsa", "id_rsa.pub", "id_ed25519", "id_ecdsa_sk", "id_dsa", "server.pem", "tls.key",
                     "cert.p12", "cert.pfx", "app.jks", "release.keystore", "vault.kdbx", "secrets.yaml",
                     "MY_SECRET.txt", "credentials.json", "aws-Credentials", "token.txt", "password.txt",
                     "passwd", "apikey.txt", "api_key.json", "private"):
            with self.subTest(name=name):
                self.assertTrue(worktree._secret_named(name), f"{name} is not read as a secret's name")
        for name in ("ci-1.log", "app.cpython-312.pyc", "board.json", "export.bin", "monkey.txt",
                     "environment.md", "keys.txt"):
            with self.subTest(name=name):
                self.assertFalse(worktree._secret_named(name), f"{name} is read as a secret's name")

    def test_a_tree_with_plain_logs_still_goes(self):
        tree = self.finished_tree()
        self.assertEqual(LOG, (tree / "backend" / "logs" / "ci-1.log").read_bytes())

        worktree.put_away_merged(self.ctx())

        self.assert_salvaged(tree)


if __name__ == "__main__":
    unittest.main()
