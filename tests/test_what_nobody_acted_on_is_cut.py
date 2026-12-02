"""Card: what nobody acted on is cut (decision 0143).

Thirty days of this machine: the stage was injected 342 times and nothing was done because of
it, and it read a live product with payments and migrations as a prototype; the skill checker's
findings were false and none was acted on; the spend fuse never stepped; three session-start
notices were never acted on and one was said at nearly every start. What a stage switched on
either always applies or reads its own fact, and decision numbers come from one counter per
clone, so two trees writing a decision at once get two numbers.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

from helpers import BIN, REPO_ROOT, RepoCase, add_origin, another_clone, git, push_from, sid

from claude_bestpractice import knowledge, migrate, plan, safetynet, store
from claude_bestpractice.gitctx import resolve


class TestTheBoardSaysNoneOfIt(RepoCase):
    def start(self, session_id: str = "b1", cwd=None, home=None) -> str:
        env = {**os.environ, **({"HOME": str(home)} if home else {})}
        return self.run_hook("session-start", {"session_id": session_id, "source": "startup",
                                               "hook_event_name": "SessionStart"},
                             env=env, cwd=cwd).stdout

    def test_no_stage_line(self):
        self.write("migrations/0001_users.sql", "CREATE TABLE users (id int);\n")
        self.commit("users")
        said = self.start()
        self.assertTrue(said)
        self.assertNotIn("stage:", said)
        self.assertFalse((self.repo / store.TIER_A_DIRNAME / "stage").exists())

    def test_no_line_about_the_founders_dead_allow_rules(self):
        home = self.tmp / "home"
        (home / ".claude").mkdir(parents=True)
        (home / ".claude" / "settings.json").write_text(
            json.dumps({"permissions": {"allow": ["EnterWorktree", "Bash(git worktree add:*)"]}}))
        self.assertNotIn("permissions.allow", self.start(home=home))

    def test_no_count_of_checkbox_documents(self):
        self.write("docs/launch.md", "# Launch\n- [ ] one\n- [ ] two\n- [ ] three\n")
        self.commit("a checklist")
        self.assertNotIn("checkbox document", self.start())

    def test_no_hook_records_what_auto_mode_refused(self):
        hooks = json.loads((REPO_ROOT / "plugin" / "hooks" / "hooks.json").read_text())["hooks"]
        self.assertNotIn("PermissionDenied", hooks)
        self.assertFalse((BIN / "permission-denied").exists())

    def test_git_cannot_see_is_said_once_per_clone_whatever_the_tree_counts(self):
        exclude = self.ctx().common_dir / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write(f"\n{store.TIER_A_DIRNAME}/\n")
        self.assertIn("GIT CANNOT SEE", self.start())
        # One record git cannot see now, where the first start counted none.
        self.write(f"{store.TIER_A_DIRNAME}/attempts/0001-a-dead-end.md", "---\ntitle: x\n---\n")
        self.assertNotIn("GIT CANNOT SEE", self.start("b2"))
        tree = self.add_worktree("feat-other")
        self.assertNotIn("GIT CANNOT SEE", self.start("b3", cwd=tree))


class TestTheMigrationGateNeedsNoStage(RepoCase):
    def test_destructive_ddl_is_refused_in_a_repository_with_nothing_else(self):
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        self.claim_a_task("s1", "migrations/0002.sql")
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "migrations" / "0002.sql"),
                           "content": "DROP TABLE users;\n"}})
        self.assertEqual("deny", self.hook_decision(proc), proc.stdout + proc.stderr)
        self.assertIn("+migration", self.hook_reason(proc))


class TestTheSafetyNetReadsWhatIsThere(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        saved = os.environ.pop(safetynet.OFF_ENV, None)
        if saved is not None:
            self.addCleanup(os.environ.__setitem__, safetynet.OFF_ENV, saved)

    def test_a_web_backend_gets_its_cards_with_no_stage(self):
        self.write("package.json", json.dumps({"dependencies": {"express": "^4"}}))
        self.commit("a server")
        filed = [piece.id for piece, _task in safetynet.propose(self.ctx())]
        self.assertEqual(["semgrep", "gitleaks", "unauthenticated-401", "smoke"], filed)

    def test_a_repository_that_ships_nothing_gets_none(self):
        self.write("notes.md", "words\n")
        self.commit("notes")
        self.assertEqual([], safetynet.propose(self.ctx()))

    def test_migrations_bring_their_piece(self):
        self.write("backend/src/app/db/migrations/0001_init.sql", "CREATE TABLE t (id int);\n")
        self.commit("a migration")
        self.assertEqual(["migrations"], [piece.id for piece, _ in safetynet.propose(self.ctx())])


class TestTwoTreesNumberApart(RepoCase):
    def decide(self, tree, title: str) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, str(BIN / "claude-bp-knowledge"), "decision", title],
                                cwd=str(tree), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True)

    def test_two_trees_writing_at_once_take_two_numbers(self):
        (self.repo / knowledge.DECISIONS_DIR).mkdir(parents=True)
        (self.repo / knowledge.DECISIONS_DIR / "0003-on-the-main-checkout.md").write_text("x\n")
        trees = [self.add_worktree("feat-a"), self.add_worktree("feat-b")]
        running = [self.decide(tree, f"what {tree.name} chose") for tree in trees]
        written = [proc.communicate(timeout=120)[0].strip() for proc in running]
        numbers = sorted(int(os.path.basename(path)[:4]) for path in written)
        self.assertEqual([4, 5], numbers, written)
        for tree, path in zip(trees, written):
            self.assertTrue((tree / path).is_file(), path)

    def test_a_number_handed_out_is_not_handed_out_again_before_its_file_is_written(self):
        first = knowledge.next_number(resolve(self.add_worktree("feat-a")))
        self.assertEqual(first + 1, knowledge.next_number(resolve(self.add_worktree("feat-b"))))

    def test_the_trunk_seeds_it(self):
        origin = add_origin(self.repo, self.tmp)
        other = another_clone(origin, self.tmp / "other")
        push_from(other, "main", f"{knowledge.DECISIONS_DIR}/0009-merged-elsewhere.md", "x\n")
        git(["fetch", "-q", "origin"], self.repo)
        self.assertEqual(10, knowledge.next_number(self.ctx()))


class TestTheRepairTakesItOut(RepoCase):
    def test_what_the_cut_features_left_is_gone(self):
        tree = self.add_worktree("feat-a")
        for root in (self.repo, tree):
            marker = root / store.TIER_A_DIRNAME / "stage" / "reached-revenue.json"
            marker.parent.mkdir(parents=True)
            marker.write_text('{"stage": "revenue"}')
        for name in ("stage-signals.json", "fuse.json", "skill-findings.json",
                     "skill-notices.json", "auto-mode-denials.json"):
            store.write_json(store.tier_b(self.ctx(), name), {})
        self.configure(stage_override="traction", clean_rerun=False, leases_enabled=True)
        card = plan.add(self.ctx(), "Skill x: a step cannot be followed", source="skillcheck")

        said = migrate._REPAIRS["0064-take-out-what-the-cut-features-left"][1](self.ctx())

        self.assertTrue(said)
        for root in (self.repo, tree):
            self.assertEqual([], list((root / store.TIER_A_DIRNAME / "stage").glob("*.json")))
        self.assertEqual([], [name for name in migrate._CUT_TIER_B
                              if store.tier_b(self.ctx(), name).exists()])
        config = json.loads((self.repo / store.TIER_A_DIRNAME / "config.json").read_text())
        self.assertEqual({"leases_enabled", "stage_override", "clean_rerun"},
                         set(config) - {"require_worktree", "protect_trunk"})
        self.assertIsNotNone(plan.withdrawn(self.ctx(), card.id))
        self.assertEqual("", migrate._REPAIRS["0064-take-out-what-the-cut-features-left"][1](self.ctx()))


if __name__ == "__main__":
    unittest.main()
