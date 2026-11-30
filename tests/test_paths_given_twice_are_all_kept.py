"""Every file a card is given on its command line is on the card.

An end-to-end checkup's session wrote `claude-bp-plan update 0001 --paths .env.example
app/settings.py tests/test_settings.py …` and was refused "unrecognized arguments"; another gave
`--paths` twice and the card kept only the last value, without a word. The card's files are what
the drift gate measures and what a sibling reads to decide what is safe to touch, so a file
dropped there is a false board.
"""

from __future__ import annotations

import subprocess
import sys

from helpers import BIN, RepoCase

from claude_bestpractice import plan


class TestEveryPathGivenIsKept(RepoCase):
    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "claude-bp-plan"), *args],
                              capture_output=True, text=True, cwd=str(self.repo), timeout=120)

    def paths_of(self, task_id: str) -> list[str]:
        return plan.find(self.ctx(), task_id).paths

    def test_add_keeps_paths_given_twice(self):
        made = self.cli("add", "slug helper", "--paths", "src/slug.ts", "--paths", "tests/slug.test.ts")
        self.assertEqual(made.returncode, 0, made.stderr)
        self.assertEqual(self.paths_of("0001"), ["src/slug.ts", "tests/slug.test.ts"])

    def test_add_takes_several_values_after_one_flag(self):
        made = self.cli("add", "slug helper", "--paths", "src/slug.ts", "tests/slug.test.ts",
                        "--done-when", "the slug test passes")
        self.assertEqual(made.returncode, 0, made.stderr)
        self.assertEqual(self.paths_of("0001"), ["src/slug.ts", "tests/slug.test.ts"])

    def test_comma_lists_and_repeats_merge_without_duplicates(self):
        made = self.cli("add", "slug helper", "--paths", "src/slug.ts,src/index.ts",
                        "--paths", "src/slug.ts", "tests/slug.test.ts")
        self.assertEqual(made.returncode, 0, made.stderr)
        self.assertEqual(self.paths_of("0001"),
                         ["src/slug.ts", "src/index.ts", "tests/slug.test.ts"])

    def test_update_replaces_with_every_path_given(self):
        self.cli("add", "slug helper", "--paths", "README.md")
        amended = self.cli("update", "0001", "--paths", ".env.example", "app/settings.py",
                           "--paths", "tests/test_settings.py")
        self.assertEqual(amended.returncode, 0, amended.stderr)
        self.assertEqual(self.paths_of("0001"),
                         [".env.example", "app/settings.py", "tests/test_settings.py"])

    def test_update_without_paths_keeps_the_cards_files(self):
        self.cli("add", "slug helper", "--paths", "src/slug.ts")
        self.cli("update", "0001", "--done-when", "the slug test passes")
        self.assertEqual(self.paths_of("0001"), ["src/slug.ts"])

    def test_park_keeps_paths_given_twice(self):
        parked = self.cli("park", "slug helper", "--paths", "src/slug.ts", "--paths",
                          "tests/slug.test.ts", "--note",
                          "the helper lowercases and the test pins the unicode cases; "
                          "nothing was ruled out yet and the test file is where it starts")
        self.assertEqual(parked.returncode, 0, parked.stderr + parked.stdout)
        self.assertEqual(self.paths_of("0001"), ["src/slug.ts", "tests/slug.test.ts"])
