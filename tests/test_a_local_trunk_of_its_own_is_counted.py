"""A local trunk with commits GitHub's lacks is told by its own count, not its lag (card 0172).

The frozen case has one commit each way, so "1 commit" is said by the lag alone, and a follow
that skipped the ahead check and let git refuse the fast-forward still passed it.
"""

from __future__ import annotations

from test_the_local_trunk_follows_a_merge import AMergeOnGitHub


class TestATrunkOfItsOwn(AMergeOnGitHub):
    def test_two_commits_of_its_own_are_counted_and_nothing_is_merged(self):
        self.the_chat()
        for rel in ("src/mine.py", "src/also_mine.py"):
            self.write(rel, "mine = 1\n")
            mine = self.commit(f"only in this clone: {rel}")

        said = self.merged()

        self.assertEqual(mine, self.at("main"))
        self.assertIn("2 commit(s) of its own", said)
        self.assertIn("1 commit(s) behind", said)
