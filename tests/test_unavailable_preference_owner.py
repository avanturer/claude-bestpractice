"""Only an absent protocol permits fallback to personal preferences."""

from __future__ import annotations

import os
from pathlib import Path
from unittest import mock

import test_preferences_follow_the_clone as shared

from vibecode_bestway import preferences


class TestUnknownOwner(shared.RepoCase):
    call = shared.TestSharedPreferences.call
    start_as = shared.TestSharedPreferences.start_as

    def test_case_can_change_a_unit_or_path(self) -> None:
        self.call("set", "bits", "0", body="Limit 1 Mb")
        self.assertIn("bits", self.call("set", "bytes", "0", body="Limit 1 MB", ok=False))
        self.call("set", "bytes", "0", "--distinct-from", "bits", body="Limit 1 MB")
        self.assertIn("Limit 1 MB", self.call("get", "bytes"))
        self.call("set", "same", "0", "--distinct-from", "bits", body="Limit 1 Mb", ok=False)

    def test_denied_metadata_is_not_an_absent_owner(self) -> None:
        ctx = self.ctx()
        preferences.change(ctx, "old", 0, "hidden personal rule", pin=True)
        owner = self.write(preferences.OWNER, "Use project memory")
        before = preferences.path(ctx).read_bytes()
        original = os.stat

        def denied(file: Path | str | int, *, dir_fd: int | None = None,
                   follow_symlinks: bool = True) -> os.stat_result:
            if str(file) == str(owner):
                raise PermissionError("private")
            return original(file, dir_fd=dir_fd, follow_symlinks=follow_symlinks)

        with mock.patch.object(os, "stat", denied):
            self.assertIn("unavailable", preferences.start(ctx))
            with self.assertRaises((OSError, ValueError)):
                preferences.change(ctx, "second", 0, "second rule")
        self.assertEqual(preferences.path(ctx).read_bytes(), before)

    def test_unreadable_owner_still_allows_erasure_without_exposing_content(self) -> None:
        self.call("set", "old", "0", "--pin", body="hidden personal rule")
        self.write(preferences.OWNER, " ")
        self.assertIn("unavailable", self.start_as(True, self.repo, "startup"))
        answer = self.call("retired")
        self.assertIn("old r1", answer)
        self.assertIn("unavailable", answer)
        self.assertNotIn("hidden personal rule", answer)
        self.call("forget", "old", "1")
        self.assertNotIn("hidden personal rule", preferences.path(self.ctx()).read_text())
