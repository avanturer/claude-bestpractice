"""What lands in the main checkout while `claude-bp carry` works is kept (cards 0155, 0163).

The leave-alone decisions are renamed aside before they are read, so a `--ignore` landing
meanwhile writes a fresh file; an aside a broken run left is taken by the next carry, and no rename
lands on a name something holds. The config is read again right before it is put back, so a
`claude-bp set` landing meanwhile stays. Once the trunk tracks the leave-alone file, an edit of it
in the main checkout is carried and the file put back to its commit, or named and left.
"""

from __future__ import annotations

import errno
import json
import os
from unittest import mock

from helpers import RepoCase, git

from claude_bestpractice import migrate
from claude_bestpractice.gitctx import resolve

TIER_A = ".claude/claude-bestpractice"
IGNORED = f"{TIER_A}/{migrate.IGNORED}"
CONFIG = f"{TIER_A}/config.json"


class MainAndTree(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.write(CONFIG, json.dumps({"protect_trunk": False, "loop_detect": True}) + "\n")
        self.commit("config")
        self.tree = self.add_worktree("topic")


class TestAnAsideABrokenRunLeft(MainAndTree):
    def test_the_next_carry_joins_it_and_removes_it(self):
        aside = self.write(f"{IGNORED}.carry-99999",
                           json.dumps({"docs/a.md": {"at": "x", "why": "kept"}}) + "\n")
        done = migrate.carry(resolve(self.tree))
        self.assertFalse(aside.exists())
        merged = json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))
        self.assertEqual(["docs/a.md"], sorted(merged))
        self.assertIn(IGNORED, git(["diff", "--cached", "--name-only"], self.tree).splitlines())
        self.assertIn("commit them in your next pull request", "\n".join(migrate.carry_report(done)))


class TestLeaveAloneDecisionsThatDoNotRead(MainAndTree):
    """Review of card 0155: `read_json`'s default read a trailing comma as no decisions, and the
    founder's untracked file was deleted with nothing joined."""

    def test_an_unreadable_file_stays_in_the_main_checkout_and_is_named(self):
        bad = '{"docs/a.md": {"why": "curated by hand"},}\n'
        self.write(IGNORED, bad)
        done = migrate.carry(resolve(self.tree))
        self.assertEqual(bad, (self.repo / IGNORED).read_text(encoding="utf-8"))
        self.assertFalse((self.tree / IGNORED).exists())
        self.assertIn(migrate.IGNORED, "\n".join(migrate.carry_report(done)))
        self.assertEqual("", migrate.carry_line(resolve(self.tree)))

    def test_the_copy_the_quarantine_set_aside_is_no_record_to_carry(self):
        """Matched by `adoption-ignored.json*`, it named the command at every start for good."""
        self.write(f"{IGNORED}.broken", "{oops\n")
        self.assertEqual("", migrate.carry_line(resolve(self.tree)))
        migrate.carry(resolve(self.tree))
        self.assertTrue((self.repo / f"{IGNORED}.broken").exists())


class TestTheTreesOwnFileDoesNotRead(MainAndTree):
    """Review of card 0155: no test held the guard on the tree's side."""

    def test_nothing_moves_and_the_trees_file_is_named(self):
        bad = '{"docs/t.md": {"why": "kept"},}\n'
        (self.tree / IGNORED).parent.mkdir(parents=True, exist_ok=True)
        (self.tree / IGNORED).write_text(bad, encoding="utf-8")
        mine = json.dumps({"docs/a.md": {"at": "x", "why": "kept"}}) + "\n"
        self.write(IGNORED, mine)
        self.assertEqual("", migrate.carry_line(resolve(self.tree)))
        done = migrate.carry(resolve(self.tree))
        self.assertEqual(mine, (self.repo / IGNORED).read_text(encoding="utf-8"))
        self.assertEqual(bad, (self.tree / IGNORED).read_text(encoding="utf-8"))
        self.assertEqual([], sorted(p.name for p in (self.repo / TIER_A).glob("*.carry-*")))
        self.assertIn(f"left as it is, it does not read as a JSON object: {IGNORED}",
                      "\n".join(migrate.carry_report(done)))


class TestNoRenameLandsOnANameSomethingHolds(MainAndTree):
    """Review of card 0155: an aside that did not read stays under `.carry-<pid>`, and a later carry
    under the same pid renamed the main checkout's file onto it."""

    def test_an_unreadable_aside_under_this_pid_outlives_the_next_carry(self):
        stuck = '{"kept": 1,}\n'
        self.write(f"{IGNORED}.carry-{os.getpid()}", stuck)
        self.write(IGNORED, json.dumps({"docs/a.md": {"at": "x", "why": "kept"}}) + "\n")
        done = migrate.carry(resolve(self.tree))
        held = [p.read_text(encoding="utf-8") for p in (self.repo / TIER_A).glob(f"{migrate.IGNORED}*")]
        self.assertEqual([stuck], held)
        self.assertEqual(["docs/a.md"], sorted(json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))))
        self.assertIn("does not read as a JSON object", "\n".join(migrate.carry_report(done)))

    def test_an_unreadable_aside_stays_under_its_own_name_and_is_named(self):
        """Put back under the file's own name, a `--ignore` would read it as none and write over it."""
        aside = self.write(f"{IGNORED}.carry-7", '{"kept": 1,}\n')
        done = migrate.carry(resolve(self.tree))
        self.assertEqual('{"kept": 1,}\n', aside.read_text(encoding="utf-8"))
        self.assertFalse((self.repo / IGNORED).exists())
        self.assertEqual([f"{IGNORED}.carry-7"], done.unreadable)

class TrackedOnTheTrunk(RepoCase):
    """After a carry's commit reached the trunk, the main checkout tracks the leave-alone file, and
    a `--ignore` there edits it (` M`): an edit nothing carried refused the next fast-forward that
    touched it, issue #493 one step later (review of card 0155)."""

    committed = {"docs/a.md": {"at": "x", "why": "curated by hand"}}

    def setUp(self) -> None:
        super().setUp()
        self.write(IGNORED, json.dumps(self.committed, indent=2, sort_keys=True) + "\n")
        self.commit("the leave-alone decisions")
        self.as_committed = (self.repo / IGNORED).read_bytes()
        self.tree = self.add_worktree("topic")

    def status(self) -> str:
        return git(["status", "--porcelain", "--", IGNORED], self.repo)


class TestAnEditInTheMainCheckout(TrackedOnTheTrunk):
    def test_is_joined_into_the_tree_and_the_file_put_back_to_its_commit(self):
        migrate.ignore(resolve(self.repo), "docs/b.md")
        self.assertEqual(f"M {IGNORED}", self.status())
        self.assertNotEqual("", migrate.carry_line(resolve(self.tree)))
        done = migrate.carry(resolve(self.tree))
        self.assertEqual(["docs/a.md", "docs/b.md"],
                         sorted(json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))))
        self.assertIn(IGNORED, git(["diff", "--cached", "--name-only"], self.tree).splitlines())
        self.assertEqual(self.as_committed, (self.repo / IGNORED).read_bytes())
        self.assertEqual("", self.status())
        self.assertEqual([], sorted(p.name for p in (self.repo / TIER_A).glob("*.carry-*")))
        self.assertIn("put back to its commit", "\n".join(migrate.carry_report(done)))
        self.assertEqual("", migrate.carry_line(resolve(self.tree)))

    def test_the_main_checkout_then_fast_forwards_onto_the_carry(self):
        migrate.ignore(resolve(self.repo), "docs/b.md")
        migrate.carry(resolve(self.tree))
        git(["commit", "-qm", "carried"], self.tree)
        git(["merge", "--ff-only", "-q", "topic"], self.repo)
        self.assertEqual(["docs/a.md", "docs/b.md"],
                         sorted(json.loads((self.repo / IGNORED).read_text(encoding="utf-8"))))

    def test_a_decision_given_again_in_the_main_checkout_wins_over_the_trees_unchanged_one(self):
        migrate.ignore(resolve(self.repo), "docs/a.md", why="said again")
        migrate.carry(resolve(self.tree))
        merged = json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))
        self.assertEqual("said again", merged["docs/a.md"]["why"])

    def test_one_the_tree_changed_itself_keeps_the_trees_and_the_main_file_is_named_and_left(self):
        ours = {"docs/a.md": {"at": "z", "why": "the tree's"}}
        (self.tree / IGNORED).write_text(json.dumps(ours) + "\n", encoding="utf-8")
        migrate.ignore(resolve(self.repo), "docs/a.md", why="said again")
        mine = (self.repo / IGNORED).read_bytes()
        self.assertEqual("", migrate.carry_line(resolve(self.tree)))
        done = migrate.carry(resolve(self.tree))
        merged = json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))
        self.assertEqual("the tree's", merged["docs/a.md"]["why"])
        self.assertEqual(mine, (self.repo / IGNORED).read_bytes())
        self.assertEqual([], sorted(p.name for p in (self.repo / TIER_A).glob("*.carry-*")))
        said = "\n".join(migrate.carry_report(done))
        self.assertIn("differ from this tree's own", said)
        self.assertIn("docs/a.md", said)

    def test_one_the_trees_branch_committed_keeps_the_trees_and_the_main_file_is_left(self):
        ours = {"docs/a.md": {"at": "z", "why": "the tree's"}}
        (self.tree / IGNORED).write_text(json.dumps(ours) + "\n", encoding="utf-8")
        git(["commit", "-qam", "the tree's own"], self.tree)
        migrate.ignore(resolve(self.repo), "docs/a.md", why="said again")
        mine = (self.repo / IGNORED).read_bytes()
        migrate.carry(resolve(self.tree))
        self.assertEqual("the tree's", json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))["docs/a.md"]["why"])
        self.assertEqual(mine, (self.repo / IGNORED).read_bytes())

    def test_a_tree_branched_before_the_trunk_changed_an_entry_takes_the_main_checkouts_new_one(self):
        """Review round 3: the tree's value was judged against the MAIN checkout's commit, so a tree
        branched before the trunk moved looked like it had changed the entry, and the founder's
        new reason was dropped while the main file was put back."""
        self.write(IGNORED, json.dumps({"docs/a.md": {"at": "2", "why": "v2"}}, indent=2, sort_keys=True) + "\n")
        self.commit("the trunk moves on")
        v2 = (self.repo / IGNORED).read_bytes()
        migrate.ignore(resolve(self.repo), "docs/a.md", why="v3 founder")
        done = migrate.carry(resolve(self.tree))
        self.assertEqual("v3 founder", json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))["docs/a.md"]["why"])
        self.assertEqual(v2, (self.repo / IGNORED).read_bytes())
        self.assertIn("put back to its commit", "\n".join(migrate.carry_report(done)))

    def test_an_edit_that_drops_a_committed_decision_is_named_and_left(self):
        dropped = json.dumps({"docs/b.md": {"at": "y", "why": "kept"}}) + "\n"
        self.write(IGNORED, dropped)
        self.assertEqual("", migrate.carry_line(resolve(self.tree)))
        done = migrate.carry(resolve(self.tree))
        self.assertEqual(dropped, (self.repo / IGNORED).read_text(encoding="utf-8"))
        self.assertEqual(self.as_committed, (self.tree / IGNORED).read_bytes())
        said = "\n".join(migrate.carry_report(done))
        self.assertIn(IGNORED, said)
        self.assertIn("its additions too", said)

    def test_an_edit_that_does_not_read_is_named_and_left(self):
        bad = '{"docs/a.md": {"why": "kept"},}\n'
        self.write(IGNORED, bad)
        self.assertEqual("", migrate.carry_line(resolve(self.tree)))
        done = migrate.carry(resolve(self.tree))
        self.assertEqual(bad, (self.repo / IGNORED).read_text(encoding="utf-8"))
        self.assertIn("does not read as a JSON object", "\n".join(migrate.carry_report(done)))

    def test_an_edit_staged_in_the_main_checkout_is_named_and_left(self):
        migrate.ignore(resolve(self.repo), "docs/b.md")
        git(["add", "--", IGNORED], self.repo)
        staged = (self.repo / IGNORED).read_bytes()
        done = migrate.carry(resolve(self.tree))
        self.assertEqual(staged, (self.repo / IGNORED).read_bytes())
        self.assertEqual(f"M  {IGNORED}", git(["status", "--porcelain", "--", IGNORED], self.repo))
        self.assertEqual(self.as_committed, (self.tree / IGNORED).read_bytes())
        self.assertIn(f"staged in the main checkout: {IGNORED}", "\n".join(migrate.carry_report(done)))

    def test_a_clean_file_is_not_touched_by_a_carry_of_an_aside(self):
        self.write(f"{IGNORED}.carry-5", json.dumps({"docs/c.md": {"at": "c", "why": "kept"}}) + "\n")
        before = os.stat(self.repo / IGNORED)
        migrate.carry(resolve(self.tree))
        after = os.stat(self.repo / IGNORED)
        self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))
        self.assertEqual("", self.status())
        self.assertEqual(["docs/a.md", "docs/c.md"],
                         sorted(json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))))


class TestAnAsideCarryWouldOnlyName(TrackedOnTheTrunk):
    """An aside kept because the clash showed only after it was set aside: the start named
    `claude-bp carry` at every start, and carry could not move it."""

    def test_the_start_stays_quiet_and_the_carry_names_it(self):
        ours = {"docs/a.md": {"at": "z", "why": "the tree's"}}
        (self.tree / IGNORED).write_text(json.dumps(ours) + "\n", encoding="utf-8")
        mine = json.dumps({"docs/a.md": {"at": "m", "why": "said again"}}) + "\n"
        aside = self.write(f"{IGNORED}.carry-0123abcd", mine)
        self.assertEqual("", migrate.carry_line(resolve(self.tree)))
        done = migrate.carry(resolve(self.tree))
        self.assertEqual(mine, aside.read_text(encoding="utf-8"))
        self.assertEqual("the tree's", json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))["docs/a.md"]["why"])
        said = "\n".join(migrate.carry_report(done))
        self.assertIn(f"{IGNORED}.carry-0123abcd (docs/a.md)", said)
        self.assertEqual("", migrate.carry_line(resolve(self.tree)))

    def test_the_hand_step_for_the_aside_is_to_delete_it_not_git_checkout(self):
        """`git checkout --` refuses an untracked file: the aside is deleted by hand once settled."""
        (self.tree / IGNORED).write_text(json.dumps({"docs/a.md": {"at": "z", "why": "the tree's"}}) + "\n",
                                         encoding="utf-8")
        self.write(f"{IGNORED}.carry-0123abcd", json.dumps({"docs/a.md": {"at": "m", "why": "again"}}) + "\n")
        line = next(line for line in migrate.carry_report(migrate.carry(resolve(self.tree)))
                    if ".carry-0123abcd" in line)
        self.assertNotIn("git checkout", line)
        self.assertIn("delete that aside file by hand", line)


class TestThePutBack(TrackedOnTheTrunk):
    def test_a_ignore_that_landed_first_is_set_aside_and_the_commit_put_back(self):
        folder = self.repo / TIER_A
        landed = json.dumps({"docs/l.md": {"at": "l", "why": "landed"}}) + "\n"
        self.write(IGNORED, landed)
        self.assertTrue(migrate._put_back_decisions(folder, self.as_committed))
        self.assertEqual(self.as_committed, (self.repo / IGNORED).read_bytes())
        asides = list(folder.glob(f"{migrate.IGNORED}.carry-*"))
        self.assertEqual([landed], [p.read_text(encoding="utf-8") for p in asides])
        self.assertEqual([], [p.name for p in folder.iterdir() if p.name.startswith(".")])


class TestAnUntrackedFileTheTreeAlreadyHolds(MainAndTree):
    """Review round 3: moved aside, nothing joined, the aside deleted, and the carry said "nothing to
    carry"."""

    def setUp(self) -> None:
        super().setUp()
        (self.tree / IGNORED).write_text(json.dumps({"docs/a.md": {"at": "t", "why": "the tree's"}}) + "\n",
                                         encoding="utf-8")

    def test_the_removal_is_said(self):
        (self.repo / IGNORED).write_text((self.tree / IGNORED).read_text(encoding="utf-8"), encoding="utf-8")
        done = migrate.carry(resolve(self.tree))
        self.assertFalse((self.repo / IGNORED).exists())
        said = "\n".join(migrate.carry_report(done))
        self.assertNotIn("nothing to carry", said)
        self.assertIn("main checkout's copy removed", said)

    def test_a_value_the_trees_won_over_is_named(self):
        self.write(IGNORED, json.dumps({"docs/a.md": {"at": "m", "why": "the main checkout's"}}) + "\n")
        done = migrate.carry(resolve(self.tree))
        self.assertFalse((self.repo / IGNORED).exists())
        self.assertEqual("the tree's", json.loads((self.tree / IGNORED).read_text(encoding="utf-8"))["docs/a.md"]["why"])
        said = "\n".join(migrate.carry_report(done))
        self.assertIn("main checkout's copy removed", said)
        self.assertIn("docs/a.md", said)
        self.assertIn("the main checkout's", said)


class TestAMoveThatFails(MainAndTree):
    """Review of card 0163: `shutil.move` beside `hostos`, and its failure dropped: on Windows a record
    held open stayed, a copy landed in the tree unstaged, and the carry said "nothing to carry"."""

    def test_the_record_stays_whole_in_the_main_checkout_and_is_named(self):
        if os.name == "nt" or os.geteuid() == 0:
            self.skipTest("a read-only folder refuses a rename only to a POSIX user other than root")
        rel = f"{TIER_A}/attempts/0001-a-dead-end.md"
        self.write(rel, "# a dead end\n")
        folder = self.tree / TIER_A / "attempts"
        folder.mkdir(parents=True)
        folder.chmod(0o555)
        self.addCleanup(folder.chmod, 0o755)
        said = "\n".join(migrate.carry_report(migrate.carry(resolve(self.tree))))
        self.assertEqual("# a dead end\n", (self.repo / rel).read_text(encoding="utf-8"))
        self.assertEqual([], list(folder.iterdir()))
        self.assertNotIn("nothing to carry", said)
        self.assertIn(f"moving it into this tree failed: {rel}", said)


class TestATreeOnAnotherFilesystem(MainAndTree):
    """Review of card 0163: one rename gets EXDEV on every record where the tree sits on another
    filesystem (WSL /mnt/c and ~, a tmpfs). The stdlib's `os.replace` is made to say so."""

    rel = f"{TIER_A}/attempts/0001-a-dead-end.md"

    def setUp(self) -> None:
        super().setUp()
        self.source = self.write(self.rel, "# a dead end\n")
        self.folder = self.tree / TIER_A / "attempts"

    def across(self, refuse_the_copy: bool = False):
        real = os.replace

        def replace(src, dst, *args, **kwargs):
            if os.fspath(src) == os.fspath(self.source):
                raise OSError(errno.EXDEV, os.strerror(errno.EXDEV))
            if refuse_the_copy and os.fspath(dst) == os.fspath(self.tree / self.rel):
                raise OSError(errno.EACCES, os.strerror(errno.EACCES))
            return real(src, dst, *args, **kwargs)

        return mock.patch.object(os, "replace", replace)

    def test_the_record_is_copied_whole_staged_and_the_source_goes(self):
        with self.across():
            done = migrate.carry(resolve(self.tree))
        self.assertFalse(self.source.exists())
        self.assertEqual("# a dead end\n", (self.tree / self.rel).read_text(encoding="utf-8"))
        self.assertEqual(["0001-a-dead-end.md"], sorted(p.name for p in self.folder.iterdir()))
        self.assertIn(self.rel, git(["diff", "--cached", "--name-only"], self.tree).splitlines())
        self.assertIn("moved 1 dead end(s)", "\n".join(migrate.carry_report(done)))

    def test_a_copy_that_fails_leaves_the_source_and_nothing_in_the_tree(self):
        with self.across(refuse_the_copy=True):
            done = migrate.carry(resolve(self.tree))
        self.assertEqual("# a dead end\n", self.source.read_text(encoding="utf-8"))
        self.assertEqual([], list(self.folder.iterdir()))
        self.assertIn(f"moving it into this tree failed: {self.rel}", "\n".join(migrate.carry_report(done)))

    def test_a_source_that_cannot_go_takes_its_copy_back_out_of_the_tree(self):
        real = os.unlink

        def unlink(path, *args, **kwargs):
            if os.fspath(path) == os.fspath(self.source):
                raise OSError(errno.EACCES, os.strerror(errno.EACCES))
            return real(path, *args, **kwargs)

        with self.across(), mock.patch.object(os, "unlink", unlink):
            done = migrate.carry(resolve(self.tree))
        self.assertEqual("# a dead end\n", self.source.read_text(encoding="utf-8"))
        self.assertEqual([], list(self.folder.iterdir()))
        self.assertIn(f"moving it into this tree failed: {self.rel}", "\n".join(migrate.carry_report(done)))


class TestASetLandingMeanwhile(MainAndTree):
    def test_the_config_is_not_put_back_over_bytes_changed_since_judged(self):
        self.write(CONFIG, json.dumps({"protect_trunk": False}) + "\n")
        judged, committed = migrate._config_put_back(self.repo)
        self.assertIsNotNone(committed)
        newer = json.dumps({"protect_trunk": False, "leases_enabled": False}) + "\n"
        self.write(CONFIG, newer)
        said = migrate._put_back_config(self.repo, judged, committed)
        self.assertEqual(newer, (self.repo / CONFIG).read_text(encoding="utf-8"))
        self.assertEqual("founder's", said)

    def test_the_config_judged_is_put_back(self):
        self.write(CONFIG, json.dumps({"protect_trunk": False}) + "\n")
        judged, committed = migrate._config_put_back(self.repo)
        self.assertEqual("put back", migrate._put_back_config(self.repo, judged, committed))
        self.assertEqual(committed, (self.repo / CONFIG).read_bytes())
