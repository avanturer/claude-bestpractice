"""Decision records are read where they are asked for (card 0101, D1).

Every record sat in `.claude/rules/decisions/` with `paths:`, so Claude Code loaded it beside each
file it named: one read of `plugin/bin/pre-tool` took in 55 records, ~33k tokens. They move to
`.claude/decisions/`; the index stays in the rules, the reviewer's brief names the records that
cover the diff, and a branch still adding one in the old place is neither lost nor numbered over.
"""

from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, REPO_ROOT, RepoCase, git

from claude_bestpractice import drafts, knowledge, mergecheck, migrate, rulescope

sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_budget  # noqa: E402

LEGACY = ".claude/rules/decisions"
RECORD = "---\ntitle: {title}\npaths: {paths}\n---\n\n## Decision\nx\n\n## Rejected\ny\n"


class DecisionCase(RepoCase):
    def record(self, where: str, name: str, title: str, paths: str = "src/*.py") -> Path:
        return self.write(f"{where}/{name}", RECORD.format(title=title, paths=paths))


class TestNewRecordsGoOutsideTheRules(DecisionCase):
    def test_the_directory_is_outside_the_rules(self):
        self.assertEqual(".claude/decisions", knowledge.DECISIONS_DIR)
        self.assertNotIn(".claude/rules", knowledge.DECISIONS_DIR)

    def test_a_new_record_is_written_there(self):
        self.write("src/app.py", "x = 1\n")
        self.commit("the app")
        done = subprocess.run([sys.executable, str(BIN / "claude-bp-knowledge"), "decision",
                               "Keep the importer", "--paths", "src/app.py"],
                              cwd=self.repo, capture_output=True, text=True, timeout=120)
        self.assertEqual(0, done.returncode, done.stderr)
        written = done.stdout.strip().splitlines()[-1]
        self.assertTrue(written.startswith(".claude/decisions/0001-"), written)
        self.assertFalse((self.repo / LEGACY).exists())


class TestTheOldDirectoryIsStillRead(DecisionCase):
    def test_both_directories_are_read(self):
        self.record(LEGACY, "0001-old.md", "Old")
        self.record(knowledge.DECISIONS_DIR, "0002-new.md", "New")
        names = [path.name for path in knowledge.decision_files(self.ctx())]
        self.assertEqual(["0001-old.md", "0002-new.md"], names)

    def test_one_name_in_both_is_read_once(self):
        self.record(LEGACY, "0001-same.md", "Old copy")
        self.record(knowledge.DECISIONS_DIR, "0001-same.md", "New copy")
        rows = knowledge.live_decisions(self.ctx())
        self.assertEqual([("0001", "New copy", ["src/*.py"])], rows)

    def test_a_record_in_the_old_place_is_not_numbered_over(self):
        self.record(LEGACY, "0007-from-an-open-branch.md", "From an open branch")
        self.assertEqual(8, drafts.next_number(self.ctx()))

    def test_the_index_lists_both(self):
        self.record(LEGACY, "0001-old.md", "Old")
        self.record(knowledge.DECISIONS_DIR, "0002-new.md", "New")
        index = knowledge.build_index(self.ctx())
        self.assertIn(f"[0001] Old — `{LEGACY}/0001-old.md`", index)
        self.assertIn(f"[0002] New — `{knowledge.DECISIONS_DIR}/0002-new.md`", index)

    def test_the_index_stays_in_the_rules(self):
        self.assertEqual(".claude/rules", knowledge.RULES_DIR)
        self.assertTrue((REPO_ROOT / knowledge.RULES_DIR / knowledge.INDEX).is_file())

    def test_validation_reads_the_old_place_too(self):
        self.write(f"{LEGACY}/0001-no-paths.md", "---\ntitle: x\n---\n\n## Rejected\ny\n")
        problems = [str(problem) for problem in knowledge.validate_decisions(self.ctx())]
        self.assertTrue(any("0001-no-paths.md" in problem and "paths:" in problem
                            for problem in problems), problems)


class TestPathsStayAndCoverFiles(DecisionCase):
    def test_a_glob_covers_the_files_it_matches(self):
        self.record(knowledge.DECISIONS_DIR, "0001-billing.md", "Billing", "src/billing/*.py")
        self.record(knowledge.DECISIONS_DIR, "0002-docs.md", "Docs", "docs/**")
        rows = knowledge.covering(self.ctx(), ["src/billing/order.py"])
        self.assertEqual(["0001"], [row[0] for row in rows])

    def test_a_path_named_as_written_still_covers(self):
        self.record(knowledge.DECISIONS_DIR, "0001-gate.md", "Gate", "plugin/bin/pre-tool")
        rows = knowledge.covering(self.ctx(), ["plugin/bin/pre-tool"])
        self.assertEqual(["0001"], [row[0] for row in rows])


class TestTheReviewerIsToldWhichRecordsToRead(DecisionCase):
    def a_branch_changing(self, rel: str) -> None:
        self.write("src/billing/order.py", "x = 1\n")
        self.write("docs/a.md", "a\n")
        self.record(knowledge.DECISIONS_DIR, "0003-orders-are-immutable.md",
                    "Orders are immutable", "src/billing/*.py")
        self.record(LEGACY, "0004-prices-in-cents.md", "Prices in cents", "src/billing/order.py")
        self.record(knowledge.DECISIONS_DIR, "0005-docs-are-short.md", "Docs are short", "docs/*.md")
        self.commit("the trunk")
        git(["checkout", "-q", "-b", "feat/x"], self.repo)
        self.write(rel, "x = 2\n")
        self.commit("the work")

    def brief(self) -> str:
        return mergecheck.note_a_review(self.ctx(), "bestpractice:independent-reviewer", "a1")

    def test_each_record_covering_a_changed_file_is_named_by_number_and_title(self):
        self.a_branch_changing("src/billing/order.py")
        brief = self.brief()
        self.assertIn("[0003] Orders are immutable", brief)
        self.assertIn("[0004] Prices in cents", brief)
        self.assertNotIn("0005", brief)

    def test_none_is_named_where_none_covers_the_diff(self):
        self.a_branch_changing("src/other.py")
        self.assertNotIn("Decision records", self.brief())

    def test_another_agent_is_told_nothing_of_them(self):
        self.a_branch_changing("src/billing/order.py")
        self.assertEqual("", mergecheck.note_a_review(self.ctx(), "bestpractice:implementer", "a1"))

    def test_it_stays_inside_the_briefs_budget(self):
        for number in range(10, 160):
            self.record(knowledge.DECISIONS_DIR, f"{number:04d}-r.md", "A long title " * 6,
                        "src/billing/*.py")
        self.a_branch_changing("src/billing/order.py")
        brief = self.brief()
        self.assertLessEqual(len(brief), mergecheck.REVIEW_BRIEF_CHARS)
        self.assertIn("more", brief.splitlines()[-1])

    def test_the_reviewers_definition_points_at_the_new_directory(self):
        text = (REPO_ROOT / "plugin" / "agents" / "independent-reviewer.md").read_text()
        step = text.split("3. **Read the decision records**", 1)[1].split("\n4.", 1)[0]
        self.assertIn(".claude/decisions/", step)


class TestTheRepairMovesThemWithGitMv(DecisionCase):
    def tracked_in_the_old_place(self) -> str:
        self.record(LEGACY, "0001-a.md", "A")
        self.record(LEGACY, "0002-b.md", "B")
        self.write(".claude/rules/decisions-index.md", "# Decisions\n")
        return self.commit("records in the old place")

    def moved(self, tree: Path) -> str:
        """What the repair said in `tree`, done or not."""
        try:
            return migrate._move_decisions_out_of_the_rules(_ctx(tree))
        except migrate.Unfinished as unfinished:
            return f"UNFINISHED {unfinished}"

    def test_in_a_tree_they_are_moved_and_staged_not_committed(self):
        head = self.tracked_in_the_old_place()
        tree = self.add_worktree("feat-a")
        said = self.moved(tree)
        self.assertIn("2 decision record(s)", said)
        self.assertEqual(head, git(["rev-parse", "HEAD"], tree), "nothing is committed")
        staged = git(["diff", "--cached", "--name-status", "-M"], tree)
        self.assertIn(f"{LEGACY}/0001-a.md\t{knowledge.DECISIONS_DIR}/0001-a.md", staged)
        self.assertFalse((tree / LEGACY).exists())
        self.assertIn(f"`{knowledge.DECISIONS_DIR}/0002-b.md`",
                      (tree / ".claude/rules/decisions-index.md").read_text())
        self.assertEqual("", git(["status", "--porcelain"], self.repo), "no other tree is touched")

    def test_it_is_not_done_while_the_trunk_holds_them(self):
        """A tree cut from the trunk later brings them back (#464 review): each tree moves its own."""
        self.tracked_in_the_old_place()
        self.assertTrue(self.moved(self.add_worktree("feat-a")).startswith("UNFINISHED"))
        later = self.add_worktree("feat-b")
        self.assertIn("2 decision record(s)", self.moved(later))

    def test_it_is_not_done_where_no_trunk_is_named(self):
        """Git cannot say what the trunk holds, so the next tree still moves its own (#464 review)."""
        from claude_bestpractice import gitctx

        self.tracked_in_the_old_place()
        tree = self.add_worktree("feat-a")
        with mock.patch.object(gitctx, "trunk", return_value=mock.Mock(ref="")):
            self.assertTrue(self.moved(tree).startswith("UNFINISHED"))
            self.assertTrue(migrate._the_trunk_holds_them(_ctx(self.repo)))

    def test_it_is_done_once_the_trunk_holds_none(self):
        self.assertEqual("", self.moved(self.repo))
        tree = self.add_worktree("feat-a")
        (tree / LEGACY).mkdir(parents=True)
        (tree / LEGACY / "0001-a.md").write_text(RECORD.format(title="A", paths="src/*.py"))
        git(["add", "-A"], tree)
        git(["commit", "-q", "-m", "a record in the old place, on a branch"], tree)
        self.assertIn("1 decision record(s)", self.moved(tree))
        self.assertFalse(self.moved(tree).startswith("UNFINISHED"))

    def test_it_is_idempotent(self):
        self.tracked_in_the_old_place()
        tree = self.add_worktree("feat-a")
        self.moved(tree)
        before = git(["status", "--porcelain"], tree)
        self.assertEqual("UNFINISHED ", self.moved(tree))
        self.assertEqual(before, git(["status", "--porcelain"], tree))

    def test_not_in_the_main_checkout_under_the_worktree_rule(self):
        """Nobody commits there, and staged renames stop it coming level with the trunk."""
        self.tracked_in_the_old_place()
        self.configure(require_worktree=True)
        self.assertEqual("UNFINISHED ", self.moved(self.repo))
        self.assertTrue((self.repo / LEGACY / "0001-a.md").is_file())
        self.assertEqual("", git(["diff", "--cached", "--name-only"], self.repo))

    def test_not_in_the_main_checkout_while_another_session_is_there(self):
        from claude_bestpractice import sessions

        self.tracked_in_the_old_place()
        other = self.session_record("someone-else", pid=1)
        with mock.patch.object(sessions, "live_sessions", return_value=[other]):
            self.assertEqual("UNFINISHED ", self.moved(self.repo))
        self.assertTrue((self.repo / LEGACY / "0001-a.md").is_file())

    def test_in_a_main_checkout_without_the_rule_and_alone_they_move(self):
        """Where the founder works in the main checkout, his next commit ships it."""
        from claude_bestpractice import sessions

        self.tracked_in_the_old_place()
        with mock.patch.object(sessions, "live_sessions", return_value=[]):
            self.assertIn("2 decision record(s)", self.moved(self.repo))
        self.assertTrue((self.repo / knowledge.DECISIONS_DIR / "0001-a.md").is_file())

    def test_not_while_a_merge_waits_for_its_commit(self):
        """Its commit would carry the move (#464 review)."""
        self.tracked_in_the_old_place()
        tree = self.add_worktree("feat-a")
        git(["checkout", "-q", "-b", "side"], tree)
        (tree / "side.txt").write_text("s\n")
        git(["add", "side.txt"], tree)
        git(["commit", "-q", "-m", "side"], tree)
        git(["checkout", "-q", "feat-a"], tree)
        git(["merge", "-q", "--no-commit", "--no-ff", "side"], tree)
        self.assertEqual("UNFINISHED ", self.moved(tree))
        self.assertTrue((tree / LEGACY / "0001-a.md").is_file())

    def test_it_is_a_repair(self):
        self.assertIn("0070-move-decisions-out-of-the-rules", migrate._REPAIRS)


class TestARecordUnderTheRulesIsRefused(DecisionCase):
    def test_validation_refuses_one_with_paths(self):
        """D1.7: the budget leaves path-scoped rules out, so validation is what refuses a record
        merged into the old place after the move (#464 review)."""
        self.write("src/app.py", "x = 1\n")
        self.record(LEGACY, "0001-a.md", "A")
        problems = [str(problem) for problem in knowledge.validate_decisions(self.ctx())]
        self.assertTrue(any("0001-a.md" in problem and "git mv" in problem for problem in problems),
                        problems)

    def test_one_in_the_new_place_is_not(self):
        self.write("src/app.py", "x = 1\n")
        self.record(knowledge.DECISIONS_DIR, "0001-a.md", "A")
        self.assertEqual([], [str(p) for p in knowledge.validate_decisions(self.ctx())])


class TestThisRepositoryMovedItsOwn(unittest.TestCase):
    def test_nothing_is_left_in_the_rules(self):
        self.assertFalse((REPO_ROOT / LEGACY).exists())
        self.assertTrue(list((REPO_ROOT / knowledge.DECISIONS_DIR).glob("0001-*.md")))


class TestNothingUnderTheRulesIsExempt(unittest.TestCase):
    def test_the_budget_counts_a_rule_a_directory_down(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            rules = root / ".claude" / "rules" / "below"
            rules.mkdir(parents=True)
            (rules / "big.md").write_text("x" * (check_budget.KNOWLEDGE_BYTE_CAP + 1))
            printed = io.StringIO()
            with mock.patch.object(check_budget, "ROOT", root), \
                    mock.patch.object(check_budget, "PLUGIN", root / "plugin"), \
                    contextlib.redirect_stdout(printed):
                check_budget.main()
        self.assertIn("knowledge layer is", printed.getvalue())

    def test_a_record_left_under_the_rules_is_probed_like_any_rule(self):
        rule = rulescope.Rule(path=Path(LEGACY) / "0001-a.md", shown=f"{LEGACY}/0001-a.md",
                              paths=("src/*.py",))
        self.assertTrue(rulescope._probed(rule, ""))


def _ctx(tree: Path):
    from claude_bestpractice.gitctx import resolve

    return resolve(tree)


if __name__ == "__main__":
    unittest.main()
