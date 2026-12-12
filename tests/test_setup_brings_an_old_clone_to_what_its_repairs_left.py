"""Card 0243: `setup` alone brings a clone that missed the old repairs to the state they left.

A repair lives 30 days from its release (decision 0168). Until now only a repair of Tier B alone
went after that; a repair of Tier A, the founder's files, git or trees stayed for good, and
`migrate._REPAIRS` kept 25 such repairs past their 30 days. Two clones on the founder's machine
never ran them: ecup recorded 3 repairs, the last on 2026-08-13, and mtc_media_direct 11, with its
cards still committed to git. A retired repair goes once `setup`, run on the clone it was written
for and on nothing else, ends that clone in the state the repair leaves. Each test here builds one
such clone, with the repairs ecup recorded and no other, runs the `setup` hook as Claude Code
does, and looks at what is on disk, in git and in the plugin's records.
"""

from __future__ import annotations

import json
import os

from helpers import REPO_ROOT, RepoCase, git

from claude_bestpractice import ci, conflicts, config, founder, hostos, migrate, plan, store, worktree

# The repairs this card retires: past their 30 days, and reproduced by `setup`.
RETIRED = (
    "0005-trees-into-the-no-prompt-zone",
    "0013-restage-ledger-moves",
    "0014-reconcile-ledger-copies",
    "0015-untrack-the-ledger",
    "0017-finish-removals-done-by-hand",
    "0019-put-back-a-config-set-aside",
    "0020-push-gate-out-of-shared-hooks",
    "0021-drop-the-hook-under-a-literal-tilde",
    "0022-unchain-a-hook-that-calls-itself",
    "0023-drop-an-empty-quarantine-block",
    "0037-begin-the-log-of-the-founders-words",
)

# Card 0247: retired because every clone on the founder's machine ran them, and they did
# nothing where they ran last (ecup on 2026-12-12, a copy of mtc_media_direct the same day).
RAN_IN_EVERY_CLONE = (
    "0001-task-paths",
    "0002-quarantine-unreadable",
    "0003-absorb-scratch-todos",
    "0011-close-shipped-cards",
    "0012-carry-worktree-tasks-home",
    "0025-carry-checkpoints-out-of-trees",
    "0026-forget-a-red-suite-that-never-ran",
    "0031-quote-the-status-line",
    "0032-restore-cards-a-pull-took",
    "0033-let-a-run-as-configured-clear-a-red-suite",
    "0034-take-the-goal-command-off-a-statement",
    "0038-unstage-what-another-tree-staged",
    "0040-name-who-paused-a-card",
    "0041-forget-a-red-suite-the-pytest-guard-left",
)

# What ecup_2026_track3_release's `migrations.json` holds: three repairs, run on 2026-08-13.
ECUP_LEDGER = {name: {"at": "2026-08-13T15:56:36Z", "detail": "", "revision": 1}
               for name in ("0001-task-paths", "0002-quarantine-unreadable", "0003-absorb-scratch-todos")}

LEDGER = f"{store.TIER_A_DIRNAME}/plan"


class AnOldClone(RepoCase):
    """A fixture repository given ecup's repair ledger, then the old shape a test builds."""

    def setUp(self) -> None:
        super().setUp()
        store.write_json(store.tier_b(self.ctx(), migrate.LEDGER), ECUP_LEDGER)

    def setup_hook(self, env: dict | None = None):
        proc = self.run_hook("setup", {"session_id": "s1", "hook_event_name": "Setup"}, env=env)
        self.assertEqual(0, proc.returncode, proc.stderr[-2000:])
        return proc

    def committed_cards(self) -> list:
        """Two cards committed to git, one in flight and one done, as mtc_media_direct has them."""
        doing = plan.add(self.ctx(), "a card in flight", paths=["src/app.py"], done_when="stated")
        done = plan.add(self.ctx(), "a card finished", paths=["src/lib.py"], done_when="stated")
        for card, state in ((doing, plan.DOING), (done, plan.DONE)):
            target = card.path.parent.parent / state / card.path.name
            target.parent.mkdir(parents=True, exist_ok=True)
            card.path.replace(target)
        self.commit("the ledger, committed as the founder's clone had it")
        cards = sorted(p for p in (self.repo / LEDGER).rglob("*.md"))
        self.assertEqual(2, len(self.tracked()), "precondition: the cards are in git")
        return cards

    def tracked(self, where=None) -> list[str]:
        return [line for line in git(["ls-files", LEDGER], where or self.repo).splitlines() if line]


class TestTheLedgerLeavesGit(AnOldClone):
    """0015 and 0013: the cards stay on disk, out of git's index, one staged deletion each."""

    def test_0015_committed_cards_leave_the_index_and_stay_on_disk(self):
        cards = self.committed_cards()
        self.setup_hook()
        self.assertEqual([], self.tracked())
        self.assertTrue(all(card.is_file() for card in cards), "a card left the disk")
        status = git(["status", "--porcelain", "--untracked-files=all"], self.repo).splitlines()
        self.assertEqual([], [line for line in status if line.startswith(f"?? {LEDGER}/")],
                         "the cards show as untracked files")
        self.assertEqual(2, sum(1 for line in status if line.startswith("D ")), status)

    def test_0015_a_clone_with_no_repair_on_record_is_brought_there_too(self):
        """A fresh clone of a repository whose trunk still has the cards committed."""
        store.tier_b(self.ctx(), migrate.LEDGER).unlink()
        self.committed_cards()
        self.setup_hook()
        self.assertEqual([], self.tracked())

    def test_0015_under_lite_too(self):
        store.write_json(store.tier_b(self.ctx(), "profile.json"), {"profile": "lite"})
        self.assertEqual(config.LITE, config.profile(self.ctx()))
        self.committed_cards()
        self.setup_hook()
        self.assertEqual([], self.tracked())

    def test_0013_a_card_moved_on_disk_only_has_its_old_path_staged_as_deleted(self):
        card = plan.add(self.ctx(), "a card moved the old way", paths=["src/app.py"], done_when="stated")
        self.commit("ledger")
        moved = card.path.parent.parent / plan.PAUSED / card.path.name
        moved.parent.mkdir(parents=True, exist_ok=True)
        card.path.replace(moved)
        self.setup_hook()
        staged = git(["diff", "--cached", "--name-status"], self.repo).splitlines()
        self.assertEqual([f"D\t{card.path.relative_to(self.repo).as_posix()}"], staged)
        self.assertTrue(moved.is_file(), "the moved card left the disk")
        self.assertEqual([], self.tracked())


class TestStaleCopiesCatchUp(AnOldClone):
    """0014: a sibling tree's copy of a card follows the state the board shows."""

    def test_0014_a_siblings_copy_left_in_next_is_moved_to_done(self):
        card = plan.add(self.ctx(), "closed in the main checkout", paths=["src/app.py"], done_when="stated")
        self.commit("ledger")
        sibling = self.add_worktree("sibling")
        stale = sibling / card.path.relative_to(self.repo)
        self.assertTrue(stale.is_file(), "precondition: the sibling has its copy")
        closed = card.path.parent.parent / plan.DONE / card.path.name
        closed.parent.mkdir(parents=True, exist_ok=True)
        card.path.replace(closed)
        self.setup_hook()
        self.assertFalse(stale.exists(), "the sibling's copy still waits in next")
        self.assertTrue((sibling / closed.relative_to(self.repo)).is_file())


class TestTreesSettleWhereThePluginKeepsThem(AnOldClone):
    """0005 and 0017: trees beside the repository, and trees removed by hand."""

    def test_0005_a_tree_beside_the_repository_moves_under_claude_worktrees(self):
        sibling = self.repo.parent / f"{self.repo.name}-legacy"
        git(["worktree", "add", "-q", str(sibling), "-b", "feat/legacy"], self.repo)
        worktree.record(self.ctx(), "legacy", str(sibling), "feat/legacy", True, "old-session")
        (sibling / "wip.py").write_text("unfinished = True\n", encoding="utf-8")
        self.setup_hook()
        home = self.repo / ".claude" / "worktrees"
        moved = home / sibling.name
        self.assertFalse(sibling.exists(), "the tree is still beside the repository")
        self.assertEqual("unfinished = True\n", (moved / "wip.py").read_text(encoding="utf-8"))
        self.assertIn("feat/legacy", git(["branch", "--format=%(refname:short)"], self.repo).split())
        found = worktree.mine(self.ctx(), "old-session")
        self.assertIsNotNone(found)
        self.assertTrue(str(found).startswith(str(home)), found)

    def test_0017_a_tree_removed_by_hand_leaves_no_record_and_no_registration(self):
        gone = self.repo.parent / f"{self.repo.name}-gone"
        git(["worktree", "add", "-q", str(gone), "-b", "feat/gone"], self.repo)
        worktree.record(self.ctx(), "gone", str(gone), "feat/gone", True, "old-session")
        held = store.tier_b(self.ctx(), "worktrees", "gone.json")
        store.write_json(held, {**store.read_json(held), "database": ""})
        hostos.remove_tree(gone)
        self.setup_hook()
        self.assertFalse(held.exists(), "the record of a tree gone from disk stays")
        self.assertNotIn(str(gone), git(["worktree", "list", "--porcelain"], self.repo))


class TestTheFoundersFilesComeBack(AnOldClone):
    """0019 and 0023: what older versions did to the founder's own files, undone."""

    def test_0019_a_config_set_aside_as_broken_is_put_back(self):
        path = config.config_path(self.ctx())
        theirs = json.loads(path.read_text(encoding="utf-8"))
        aside = path.with_suffix(".json.broken")
        aside.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        path.unlink()
        self.setup_hook()
        self.assertFalse(aside.exists(), "the founder's config is still set aside")
        self.assertEqual(theirs, json.loads(path.read_text(encoding="utf-8-sig")))

    def test_0023_an_empty_quarantine_block_is_dropped(self):
        settings = self.write(".claude/settings.local.json", json.dumps(
            {"permissions": {"allow": ["Bash(make test)"]}, conflicts.QUARANTINE_KEY: {}}))
        self.setup_hook()
        body = json.loads(settings.read_text(encoding="utf-8"))
        self.assertNotIn(conflicts.QUARANTINE_KEY, body)
        self.assertEqual(["Bash(make test)"], body["permissions"]["allow"])


class TestThePushGateIsWhereGitRunsIt(AnOldClone):
    """0020, 0021 and 0022: the pre-push hook older versions left where it does harm."""

    THEIRS = "#!/bin/sh\necho THE-FOUNDERS-OWN-PRE-PUSH\n"

    def a_hook(self, path, body: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        path.chmod(0o755)

    def test_0020_ours_leaves_a_shared_hooks_directory_and_theirs_is_put_back(self):
        home = self.tmp / "founder-home"
        shared = home / ".githooks"
        shared.mkdir(parents=True)
        (home / ".gitconfig").write_text(f"[core]\n\thooksPath = {shared}\n", encoding="utf-8")
        self.a_hook(shared / ci.HOOK_NAME, ci.hook_body(self.ctx()))
        self.a_hook(shared / ci.DISPLACED_NAME, self.THEIRS)
        self.setup_hook(env={**os.environ, "HOME": str(home)})
        self.assertEqual(self.THEIRS, (shared / ci.HOOK_NAME).read_text(encoding="utf-8"))
        self.assertFalse((shared / ci.DISPLACED_NAME).exists())
        self.assertFalse(ci.declined(self.ctx()), "nobody declined the gate")

    def test_0021_the_hook_under_a_directory_literally_named_tilde_is_removed(self):
        home = self.tmp / "founder-home"
        home.mkdir()
        git(["config", "core.hooksPath", "~/.githooks"], self.repo)
        stray = self.repo / "~" / ".githooks" / ci.HOOK_NAME
        self.a_hook(stray, ci.hook_body(self.ctx()))
        self.setup_hook(env={**os.environ, "HOME": str(home)})
        self.assertFalse(stray.exists(), "the hook git never runs is still in the tree")

    def test_0022_a_copy_of_ours_chained_as_theirs_is_removed(self):
        hooks = ci.hooks_dir(self.ctx())
        self.a_hook(hooks / ci.HOOK_NAME, ci.hook_body(self.ctx()))
        self.a_hook(hooks / ci.DISPLACED_NAME, ci.hook_body(self.ctx()))
        self.setup_hook()
        self.assertFalse((hooks / ci.DISPLACED_NAME).exists(), "our hook still chains itself")
        self.assertTrue(ci.our_hook(hooks / ci.HOOK_NAME))


class TestTheLogOfTheFoundersWordsBegins(AnOldClone):
    """0037: the log a word is read back against begins at the first start, before any gate reads it."""

    def test_0037_setup_begins_the_log(self):
        words = store.tier_b(self.ctx(), founder.WORDS)
        self.assertFalse(words.exists(), "precondition: no log yet")
        self.setup_hook()
        self.assertTrue(any(row.get("baseline") for row in store.read_jsonl(words)), "no baseline")


class TestTheRetiredRepairsAreGone(RepoCase):
    def test_none_of_them_is_left_in_the_table(self):
        gone = RETIRED + RAN_IN_EVERY_CLONE
        self.assertEqual([], [name for name in gone if name in migrate._REPAIRS])

    def test_decision_0168_names_each_one_and_setup(self):
        decision = next((REPO_ROOT / ".claude" / "decisions").glob("0168-*.md"))
        text = decision.read_text(encoding="utf-8")
        self.assertIn("setup", text)
        self.assertEqual([], [name for name in RETIRED + RAN_IN_EVERY_CLONE if name[:4] not in text])
