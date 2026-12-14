"""Card 0326. Restoring even one stale access setting can undo a newer restriction."""

from __future__ import annotations

import json

from test_codex_installs_without_a_click import CodexInstallCase

from vibecode_bestway import codexinstall

LEGACY = {"approval_policy": "on-request", "approvals_reviewer": "auto_review", "sandbox_mode": "workspace-write"}
FULL = {"approval_policy": "never", "approvals_reviewer": "user", "sandbox_mode": "danger-full-access"}
STRICT = {"approval_policy": "untrusted", "approvals_reviewer": "user", "sandbox_mode": "read-only"}
LIMIT = "model_auto_compact_token_limit"
SAVED = {key: {"value": value} for key, value in FULL.items()}


class TestCodexAccess(CodexInstallCase):
    def legacy(self, current: dict[str, object], **changes: object) -> None:
        self.config(current)
        self.codex_home.mkdir(parents=True, exist_ok=True)
        record = {"pending": False, "written": LEGACY, "before": SAVED, **changes}
        (self.codex_home / codexinstall.HELD).write_text(json.dumps(record), encoding="utf-8")

    def refresh(self) -> None:
        done = codexinstall.hold([], str(self.bin / "codex"), home=self.home, timeout=30)
        self.assertTrue(done["ok"], done["said"])

    def uninstall(self) -> None:
        done = codexinstall.remove(home=self.home, timeout=30)
        self.assertTrue(done["ok"], done["said"])

    def test_explicit_install_keeps_full_access_and_later_user_choices(self) -> None:
        self.config(FULL)
        installed = self.sync(explicit=True)
        self.assertTrue(installed["ok"], installed["said"])
        current = self.config()
        self.assertEqual(FULL, {key: current.get(key) for key in FULL})

        changed = {**current, **STRICT}
        del changed["approvals_reviewer"]
        self.config(changed)
        for explicit in (False, True):
            synced = self.sync(explicit=explicit)
            self.assertTrue(synced["ok"], synced["said"])
            self.assertEqual(changed, self.config())
        self.uninstall()
        self.assertEqual({key: value for key, value in STRICT.items() if key != "approvals_reviewer"}, self.config())

    def test_native_defaults_and_restrictions_need_no_plugin_settings(self) -> None:
        for choices in ({}, STRICT, {"profiles": {"work": FULL}, "profile": "work"}):
            self.config(choices)
            self.refresh()
            self.assertEqual(choices, self.config())

    def test_an_unchanged_override_is_released_once(self) -> None:
        matching_policy = {"approval_policy": "on-request", "sandbox_mode": "read-only"}
        for original, written in ((FULL, LEGACY), ({}, {**LEGACY, LIMIT: 400000}), (matching_policy, LEGACY)):
            before = {key: {"value": original[key]} if key in original else {}
                      for key in written if original.get(key) != written[key]}
            for direct in (True, False):
                self.legacy(written, written=written, before=before)
                if direct:
                    self.uninstall()
                    self.assertEqual(original, self.config())
                    continue
                self.refresh()
                self.assertEqual(original, self.config())
                self.config(LEGACY)
                self.refresh()
                self.uninstall()
                self.assertEqual(LEGACY, self.config())

    def test_one_edit_or_deletion_protects_the_whole_access_choice(self) -> None:
        for key in LEGACY:
            for replacement in (STRICT[key], None):
                current = LEGACY.copy()
                if replacement is None:
                    del current[key]
                else:
                    current[key] = replacement
                self.legacy(current)
                self.refresh()
                self.assertEqual(current, self.config())
                self.config(LEGACY)
                self.refresh()
                self.uninstall()
                self.assertEqual(LEGACY, self.config())

    def test_direct_removal_keeps_edits_even_when_restoring_the_compaction_limit(self) -> None:
        for written in (LEGACY, {**LEGACY, LIMIT: 400000}):
            for current in ({**LEGACY, "approval_policy": "untrusted"},
                            {key: value for key, value in LEGACY.items() if key != "sandbox_mode"}):
                self.legacy({**current, LIMIT: 400000}, written=written, before={**SAVED, LIMIT: {"value": 600000}})
                self.uninstall()
                self.assertEqual({**current, LIMIT: 600000}, self.config())

    def test_unproven_records_cannot_replay_access_or_arbitrary_settings(self) -> None:
        current = {**LEGACY, "model": "chosen"}
        for changes in ({"pending": True}, {"pending": None}, {"rolled_back": True},
                        {"written": {"sandbox_mode": "workspace-write"}},
                        {"written": {**LEGACY, "approval_policy": "never"}},
                        {"before": {**SAVED, "approvals_reviewer": {"unknown": "user"}}},
                        {"before": {**SAVED, "sandbox_mode": {"value": 42}}},
                        {"before": {**SAVED, "model": {"value": "other"}}}):
            for direct in (True, False):
                self.legacy(current, **changes)
                if not direct:
                    self.refresh()
                    self.assertEqual(current, self.config())
                self.uninstall()
                self.assertEqual(current, self.config())
