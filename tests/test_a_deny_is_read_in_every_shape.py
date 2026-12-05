"""Card 0165: `claude-bp rules --probe` reads a `Read` deny rule as Claude Code does, in every shape.

code.claude.com/docs/en/permissions.md, "Where a pattern anchors" and "Special characters and `!`
negation": a single leading slash anchors at the settings file's source, so `Read(/secrets/**)` in
the founder's own settings blocks `~/.claude/secrets/**`, not the project's `secrets`; a `!`
pattern carves what it matches out of the `path` and `./path` rules listed before it in the same
file, is read from the current directory whatever follows the `!`, and cannot reopen a file under a
directory blocked as a whole; and on Windows a path is matched in its POSIX form, `C:\\Users\\alice`
as `/c/Users/alice`. The probe read each `/path` from the project root, took a `!` pattern for a
file name to deny, and compared `C:/...` against `//c/...` rules.

The runner is stubbed where the module calls it, `_probe_one`: no real `claude -p` starts.
"""

from __future__ import annotations

import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

from test_a_probe_reads_what_it_may_and_at_once import ProbeCase

from claude_bestpractice import rulescope

ENV, MAIN = "infra/.env.example", "infra/main.tf"


class TestASlashIsAnchoredAtItsSource(ProbeCase):
    def test_the_founders_slash_rule_is_anchored_at_the_config_dir(self) -> None:
        self.deny(self.home / "settings.json", f"Read(/{ENV})")
        self.assertEqual(ENV, self.probe()[0][1])

    def test_the_founders_slash_rule_blocks_under_the_config_dir(self) -> None:
        """The probe runs where the config dir is the project, so the anchor is seen to bite."""
        self.deny(self.repo / "settings.json", f"Read(/{ENV})")
        with mock.patch.object(rulescope, "_config_dir", return_value=self.repo):
            self.assertEqual(MAIN, self.probe()[0][1])

    def test_the_projects_slash_rule_is_anchored_at_the_project(self) -> None:
        self.deny(self.repo / ".claude/settings.json", f"Read(/{ENV})")
        self.assertEqual(MAIN, self.probe()[0][1])


class TestACarveOut(ProbeCase):
    def test_a_carve_out_frees_what_it_matches(self) -> None:
        """The documentation's own case: `Read(*.env)` then `Read(!sample.env)`."""
        self.deny(self.repo / ".claude/settings.json", "Read(*.example)", "Read(!.env.example)")
        self.assertEqual(ENV, self.probe()[0][1])

    def test_a_carve_out_frees_a_file_every_other_match_of_is_denied(self) -> None:
        self.deny(self.repo / ".claude/settings.json",
                  "Read(main.tf)", "Read(.env.*)", "Read(!.env.example)")
        self.assertEqual([(".claude/rules/prod.md", ENV, "loaded")], self.probe())

    def test_a_carve_out_listed_first_carves_nothing(self) -> None:
        self.deny(self.repo / ".claude/settings.json", "Read(!.env.example)", "Read(*.example)")
        self.assertEqual(MAIN, self.probe()[0][1])

    def test_a_carve_out_is_read_from_the_current_directory(self) -> None:
        self.deny(self.repo / ".claude/settings.json", "Read(.env.example)", f"Read(!/{ENV})")
        self.assertEqual(ENV, self.probe()[0][1])

    def test_a_carve_out_reaches_no_anchored_rule(self) -> None:
        self.deny(self.repo / ".claude/settings.json", f"Read(/{ENV})", "Read(!.env.example)")
        self.assertEqual(MAIN, self.probe()[0][1])
        self.deny(self.home / "settings.json", f"Read(//{self.repo.resolve().as_posix().lstrip('/')}/{ENV})",
                  f"Read(!{ENV})")
        self.deny(self.repo / ".claude/settings.json")
        self.assertEqual(MAIN, self.probe()[0][1])

    def test_a_carve_out_reaches_no_other_file(self) -> None:
        self.deny(self.repo / ".claude/settings.json", "Read(.env.example)")
        self.deny(self.repo / ".claude/settings.local.json", "Read(!.env.example)")
        self.assertEqual(MAIN, self.probe()[0][1])

    def test_a_carve_out_cannot_reopen_a_file_in_a_blocked_folder(self) -> None:
        self.deny(self.repo / ".claude/settings.json", "Read(infra/**)", f"Read(!{ENV})")
        [(_shown, target, verdict)] = self.probe()
        self.assertEqual("", target)
        self.assertIn("permissions.deny", verdict)
        self.assertEqual([], self.tried)


class TestWindowsPaths(ProbeCase):
    """A drive path is matched as `/c/...`: the documentation's `//c/**/.env` reaches it."""

    def setUp(self) -> None:
        super().setUp()
        places = {self.repo: r"C:\Users\alice\repo", Path.home(): r"C:\Users\alice",
                  self.home: r"C:\Users\alice\.claude"}
        on_windows = {str(Path(where)): PureWindowsPath(windows) for where, windows in places.items()}
        resolve = rulescope.hostos.resolve
        self.resolved = lambda path: on_windows.get(str(Path(path))) or resolve(path)

    def probe(self) -> list[tuple[str, str, str]]:
        ctx = self.ctx()
        with mock.patch.object(rulescope.hostos, "resolve", self.resolved), \
                mock.patch.object(rulescope, "_probe_one", self.runner):
            return rulescope.probe(ctx, only="prod")

    def test_an_absolute_rule_on_the_drive(self) -> None:
        self.deny(self.repo / ".claude/settings.json", f"Read(//c/Users/alice/repo/{ENV})")
        self.assertEqual(MAIN, self.probe()[0][1])

    def test_a_rule_across_the_drive(self) -> None:
        self.deny(self.home / "settings.json", "Read(//c/**/.env.*)")
        self.assertEqual(MAIN, self.probe()[0][1])

    def test_a_home_rule(self) -> None:
        self.deny(self.home / "settings.json", f"Read(~/repo/{ENV})")
        self.assertEqual(MAIN, self.probe()[0][1])


if __name__ == "__main__":
    unittest.main()
