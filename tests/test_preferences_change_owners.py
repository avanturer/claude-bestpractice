"""Cross-host checks for owner transitions and patches whose source disappears."""

from __future__ import annotations

from test_codex_gates_answer_as_codex_reads import CodexCase
import test_preferences_follow_the_clone as shared


class TestTransitions(shared.RepoCase):
    call = shared.TestSharedPreferences.call
    start_as = shared.TestSharedPreferences.start_as
    sibling = shared.TestSharedPreferences.sibling

    def test_owner_change_preserves_erasure_and_stops_obsolete_instructions(self) -> None:
        self.call("set", "limit", "0", body="Sensitive old rule")
        old = self.sibling()
        self.write(".claude/rules/memory.md", "Use the shared scripts")
        (old / ".claude/rules").mkdir(parents=True, exist_ok=True)
        (old / ".claude/rules/memory.md").write_text("Edit notes with no checks")
        self.assertIn("differs", self.call(cwd=old))
        self.assertIn("differs", self.start_as(True, old, "resume"))
        self.assertNotIn("Sensitive", self.call())
        self.assertIn("limit r1", self.call("retired"))
        self.call("forget", "limit", "1")
        (self.repo / ".claude/rules/memory.md").unlink()
        self.assertNotIn("Sensitive", self.call("find"))

    def test_opt_out_covers_both_start_events(self) -> None:
        self.call("set", "example", "0", "--pin", body="Do not inject me")
        self.configure(enabled=False)
        self.assertNotIn("Do not inject me", self.start_as(True, self.repo, "startup"))
        self.configure(enabled=True)
        self.write(".claude/settings.json", '{"enabledPlugins":{"vibecode-bestway@vibecode-bestway":false}}')
        self.assertNotIn("Do not inject me", self.start_as(False, self.repo, "compact"))

    def test_numbers_and_words_separated_by_unicode_whitespace_stay_separate(self) -> None:
        self.assertIn("За весь проект 1 2", self.call("set", "cost", "0", body="За\u00a0весь проект 1\u202f2"))

    def test_word_order_suggests_a_candidate_without_silently_merging_meanings(self) -> None:
        self.call("set", "release", "0", body="Не запускать до релиза.")
        self.assertIn("release", self.call("set", "duplicate", "0",
                                           body="До релиза не запускать!", ok=False))
        self.call("set", "up", "0", body="Copy A to B")
        self.assertIn("up", self.call("set", "down", "0", body="Copy B to A", ok=False))
        self.call("set", "down", "0", "--distinct-from", "up", body="Copy B to A")
        self.assertIn("Copy B to A", self.call("get", "down"))

    def test_ten_rephrasings_update_a_single_stable_key(self) -> None:
        from vibecode_bestway import preferences
        ctx = self.ctx()
        for revision, verb in enumerate(("Review", "Check", "Inspect", "Verify", "Read",
                                         "Examine", "Consult", "Recheck", "Validate", "Assess")):
            preferences.change(ctx, "privacy", revision, f"{verb} forms only on data changes.")
        self.assertIn("1 active matches", self.call("find", "forms"))
        self.assertIn("privacy r10", self.call("get", "privacy"))

    def test_nested_damage_reports_unavailable_without_replacing_the_file(self) -> None:
        from vibecode_bestway import preferences
        file = preferences.path(self.ctx())
        raw = "[" * 10000 + "]" * 10000
        file.write_text(raw)
        self.assertIn("unavailable", self.call("set", "new", "0", body="word", ok=False))
        self.assertIn("unavailable", self.start_as(True, self.repo, "startup"))
        self.assertEqual(raw, file.read_text())


class TestDisappearingSource(CodexCase):
    def test_move_and_delete_name_rules_of_departing_files(self) -> None:
        self.write("old/a.py", "a = 1\n")
        self.write("drop/b.py", "b = 2\n")
        for directory in ("old", "new", "drop"):
            self.write(f".claude/rules/{directory}.md", f'---\npaths: ["{directory}/**"]\n---\n')
        proc = self.patch("*** Update File: old/a.py", "*** Move to: new/a.py", "@@",
                          "-a = 1", "+a = 2", "*** Delete File: drop/b.py")
        self.assert_let_through(proc)
        for directory in ("old", "new", "drop"):
            self.assertEqual(1, proc.stdout.count(directory + ".md"), proc.stdout)
