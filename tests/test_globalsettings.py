"""The founder's global defaults, held by the plugin in ~/.claude/settings.json (decision 0117).

The plugin writes only its own keys, over what was there before (kept for a rollback), and puts
its value back over one somebody set since, saying so once; a project's own settings are only said.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, RepoCase  # (sandbox HOME before anything reads it)

from vibecode_bestway import config, formerly
from vibecode_bestway import globalsettings as gs


class SettingsCase(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        patcher = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "",
                                               "CLAUDE_PLUGIN_DATA": str(self.home / "data")})
        patcher.start()
        self.addCleanup(patcher.stop)
        owner = mock.patch.object(gs, "founders_machine", return_value=True)
        owner.start()
        self.addCleanup(owner.stop)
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
        self.assertEqual(400_000, got["autoCompactWindow"])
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
        self.assertEqual(400_000, self.settings()["autoCompactWindow"])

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
    def test_a_value_somebody_set_since_is_written_back_and_said_once(self):
        """The plugin's values win (13.12): `/effort` or a hand edit kept for the whole chat let a
        600k ceiling beat 400k and the main session never compacted."""
        self.apply()
        got = self.settings()
        got["modelSettings"]["claude-fable-5-2"]["effortLevel"] = "xhigh"
        self.given(got)
        applied = self.apply()
        self.assertEqual("high", self.settings()["modelSettings"]["claude-fable-5-2"]["effortLevel"])
        self.assertIn(("modelSettings.claude-fable-5-2.effortLevel", "xhigh"), applied.put_back)
        self.assertIn('over "xhigh"', gs.line(applied))
        got = self.settings()
        got["modelSettings"]["claude-fable-5-2"]["effortLevel"] = "xhigh"
        self.given(got)
        applied = self.apply()
        self.assertEqual("high", self.settings()["modelSettings"]["claude-fable-5-2"]["effortLevel"])
        self.assertEqual([], applied.put_back)

    def test_a_per_model_override_in_the_held_file_is_written_back(self):
        """Real City: modelSettings.claude-fable-5-2.autoCompactWindow 600000 beat the plugin's
        400000 for the whole chat."""
        self.apply()
        got = self.settings()
        got["modelSettings"]["claude-fable-5-2"]["autoCompactWindow"] = 600_000
        got["modelSettings"]["claude-haiku-5-5"] = {"maxEffortLevel": "max", "effortLevel": "low"}
        self.given(got)
        applied = self.apply()
        got = self.settings()
        self.assertEqual(400_000, got["modelSettings"]["claude-fable-5-2"]["autoCompactWindow"])
        self.assertEqual({"maxEffortLevel": "xhigh", "effortLevel": "low"}, got["modelSettings"]["claude-haiku-5-5"])
        self.assertIn(("modelSettings.claude-fable-5-2.autoCompactWindow", 600_000), applied.put_back)
        self.assertIn("400000 over 600000", gs.line(applied))

    def test_a_per_model_override_under_a_dotted_model_id_is_written_back_in_its_place(self):
        """A Bedrock model id carries dots (`us.anthropic.claude-fable-5-2`): read as a key path it
        named no entry, so its override was never written back."""
        self.apply()
        got = self.settings()
        got["modelSettings"]["us.anthropic.claude-fable-5-2"] = {"autoCompactWindow": 600_000}
        self.given(got)
        applied = self.apply()
        models = self.settings()["modelSettings"]
        self.assertEqual({"autoCompactWindow": 400_000}, models["us.anthropic.claude-fable-5-2"])
        self.assertNotIn("us", models)
        self.assertIn(("modelSettings.us.anthropic.claude-fable-5-2.autoCompactWindow", 600_000), applied.put_back)

    def test_a_key_removed_since_is_put_back(self):
        self.apply()
        got = self.settings()
        del got["autoCompactWindow"]
        self.given(got)
        self.apply()
        self.assertEqual(400_000, self.settings()["autoCompactWindow"])

    def test_a_changed_owned_value_reaches_an_install_holding_the_old_one(self):
        """3.4.0 moved the ceiling 600k -> 400k: a file still holding what the plugin wrote moves,
        one the founder set since keeps theirs and is said."""
        with mock.patch.dict(gs.OWNED, {"autoCompactWindow": 600_000}):
            self.apply()
        self.assertEqual(600_000, self.settings()["autoCompactWindow"])
        applied = self.apply()
        self.assertEqual(400_000, self.settings()["autoCompactWindow"])
        self.assertIn("autoCompactWindow", applied.changed)

        got = self.settings()
        got["autoCompactWindow"] = 700_000
        self.given(got)
        applied = self.apply()
        self.assertEqual(400_000, self.settings()["autoCompactWindow"])
        self.assertIn(("autoCompactWindow", 700_000), applied.put_back)

    def test_the_line_says_what_was_set_once_and_what_was_put_back_once(self):
        self.given({"maxEffortLevel": "max"})
        first = gs.line(self.apply())
        self.assertIn("rollback", first)
        got = self.settings()
        got["maxEffortLevel"] = "max"
        self.given(got)
        put_back = gs.line(self.apply())
        self.assertIn("maxEffortLevel", put_back)
        self.assertEqual("", gs.line(self.apply()))


class TestWhatGoesWrong(SettingsCase):
    def test_another_persons_machine_is_left_alone(self):
        """A public plugin that updates itself would rewrite strangers' settings in six hours."""
        self.given({"theme": "dark"})
        with mock.patch.object(gs, "founders_machine", return_value=False):
            self.assertEqual([], self.apply().changed)
        self.assertEqual({"theme": "dark"}, self.settings())

    def test_a_mirror_that_cannot_be_written_keeps_the_main_files_record(self):
        """Raised out of the loop, it lost the record, and every start was a first apply that
        overwrote the founder's `/effort` again without saying so."""
        mirror = self.home / "win" / ".claude" / "settings.json"
        mirror.parent.mkdir(parents=True)
        mirror.write_text("{}", encoding="utf-8")
        mirror.chmod(0o444)
        self.addCleanup(mirror.chmod, 0o644)
        applied = self.apply(mirrors=[mirror])
        self.assertIn(str(mirror), applied.unwritable)
        got = self.settings()
        got["modelSettings"]["claude-fable-5-2"]["effortLevel"] = "xhigh"
        self.given(got)
        applied = self.apply(mirrors=[mirror])
        self.assertEqual("high", self.settings()["modelSettings"]["claude-fable-5-2"]["effortLevel"])
        self.assertIn(("modelSettings.claude-fable-5-2.effortLevel", "xhigh"), applied.put_back)
        self.assertEqual("{}", mirror.read_text(encoding="utf-8"))

    def test_the_record_is_kept_beside_the_file(self):
        """The plugin's data directory goes with an uninstall."""
        self.apply()
        self.assertTrue((self.file.parent / gs.HELD).exists())

    def test_a_bom_is_read_past(self):
        self.file.write_bytes(b"\xef\xbb\xbf" + json.dumps({"theme": "dark"}).encode())
        self.apply()
        self.assertEqual("dark", self.settings()["theme"])
        self.assertEqual(400_000, self.settings()["autoCompactWindow"])

    def test_an_empty_file_is_left_for_the_next_start(self):
        """A harness that truncates before it writes leaves one for a moment."""
        self.file.write_text("", encoding="utf-8")
        self.assertEqual([], self.apply().changed)
        self.assertEqual("", self.file.read_text(encoding="utf-8"))

    def test_a_file_that_moved_under_the_write_is_not_clobbered(self):
        """`/effort` saving between the read and the rename keeps its value."""
        self.given({"theme": "dark"})
        real = gs._read
        moved = {"n": 0}

        def harness_writes_once(path):
            if path == self.file and moved["n"] == 1:
                path.write_text(json.dumps({"theme": "light"}), encoding="utf-8")
            moved["n"] += 1
            return real(path)

        with mock.patch.object(gs, "_read", side_effect=harness_writes_once):
            self.apply()
        got = self.settings()
        self.assertEqual("light", got["theme"])
        self.assertEqual(400_000, got["autoCompactWindow"])

    def test_a_project_files_override_is_only_said(self):
        """A project's settings are files the founder commits: never rewritten (product.md)."""
        project = self.home / "repo"
        (project / ".claude").mkdir(parents=True)
        written = json.dumps({"autoCompactWindow": 850000})
        (project / ".claude" / "settings.json").write_text(written, encoding="utf-8")
        text = gs.line(gs.apply(home=self.home, mirrors=[], project=project))
        self.assertIn(".claude/settings.json autoCompactWindow", text)
        self.assertEqual(written, (project / ".claude" / "settings.json").read_text(encoding="utf-8"))


class TestRollback(SettingsCase):
    def test_every_value_goes_back_to_what_it_was(self):
        original = {"modelSettings": {"claude-opus-5-5": {"effortLevel": "low"}},
                    "env": {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "60"}, "theme": "dark"}
        self.given(original)
        self.apply()
        gs.rollback(home=self.home)
        self.assertEqual(original, self.settings())

    def test_a_record_kept_under_the_3x_name_still_puts_back_what_the_first_apply_found(self):
        original = {"maxEffortLevel": "max", "theme": "dark"}
        self.given(original)
        self.apply()
        (self.file.parent / gs.HELD).rename(self.file.parent / formerly.HELD)
        self.apply()
        gs.rollback(home=self.home)
        self.assertEqual(original, self.settings())

    def test_a_rollback_after_a_put_back_restores_what_the_first_apply_found_and_stops(self):
        self.given({"modelSettings": {"claude-fable-5-2": {"autoCompactWindow": 600_000}}})
        self.apply()
        got = self.settings()
        got["maxEffortLevel"] = "max"
        self.given(got)
        self.apply()
        gs.rollback(home=self.home, mirrors=[])
        self.assertEqual({"modelSettings": {"claude-fable-5-2": {"autoCompactWindow": 600_000}}},
                         self.settings())
        self.given({"maxEffortLevel": "max"})
        self.apply()
        self.assertEqual({"maxEffortLevel": "max"}, self.settings())

    def test_after_a_rollback_nothing_is_applied_again(self):
        """The founder's way out has to stay out."""
        self.apply()
        gs.rollback(home=self.home)
        self.apply()
        self.assertNotIn("autoCompactWindow", self.settings())

    def held(self) -> dict:
        return json.loads((self.file.parent / gs.HELD).read_text(encoding="utf-8"))

    def test_a_file_that_does_not_parse_keeps_what_it_held(self):
        """Marked rolled back all the same, it lost `before` for good: nothing could ever put
        the founder's values back."""
        original = {"theme": "dark", "autoCompactWindow": 300_000}
        self.given(original)
        self.apply()
        written = self.file.read_text(encoding="utf-8")
        self.file.write_text("{ half written", encoding="utf-8")
        result = gs.rollback(home=self.home, mirrors=[])
        self.assertEqual([], result.restored)
        self.assertEqual([str(self.file)], [path for path, _ in result.not_restored])
        self.assertIn("parse", result.not_restored[0][1])
        self.assertIn("before", self.held())
        self.assertNotIn("rolled_back", self.held())
        self.file.write_text(written, encoding="utf-8")
        self.assertEqual([str(self.file)], gs.rollback(home=self.home, mirrors=[]).restored)
        self.assertEqual(original, self.settings())

    def test_a_file_that_moves_under_every_restore_is_said_and_kept(self):
        self.given({"theme": "dark"})
        self.apply()
        real = gs._replace_if_unmoved

        def harness_writes_first(path, text, settings):
            path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
            return real(path, text, settings)

        with mock.patch.object(gs, "_replace_if_unmoved", side_effect=harness_writes_first):
            result = gs.rollback(home=self.home, mirrors=[])
        self.assertEqual([], result.restored)
        self.assertIn("moved", result.not_restored[0][1])
        self.assertIn("before", self.held())
        gs.rollback(home=self.home, mirrors=[])
        self.assertEqual({"theme": "dark"}, self.settings())


class TestARaceLostIsNotAWrite(SettingsCase):
    def test_a_file_that_moves_under_every_attempt_stays_pending(self):
        """Lost three times, the apply recorded `written` as if it had landed, and every start
        after it read each founder value as one "set since the plugin wrote it": the defaults
        never landed."""
        self.given({"theme": "dark", "autoCompactWindow": 300_000})
        real = gs._replace_if_unmoved

        def harness_writes_first(path, text, settings):
            path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
            return real(path, text, settings)

        with mock.patch.object(gs, "_replace_if_unmoved", side_effect=harness_writes_first):
            applied = self.apply()
        self.assertEqual([], applied.changed)
        self.assertIn(str(self.file), applied.unwritable)
        self.assertEqual(300_000, self.settings()["autoCompactWindow"])
        record = json.loads((self.file.parent / gs.HELD).read_text(encoding="utf-8"))
        self.assertTrue(record.get("pending"), record)
        applied = self.apply()
        self.assertEqual([], applied.put_back)
        self.assertEqual(400_000, self.settings()["autoCompactWindow"])

    def test_a_later_apply_that_loses_still_says_what_it_puts_back(self):
        """Pending again after a later apply lost, the next start was a first apply, and wrote
        over the founder's `/effort` without a word."""
        self.apply()
        got = self.settings()
        got["maxEffortLevel"] = "high"
        del got["autoCompactWindow"]
        self.given(got)
        real = gs._replace_if_unmoved

        def harness_writes_first(path, text, settings):
            path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
            return real(path, text, settings)

        with mock.patch.object(gs, "_replace_if_unmoved", side_effect=harness_writes_first):
            self.apply()
        applied = self.apply()
        self.assertEqual("xhigh", self.settings()["maxEffortLevel"])
        self.assertEqual(400_000, self.settings()["autoCompactWindow"])
        self.assertIn(("maxEffortLevel", "high"), applied.put_back)


class TestARollbackIsTheFoundersWord(RepoCase):
    """`vbw settings rollback` stops every apply after it, so a session that only wants a
    held value gone could otherwise spend the founder's way out for them (decision 0006)."""

    def rollback(self) -> subprocess.CompletedProcess:
        home = Path(self.repo).parent / "home"
        (home / ".claude").mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "HOME": str(home), "CLAUDE_CONFIG_DIR": ""}
        return subprocess.run([sys.executable, str(BIN / "vbw"), "settings", "rollback"],
                              cwd=self.repo, env=env, capture_output=True, text=True, timeout=60)

    def test_refused_without_the_word(self):
        out = self.rollback()
        self.assertEqual(1, out.returncode)
        self.assertIn("global_defaults off", out.stderr)

    def test_the_word_opens_it_once(self):
        config.record_switches(self.ctx(), config.switches_in("global_defaults off"))
        self.assertEqual(0, self.rollback().returncode)
        self.assertEqual(1, self.rollback().returncode)

    def test_the_word_is_kept_when_nothing_held_could_be_put_back(self):
        """Spent before the rollback ran, it was gone while every held value stayed written."""
        claude = Path(self.repo).parent / "home" / ".claude"
        claude.mkdir(parents=True, exist_ok=True)
        (claude / "settings.json").write_text("{ half written", encoding="utf-8")
        (claude / gs.HELD).write_text(json.dumps(
            {"pending": False, "before": {"autoCompactWindow": {"value": 300_000}}}), encoding="utf-8")
        config.record_switches(self.ctx(), config.switches_in("global_defaults off"))
        out = self.rollback()
        self.assertEqual(1, out.returncode, out.stdout)
        self.assertIn(str(claude / "settings.json"), out.stderr)
        self.assertIn("parse", out.stderr)
        self.assertEqual("off", config.asked_for(self.ctx(), config.GLOBAL_DEFAULTS))


class TestTheSettingsNeedNoRepository(unittest.TestCase):
    """`vbw settings` run from a project folder that was not yet a git repository answered
    "not inside a git repository", and the founder's global defaults were not applied: they live in
    the home directory, and no repository has a say in them (decision 0117)."""

    def run_settings(self, *action: str) -> subprocess.CompletedProcess:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        home, folder = Path(scratch.name) / "home", Path(scratch.name) / "you_kassa_mcp"
        (home / ".claude").mkdir(parents=True)
        folder.mkdir()
        env = {**os.environ, "HOME": str(home), "CLAUDE_CONFIG_DIR": "",
               "GIT_CEILING_DIRECTORIES": scratch.name}
        return subprocess.run([sys.executable, str(BIN / "vbw"), "settings", *action],
                              cwd=folder, env=env, capture_output=True, text=True, timeout=60)

    def test_show_and_apply_run_outside_a_repository(self):
        for action in ((), ("show",), ("apply",)):
            with self.subTest(action=action):
                out = self.run_settings(*action)
                self.assertEqual(0, out.returncode, out.stdout + out.stderr)
                self.assertNotIn("git repository", out.stdout + out.stderr)
        self.assertIn("autoCompactWindow", self.run_settings("show").stdout)

    def test_a_rollback_outside_one_says_where_the_word_is_read(self):
        out = self.run_settings("rollback")
        self.assertEqual(1, out.returncode)
        self.assertIn("global_defaults off", out.stderr)


class TestTheWindowsSide(SettingsCase):
    def test_a_mirror_gets_the_same_values(self):
        mirror = self.home / "win" / ".claude" / "settings.json"
        mirror.parent.mkdir(parents=True)
        mirror.write_text("{}", encoding="utf-8")
        self.apply(mirrors=[mirror])
        self.assertEqual(400_000, json.loads(mirror.read_text(encoding="utf-8"))["autoCompactWindow"])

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
