"""The founder's global defaults, held by the plugin in ~/.claude/settings.json (decision 0117).

The plugin writes only its own keys, once over what was there before (kept for a rollback), and
afterwards never over a value somebody else set: that is reported instead.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN  # noqa: F401  (sandbox HOME before anything reads it)

from claude_bestpractice import globalsettings as gs


class SettingsCase(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        patcher = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "",
                                               "CLAUDE_PLUGIN_DATA": str(self.home / "data")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.file = self.home / ".claude" / "settings.json"
        self.file.parent.mkdir(parents=True)

    def settings(self) -> dict:
        return json.loads(self.file.read_text(encoding="utf-8"))

    def given(self, settings: dict) -> None:
        self.file.write_text(json.dumps(settings), encoding="utf-8")

    def apply(self, mirrors: list[Path] | None = None) -> gs.Applied:
        return gs.apply(home=self.home, mirrors=mirrors or [])


class TestTheFirstApply(SettingsCase):
    def test_the_plugins_values_replace_whatever_was_there(self):
        self.given({"theme": "dark", "effortLevel": "xhigh",
                    "modelSettings": {"claude-opus-5-5": {"effortLevel": "low"},
                                      "claude-haiku-5-5": {"effortLevel": "low"}},
                    "env": {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "60", "OTHER": "1"}})
        applied = self.apply()
        got = self.settings()
        self.assertEqual("medium", got["modelSettings"]["claude-opus-5-5"]["effortLevel"])
        self.assertEqual("high", got["modelSettings"]["claude-fable-5-2"]["effortLevel"])
        self.assertEqual(600_000, got["autoCompactWindow"])
        self.assertEqual("xhigh", got["maxEffortLevel"])
        self.assertEqual({"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "", "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "",
                          "CLAUDE_CODE_SUBAGENT_MODEL": "opus", "CLAUDE_CODE_SUBAGENT_EFFORT": "high",
                          "OTHER": "1"}, got["env"])
        # Nobody else's keys are touched.
        self.assertEqual("dark", got["theme"])
        self.assertEqual("xhigh", got["effortLevel"])
        self.assertEqual("low", got["modelSettings"]["claude-haiku-5-5"]["effortLevel"])
        self.assertTrue(applied.changed)

    def test_a_missing_file_is_made(self):
        self.apply()
        self.assertEqual(600_000, self.settings()["autoCompactWindow"])

    def test_a_second_apply_writes_nothing(self):
        self.apply()
        before = self.file.stat().st_mtime_ns
        applied = self.apply()
        self.assertEqual([], applied.changed)
        self.assertEqual(before, self.file.stat().st_mtime_ns)

    def test_a_file_that_does_not_parse_is_left_alone_and_said(self):
        self.file.write_text("{ not json", encoding="utf-8")
        applied = self.apply()
        self.assertEqual("{ not json", self.file.read_text(encoding="utf-8"))
        self.assertTrue(applied.unreadable)


class TestAfterwards(SettingsCase):
    def test_a_value_somebody_set_since_is_kept_and_reported(self):
        """`/effort` saves itself here, and the founder's choice is theirs."""
        self.apply()
        got = self.settings()
        got["modelSettings"]["claude-fable-5-2"]["effortLevel"] = "xhigh"
        self.given(got)
        applied = self.apply()
        self.assertEqual("xhigh", self.settings()["modelSettings"]["claude-fable-5-2"]["effortLevel"])
        self.assertIn("modelSettings.claude-fable-5-2.effortLevel", [key for key, _ in applied.kept])

    def test_a_key_removed_since_is_put_back(self):
        self.apply()
        got = self.settings()
        del got["autoCompactWindow"]
        self.given(got)
        self.apply()
        self.assertEqual(600_000, self.settings()["autoCompactWindow"])

    def test_the_line_says_what_was_set_once_and_what_was_kept_once(self):
        self.given({"maxEffortLevel": "max"})
        first = gs.line(self.apply())
        self.assertIn("rollback", first)
        got = self.settings()
        got["maxEffortLevel"] = "max"
        self.given(got)
        kept = gs.line(self.apply())
        self.assertIn("maxEffortLevel", kept)
        self.assertEqual("", gs.line(self.apply()))


class TestRollback(SettingsCase):
    def test_every_value_goes_back_to_what_it_was(self):
        original = {"modelSettings": {"claude-opus-5-5": {"effortLevel": "low"}},
                    "env": {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "60"}, "theme": "dark"}
        self.given(original)
        self.apply()
        gs.rollback(home=self.home)
        self.assertEqual(original, self.settings())

    def test_after_a_rollback_nothing_is_applied_again(self):
        """The founder's way out has to stay out."""
        self.apply()
        gs.rollback(home=self.home)
        self.apply()
        self.assertNotIn("autoCompactWindow", self.settings())


class TestTheWindowsSide(SettingsCase):
    def test_a_mirror_gets_the_same_values(self):
        mirror = self.home / "win" / ".claude" / "settings.json"
        mirror.parent.mkdir(parents=True)
        mirror.write_text("{}", encoding="utf-8")
        self.apply(mirrors=[mirror])
        self.assertEqual(600_000, json.loads(mirror.read_text(encoding="utf-8"))["autoCompactWindow"])

    def test_a_sandbox_home_finds_no_mirror(self):
        """Only the account's own home under WSL has a Windows side: a test's HOME must never
        reach the founder's real C:\\Users settings."""
        self.assertEqual([], gs.mirrors_for(self.home))


class TestTheModelNewChatsOpenOn(SettingsCase):
    def test_a_pick_saved_by_model_is_named_once(self):
        """`/model` saves the pick as every new chat's model: said, never undone, since the file is
        read live and another chat may be running on it."""
        self.given({"model": "fable"})
        text = gs.line(self.apply())
        self.assertIn("fable", text)
        self.assertNotIn("fable", gs.line(self.apply()))
        self.assertEqual("fable", self.settings()["model"])

    def test_opus_says_nothing(self):
        self.given({"model": "opus"})
        self.apply()
        self.assertNotIn("new chats open", gs.line(self.apply()))


if __name__ == "__main__":
    unittest.main()
