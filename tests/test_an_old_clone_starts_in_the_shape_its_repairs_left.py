"""Card 0243: a clone that missed the old repairs still starts in the shape they left.

The repairs card 0243 retires ran at a clone's first session start after an upgrade. Deleted from
`migrate._REPAIRS`, they no longer run there, and `setup` fires only on `--init`, so a session
start on such a clone has to reach the same state some other way. These pass on the code before
the change, where the repairs still run, and have to pass after it. The clone is the founder's
ecup_2026_track3_release as it is today: three repairs on record, the last on 2026-08-13.
"""

from __future__ import annotations

from helpers import RepoCase, git

from claude_bestpractice import ci, config, founder, migrate, plan, store, worktree

ECUP_LEDGER = {name: {"at": "2026-08-13T15:56:36Z", "detail": "", "revision": 1}
               for name in ("0001-task-paths", "0002-quarantine-unreadable", "0003-absorb-scratch-todos")}

LEDGER = f"{store.TIER_A_DIRNAME}/plan"


class TestAStrandedCloneStartsRepaired(RepoCase):
    def an_old_shape(self):
        """Cards committed to git, a tree of ours beside the repository, our hook chained to itself."""
        card = plan.add(self.ctx(), "a card committed to git", paths=["src/app.py"], done_when="stated")
        self.commit("the ledger, committed as the founder's clone had it")
        self.assertEqual(1, len(self.tracked()), "precondition: the card is in git")
        sibling = self.repo.parent / f"{self.repo.name}-legacy"
        git(["worktree", "add", "-q", str(sibling), "-b", "feat/legacy"], self.repo)
        worktree.record(self.ctx(), "legacy", str(sibling), "feat/legacy", True, "old-session")
        # Work in it, or the start's reaper removes a tree whose session is gone before any repair.
        (sibling / "wip.py").write_text("unfinished = True\n", encoding="utf-8")
        hooks = ci.hooks_dir(self.ctx())
        for name in (ci.HOOK_NAME, ci.DISPLACED_NAME):
            hooks.mkdir(parents=True, exist_ok=True)
            (hooks / name).write_text(ci.hook_body(self.ctx()), encoding="utf-8")
            (hooks / name).chmod(0o755)
        return card, sibling

    def tracked(self) -> list[str]:
        return [line for line in git(["ls-files", LEDGER], self.repo).splitlines() if line]

    def start(self) -> None:
        proc = self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                                "source": "startup"})
        self.assertEqual(0, proc.returncode, proc.stderr[-2000:])

    def assert_repaired(self, card, sibling, hooks_too: bool = True) -> None:
        self.assertEqual([], self.tracked(), "the ledger is still in git")
        self.assertTrue(card.path.is_file(), "the card left the disk")
        self.assertFalse(sibling.exists(), "the tree is still beside the repository")
        moved = self.repo / ".claude" / "worktrees" / sibling.name
        self.assertEqual("unfinished = True\n", (moved / "wip.py").read_text(encoding="utf-8"))
        if hooks_too:
            self.assertFalse((ci.hooks_dir(self.ctx()) / ci.DISPLACED_NAME).exists(),
                             "our hook still chains itself")

    def test_the_first_start_of_a_clone_like_ecup_reaches_the_repaired_shape(self):
        store.write_json(store.tier_b(self.ctx(), migrate.LEDGER), ECUP_LEDGER)
        card, sibling = self.an_old_shape()
        self.start()
        self.assert_repaired(card, sibling)

    def test_under_lite_too(self):
        store.write_json(store.tier_b(self.ctx(), migrate.LEDGER), ECUP_LEDGER)
        store.write_json(store.tier_b(self.ctx(), "profile.json"), {"profile": "lite"})
        self.assertEqual(config.LITE, config.profile(self.ctx()))
        card, sibling = self.an_old_shape()
        self.start()
        self.assert_repaired(card, sibling)

    def test_the_first_start_begins_the_log_of_the_founders_words(self):
        """Was repair 0037: a fresh clone, no repair on record, has its log begun at its first start."""
        self.start()
        words = store.tier_b(self.ctx(), founder.WORDS)
        self.assertTrue(any(row.get("baseline") for row in store.read_jsonl(words)), "no baseline")

    def test_a_fresh_clone_of_a_trunk_that_still_commits_its_cards(self):
        """No repair on record: a new clone of a repository whose trunk has the old shape."""
        card, sibling = self.an_old_shape()
        self.start()
        self.assert_repaired(card, sibling)
