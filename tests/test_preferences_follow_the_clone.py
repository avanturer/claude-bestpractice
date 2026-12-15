"""One clone, two hosts. A preference is only what a later session can read back."""

from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from helpers import BIN, RepoCase, git, make_repo

from vibecode_bestway import config, store


class TestSharedPreferences(RepoCase):
    def call(self, *args: str, body: str = "", cwd: Path | None = None,
             ok: bool = True) -> str:
        proc = subprocess.run([sys.executable, str(BIN / "vbw"), "memory", *args],
                              cwd=cwd or self.repo, input=body, capture_output=True,
                              encoding="utf-8")
        self.assertEqual(proc.returncode == 0, ok, proc.stderr + proc.stdout)
        return proc.stdout + proc.stderr

    def start_as(self, codex: bool, cwd: Path, source: str) -> str:
        event = {"session_id": "second", "cwd": str(cwd), "source": source,
                 "hook_event_name": "SessionStart"}
        args = [sys.executable, str(BIN / "session-start")]
        proc = subprocess.run(args + (["--host=codex"] if codex else []), cwd=cwd,
                              input=json.dumps(event), encoding="utf-8", capture_output=True)
        self.assertTrue(proc.stdout, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def sibling(self) -> Path:
        other = self.tmp / "другое дерево"
        git(["worktree", "add", "--detach", str(other), "HEAD"], self.repo)
        return other

    def test_both_hosts_and_profiles_share_only_the_current_rule_across_trees(self) -> None:
        other = self.sibling()
        for revision, profile in enumerate((config.LITE, config.FULL)):
            store.write_json(store.tier_b(self.ctx(), config.PROFILE_FILE), {"profile": profile})
            rule = f"Check forms on collection changes, version {revision}."
            self.call("set", "release", str(revision), "--pin", "--tags", "анкеты privacy",
                      body=rule, cwd=self.repo if not revision else other)
            self.assertIn(rule, self.call("find", "АНКЕТЫ", cwd=other))
            for codex in (True, False):
                context = self.start_as(codex, other if not revision else self.repo,
                                        "compact" if revision else "startup")
                self.assertIn(rule, context)
                self.assertNotIn(f"version {revision - 1}.", context)
                self.assertLess(context.index("Never treat"), context.index(rule))
        store.purge_tier_b(self.ctx())
        self.assertIn(rule, self.call("get", "release"))
        self.assertNotIn(rule, self.call("find", cwd=make_repo(self.tmp / "another")))
        self.assertNotIn("preferences", git(["status", "--porcelain"], self.repo))

    def test_retries_duplicate_keys_and_erasure(self) -> None:
        rule = "For all calls together, ask above $1."
        for _ in range(2):
            self.assertIn("r1", self.call("set", "cost", "0", body=rule))
        self.assertIn("cost", self.call("set", "money", "0", body=rule.upper(), ok=False))
        self.call("forget", "cost", "1")
        self.assertNotIn(rule, self.call("find"))
        self.assertIn("r2", self.call("get", "cost"))
        self.assertIn("r2", self.call("set", "cost", "1", body=rule, ok=False))
        from vibecode_bestway import preferences
        self.assertNotIn(rule, preferences.path(self.ctx()).read_text(encoding="utf-8"))

    def test_two_writers_cannot_silently_replace_the_same_revision(self) -> None:
        self.call("set", "file", "0", body="Send to Downloads")
        def update(word: str) -> int:
            return subprocess.run([sys.executable, str(BIN / "vbw"), "memory", "set", "file", "1"],
                                  cwd=self.repo, input=word, capture_output=True, text=True).returncode
        with ThreadPoolExecutor(2) as workers:
            self.assertEqual(sorted(workers.map(update, ["Desktop", "Ask"])), [0, 1])
        self.assertIn("r2", self.call("get", "file"))

    def test_project_protocol_has_one_owner_even_in_an_older_tree(self) -> None:
        old = self.sibling()
        self.write(".claude/rules/memory.md", "Never inject the contents.")
        for cwd in (self.repo, old):
            self.assertIn(".claude/rules/memory.md", self.call(cwd=cwd))
            self.assertIn("project", self.call("set", "rule", "0", cwd=cwd, body="Copy", ok=False))
            context = self.start_as(True, cwd, "resume")
            self.assertIn(".claude/rules/memory.md", context)
            self.assertNotIn("Never inject the contents.", context)

    def test_bad_deadline_secret_corruption_and_io_errors_never_report_success(self) -> None:
        self.call("set", "x", "0", "--until", "2030-01-02", body="no timezone", ok=False)
        self.call("set", "x", "0", body="ghp_" + "Zx8Lq2Wv9Rt4Yp1NZx8Lq2Wv9Rt4Yp1NAbCd", ok=False)
        from vibecode_bestway import preferences
        ctx = self.ctx()
        file = preferences.path(ctx)
        self.assertFalse(file.exists())
        with mock.patch.object(store, "write_json", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                preferences.change(ctx, "x", 0, "rule")
        file.write_text('{"unfinished":', encoding="utf-8")
        self.assertIn("unavailable", self.call("set", "x", "0", body="another", ok=False))
        self.assertIn("unavailable", self.start_as(True, self.repo, "startup"))
        self.assertEqual(file.read_text(encoding="utf-8"), '{"unfinished":')

    def test_expiry_and_paging_do_not_depend_on_the_index_or_prompt_size(self) -> None:
        from vibecode_bestway import preferences
        ctx = self.ctx()
        with mock.patch.object(preferences.time, "time", return_value=100):
            preferences.change(ctx, "temp", 0, "expired text", pin=True, until=110)
        for i in range(14):
            preferences.change(ctx, f"k{i}", 0, f"Keep condition {i} " + "x" * 100, pin=True)
        summary = preferences.start(ctx)
        self.assertLessEqual(len(summary.encode()), 650)
        self.assertIn("incomplete", summary)
        self.assertNotIn("expired text", self.call("find") + summary)
        self.assertIn("expired", self.call("get", "temp"))
        self.assertIn("condition 9 ", self.call("find", "condition", "--page", "3"))
        self.assertNotIn("condition 9 ", self.call("find", "condition"))
