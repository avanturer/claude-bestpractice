"""Card 0139: two cards merged into one release branch do not conflict in what every card writes.

Every card adds a bullet under the same `## v2.x.y` heading of CHANGELOG.md, and every card that
records a decision rewrites the tail of `.claude/rules/decisions-index.md`. Merged one after the
other into a release branch, the second always stopped on a conflict the main session resolved by
hand (three times on 04.12). The repository's own `.gitattributes` is what decides, so the
fixture repository here carries a copy of it, and the files start as they stand in this tree.
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import REPO_ROOT, git, make_repo

CHANGELOG = "CHANGELOG.md"
INDEX = ".claude/rules/decisions-index.md"


def _bullet(card: str) -> list[str]:
    return [f"- **Card {card} changed a thing** (card {card}): the first line of its bullet,",
            f"  and a second line only card {card} writes."]


class TwoCardsIntoOneRelease(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = make_repo(Path(self.tmp.name))
        attributes = REPO_ROOT / ".gitattributes"
        if attributes.exists():
            (self.repo / ".gitattributes").write_text(attributes.read_text())
        self.changelog = (REPO_ROOT / CHANGELOG).read_text().splitlines()[:40]
        self.index = (REPO_ROOT / INDEX).read_text().splitlines()
        self._write(CHANGELOG, ["# Changelog", "", "## v9.9.9", "", *self.changelog[2:]])
        self._write(INDEX, self.index)
        git(["add", "-A"], self.repo)
        git(["commit", "-qm", "release/v9.9.9 is cut"], self.repo)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write(self, rel: str, lines: list[str]) -> None:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n")

    def _lines(self, rel: str) -> list[str]:
        return (self.repo / rel).read_text().splitlines()

    def _card(self, card: str, change) -> None:
        git(["switch", "-q", "-c", f"fix/{card}", "main"], self.repo)
        change(card)
        git(["commit", "-qam", f"card {card}"], self.repo)

    def _merge_both(self) -> subprocess.CompletedProcess:
        git(["switch", "-q", "main"], self.repo)
        git(["merge", "--no-ff", "-qm", "Merge fix/a", "fix/a"], self.repo)
        return subprocess.run(["git", "merge", "--no-ff", "-m", "Merge fix/b", "fix/b"],
                              cwd=self.repo, capture_output=True, text=True, timeout=60)

    def test_two_bullets_under_one_heading_merge_whole_and_in_order(self):
        def add_bullet(card: str) -> None:
            lines = self._lines(CHANGELOG)
            at = lines.index("## v9.9.9") + 2
            self._write(CHANGELOG, [*lines[:at], *_bullet(card), *lines[at:]])

        self._card("a", add_bullet)
        self._card("b", add_bullet)
        merged = self._merge_both()

        self.assertEqual(0, merged.returncode, merged.stdout + merged.stderr)
        lines = self._lines(CHANGELOG)
        at = lines.index("## v9.9.9") + 2
        self.assertEqual([*_bullet("a"), *_bullet("b")], lines[at:at + 4])
        self.assertEqual(self.changelog[2:], lines[at + 4:])
        self.assertEqual(1, lines.count("## v9.9.9"))

    def test_two_cards_that_each_create_the_heading_leave_one(self):
        def add_heading(card: str) -> None:
            lines = self._lines(CHANGELOG)
            self._write(CHANGELOG, [*lines[:2], "## v9.9.10", "", *_bullet(card), "", *lines[2:]])

        self._card("a", add_heading)
        self._card("b", add_heading)
        merged = self._merge_both()

        self.assertEqual(0, merged.returncode, merged.stdout + merged.stderr)
        lines = self._lines(CHANGELOG)
        self.assertEqual(1, lines.count("## v9.9.10"))
        self.assertEqual(["## v9.9.10", "", *_bullet("a"), *_bullet("b"), "", "## v9.9.9"],
                         lines[2:2 + 8])

    def test_two_decisions_recorded_on_two_cards_both_stay_in_the_index(self):
        older = [n for n, line in enumerate(self.index) if line.startswith("- ... ")]

        def record(card: str) -> None:
            number = {"a": "9001", "b": "9002"}[card]
            entries = [line for line in self.index if line.startswith("- [")]
            tail = [f"- ... {int(self.index[older[0]].split()[2]) + 1} older, see `.claude/decisions/`"]
            self._write(INDEX, [*self.index[:2], *entries[1:],
                                f"- [{number}] Card {card} decided — `.claude/decisions/{number}-x.md`",
                                *tail])

        self._card("a", record)
        self._card("b", record)
        merged = self._merge_both()

        self.assertEqual(0, merged.returncode, merged.stdout + merged.stderr)
        index = "\n".join(self._lines(INDEX))
        self.assertIn("[9001] Card a decided", index)
        self.assertIn("[9002] Card b decided", index)
        self.assertNotIn("<<<<<<<", index)


if __name__ == "__main__":
    unittest.main()
