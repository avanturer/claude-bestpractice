"""Card 0165: `claude-bp rules --probe` reads a `Read` deny rule as Claude Code does, in every shape.

code.claude.com/docs/en/permissions.md, "Where a pattern anchors" and "Special characters and `!`
negation": a single leading slash anchors at the settings file's source, so `Read(/secrets/**)` in
the founder's own settings blocks `~/.claude/secrets/**`, not the project's `secrets`; a `!`
pattern carves what it matches out of the `path` and `./path` rules listed before it in the same
file, is read from the current directory whatever follows the `!`, and cannot reopen a file under a
directory blocked as a whole (`dir/**` is what is inside `dir`, not `dir`); and on Windows a path is matched in its POSIX form, `C:\\Users\\alice`
as `/c/Users/alice`. The probe read each `/path` from the project root, took a `!` pattern for a
file name to deny, and compared `C:/...` against `//c/...` rules.

The runner is stubbed where the module calls it, `_probe_one`: no real `claude -p` starts.
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

from helpers import git
from test_a_probe_reads_what_it_may_and_at_once import ProbeCase

from claude_bestpractice import rulescope
from claude_bestpractice.gitctx import resolve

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

    def test_a_carve_out_frees_a_file_its_folders_stars_deny(self) -> None:
        """Gitignore's `dir/**` matches what is inside the folder, not the folder: the file is
        reached, and Claude Code (ignore@7, its own matcher in 2.1.337) lets it be read."""
        self.deny(self.repo / ".claude/settings.json", "Read(infra/**)", f"Read(!{ENV})")
        self.assertEqual(ENV, self.probe()[0][1])

    def test_a_carve_out_cannot_reopen_a_file_in_a_blocked_folder(self) -> None:
        """The documentation's case: `secrets/**` then `!secrets/public/**` still blocks
        `secrets/public` and so every file in it; `!secrets/keep.txt` frees that file."""
        self.write("infra/secrets/keep.txt", "k\n")
        self.write("infra/secrets/public/a.txt", "a\n")
        self.commit("secrets")
        denied = ["Read(.env.example)", "Read(main.tf)", "Read(secrets/**)",
                  "Read(!infra/secrets/public/**)"]
        self.deny(self.repo / ".claude/settings.json", *denied)
        [(_shown, target, verdict)] = self.probe()
        self.assertEqual("", target)
        self.assertIn("permissions.deny", verdict)
        self.assertEqual([], self.tried)
        self.deny(self.repo / ".claude/settings.json", *denied, "Read(!infra/secrets/keep.txt)")
        self.assertEqual("infra/secrets/keep.txt", self.probe()[0][1])


class TestAPathWithGlobCharacters(ProbeCase):
    """A project, home or config dir named `re[p]o{a,b}` is a place, not a pattern: pasted into the
    glob unescaped it matched nothing, and every deny was off there."""

    def setUp(self) -> None:
        super().setUp()
        self.odd = self.tmp / "re[p]o{a,b}*?"
        git(["clone", "-q", str(self.repo), str(self.odd)], self.tmp)

    def probe(self) -> list[tuple[str, str, str]]:
        with mock.patch.object(rulescope, "_probe_one", self.runner):
            return rulescope.probe(resolve(self.odd), only="prod")

    def test_a_relative_rule_in_the_odd_project(self) -> None:
        self.deny(self.odd / ".claude/settings.json", "Read(./**/.env.*)")
        self.assertEqual(MAIN, self.probe()[0][1])

    def test_a_slash_rule_at_an_odd_config_dir(self) -> None:
        self.deny(self.odd / "settings.json", f"Read(/{ENV})")
        with mock.patch.object(rulescope, "_config_dir", return_value=self.odd):
            self.assertEqual(MAIN, self.probe()[0][1])

    def test_a_home_rule_at_an_odd_home(self) -> None:
        self.deny(self.home / "settings.json", f"Read(~/{ENV})")
        with mock.patch.object(Path, "home", return_value=self.odd):
            self.assertEqual(MAIN, self.probe()[0][1])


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


class TestAnAskIsUnanswered(ProbeCase):
    """`claude -p` has no one to answer a prompt: a Read an ask rule covers is denied there, in every
    mode, `--allowedTools Read` notwithstanding (permissions.md: deny, then ask, then allow;
    permission-modes.md, "Actions no mode auto-approves"; headless.md)."""

    def test_the_projects_ask_is_passed_over(self) -> None:
        self.deny_as("ask", self.repo / ".claude/settings.json", "Read(./**/.env.*)")
        self.assertEqual(MAIN, self.probe()[0][1])

    def test_every_match_asked_is_said_and_no_session_starts(self) -> None:
        self.deny_as("ask", self.home / "settings.json", "Read(infra/**)")
        [(_shown, target, verdict)] = self.probe()
        self.assertEqual("", target)
        self.assertIn("permissions.ask", verdict)
        self.assertEqual([], self.tried)

    def test_an_ask_on_another_tool_keeps_the_file(self) -> None:
        self.deny_as("ask", self.repo / ".claude/settings.json", "Edit(./**/.env.*)", "Bash(cat *)")
        self.assertEqual(ENV, self.probe()[0][1])

    def test_an_asks_carve_out_frees_what_it_matches(self) -> None:
        self.deny_as("ask", self.repo / ".claude/settings.json", "Read(*.example)", "Read(!.env.example)")
        self.assertEqual(ENV, self.probe()[0][1])

    def deny_as(self, key: str, settings, *patterns: str) -> None:
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(json.dumps({"permissions": {key: list(patterns)}}))


class TestTheLocalFileOfAWorktree(ProbeCase):
    """settings.md, "Where Claude Code keeps the local file in a git repository": in a worktree the
    local file is the main checkout's, its `/p` anchored at the session's own directory, and one
    left in the starting directory by a version before 2.1.211 is read beside it. On Windows, with
    the repository root at home, or a root not the founder's own, it stays beside settings.json."""

    def setUp(self) -> None:
        super().setUp()
        self.tree = self.add_worktree("wt")

    def probe(self) -> list[tuple[str, str, str]]:
        with mock.patch.object(rulescope, "_probe_one", self.runner):
            return rulescope.probe(resolve(self.tree), only="prod")

    def test_the_main_checkouts_local_file_is_read(self) -> None:
        self.deny(self.repo / ".claude/settings.local.json", "Read(.env.example)")
        self.assertEqual(MAIN, self.probe()[0][1])

    def test_its_slash_rule_is_anchored_at_the_tree(self) -> None:
        self.deny(self.repo / ".claude/settings.local.json", f"Read(/{ENV})")
        self.assertEqual(MAIN, self.probe()[0][1])

    def test_the_trees_own_local_file_is_read_beside_it(self) -> None:
        self.deny(self.tree / ".claude/settings.local.json", "Read(.env.example)")
        self.assertEqual(MAIN, self.probe()[0][1])

    def test_on_windows_it_stays_in_the_tree(self) -> None:
        self.deny(self.repo / ".claude/settings.local.json", "Read(.env.example)")
        with mock.patch.object(rulescope.hostos, "windows", return_value=True):
            self.assertEqual(ENV, self.probe()[0][1])

    def test_with_the_root_at_home_it_stays_in_the_tree(self) -> None:
        self.deny(self.repo / ".claude/settings.local.json", "Read(.env.example)")
        with mock.patch.object(Path, "home", return_value=self.repo):
            self.assertEqual(ENV, self.probe()[0][1])

    @unittest.skipUnless(hasattr(os, "getuid"), "ownership is a POSIX uid")
    def test_with_a_root_not_the_founders_it_stays_in_the_tree(self) -> None:
        self.deny(self.repo / ".claude/settings.local.json", "Read(.env.example)")
        with mock.patch.object(rulescope.os, "getuid", return_value=os.getuid() + 1):
            self.assertEqual(ENV, self.probe()[0][1])


if __name__ == "__main__":
    unittest.main()
