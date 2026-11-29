"""A merge is judged by what its own diff and its own head say (decision 0120).

The founder's plan, as they wrote it:

> Проверка при мерже по факту diff. Если короткий путь вырос больше чем на ~100 строк логики
> или задел рискованный путь, гейт требует доказательства полного пути. Lock-файлы,
> сгенерированный код, миграции-снапшоты и ассеты не считаются.
> Обязателен зелёный локальный `make ci` на последнем коммите PR. Проверки на GitHub
> обязательны только там, где они реально запускаются. Сбой из-за биллинга мерж не блокирует.
> Мержи идут по очереди, одна полоса на репозиторий. Отставание ветки проверяется через git.
> Тяжёлые прогоны — по одному на машину. Твоё согласие сохраняется при перебазировании без
> изменений кода. Правки CI, Makefile и раннеров мержатся только с твоим словом.
> При мерже сканируется весь diff миграций. Твоё слово нужно на DROP, TRUNCATE и DELETE/UPDATE
> без WHERE. Остальные миграции данных только отмечаются.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from unittest import mock

from helpers import BIN, add_origin, another_clone, git, stub_program
from test_a_merge_takes_the_pushed_commit import MERGE, MergeCase

from claude_bestpractice import ci, config, evidence, mergecheck, pullrequest, store

REVIEWER = "bestpractice:independent-reviewer"


class DiffCase(MergeCase):
    """A pull request of `feat/x`, open, its head green and the founder's word on it. Merged
    with `MergeCase.merge`, judged with its `assert_merges` and `refused`."""

    def green(self) -> None:
        """The repository's suite seen passing on the tree as it is committed now."""
        evidence.record_green(self.ctx(), ["make", "test"])

    def ready(self, files: dict[str, str] | None = None) -> None:
        self.start()
        for rel, text in (files or {"src/app.py": "x = 1\n"}).items():
            self.write(rel, text)
        self.commit("the work")
        self.green()
        self.open_a_pr()
        self.accept()

    def change(self, rel: str, text: str) -> None:
        """A commit after the word, and the suite passing on it."""
        self.write(rel, text)
        self.commit(f"change {rel}")
        self.green()

    def reviewed(self) -> None:
        """An `independent-reviewer` started in this tree, as the harness starts one."""
        self.gate("subagent-brief", {"session_id": "s1", "hook_event_name": "SubagentStart",
                                     "agent_id": "a1", "agent_type": REVIEWER})


class TestTheSuiteMustHavePassedOnTheHead(DiffCase):
    def test_a_green_of_an_earlier_commit_does_not_stand_for_the_head(self):
        self.ready()
        self.write("src/app.py", "x = 2\n")
        self.commit("a commit nothing ran on")
        said = self.refused()
        self.assertIn(mergecheck.NOT_GREEN_AT_HEAD, said)
        self.assertIn(git(["rev-parse", "HEAD"], self.repo)[:8], said)

    def test_a_green_of_the_head_merges(self):
        self.ready()
        self.assert_merges()

    def test_a_repository_with_no_local_command_is_said_to_have_none_and_not_held(self):
        """Nothing to run is a fact to say, not a run to demand: no Makefile target, no runner,
        no `test_command`, and no green ever seen here."""
        self.start()
        self.write("src/app.py", "x = 1\n")
        self.commit("the work")
        judged = mergecheck.judge(self.ctx(), {"branch": "feat/x", "base": "main"}, "main",
                                  "feat/x", "s1", "")
        self.assertEqual([], [p for p in judged.problems if mergecheck.NOT_GREEN_AT_HEAD in p])
        self.assertTrue(any(mergecheck.NO_LOCAL_COMMAND in note for note in judged.notes),
                        judged.notes)


class GitHubCase(DiffCase):
    """`gh` first on PATH, answering `pr view` and the annotations of a check run."""

    def setUp(self) -> None:
        super().setUp()
        self.stubs = self.tmp / "stubs"
        self.stubs.mkdir()
        stub_program(self.stubs, "gh",
                     "#!/bin/sh\n"
                     'if [ "$1" = pr ] && [ "$2" = view ]; then printf \'%s\' "$FAKE_GH_VIEW"; '
                     "exit 0; fi\n"
                     'case "$*" in *annotations*) printf \'%s\' "$FAKE_GH_ANNOTATIONS"; '
                     "exit 0;; esac\n"
                     "exit 1\n")

    def github(self, checks: list[dict], annotations: list | None = None, head: str = ""):
        view = {"headRefOid": head or git(["rev-parse", "HEAD"], self.repo),
                "statusCheckRollup": checks}
        return mock.patch.dict(os.environ, {
            "PATH": f"{self.stubs}{os.pathsep}{os.environ.get('PATH', '')}",
            "FAKE_GH_VIEW": json.dumps(view),
            "FAKE_GH_ANNOTATIONS": json.dumps(annotations or []),
        })

    FAILED = {"__typename": "CheckRun", "name": "check", "status": "COMPLETED",
              "conclusion": "FAILURE",
              "detailsUrl": "https://github.com/o/r/actions/runs/1/job/77"}


class TestGitHubChecksAreRequiredWhereTheyRan(GitHubCase):
    def test_a_check_that_ran_and_failed_holds_the_merge(self):
        self.ready()
        with self.github([self.FAILED]):
            said = self.refused()
        self.assertIn(mergecheck.CHECK_FAILED, said)
        self.assertIn("check", said)

    def test_a_check_github_refused_to_start_for_billing_is_no_blocker(self):
        self.ready()
        billing = [{"message": "The job was not started because recent account payments have "
                               "failed or your spending limit needs to be increased."}]
        with self.github([self.FAILED], billing):
            self.assert_merges()

    def test_a_check_still_running_is_waited_for(self):
        self.ready()
        running = {**self.FAILED, "status": "IN_PROGRESS", "conclusion": ""}
        with self.github([running]):
            said = self.refused()
        self.assertIn(mergecheck.CHECK_PENDING, said)

    def test_a_head_github_has_that_this_clone_did_not_judge_holds_the_merge(self):
        self.ready()
        with self.github([], head="f" * 40):
            said = self.refused()
        self.assertIn(mergecheck.GITHUB_MOVED, said)

    def test_passing_checks_on_the_head_merge(self):
        self.ready()
        passed = {**self.FAILED, "conclusion": "SUCCESS"}
        with self.github([passed]):
            self.assert_merges()


class TestABranchBehindItsBaseIsBroughtUpToDateFirst(DiffCase):
    def behind(self) -> None:
        self.ready()
        origin = add_origin(self.repo, self.tmp)
        other = another_clone(origin, self.tmp / "other")
        (other / "trunk.txt").write_text("moved on\n")
        git(["add", "-A"], other)
        git(["commit", "-qm", "the trunk moves on"], other)
        git(["push", "-q", "origin", "main"], other)

    def test_a_branch_behind_the_trunk_as_fetched_now_is_refused(self):
        self.behind()
        said = self.refused()
        self.assertIn(mergecheck.BEHIND, said)
        self.assertIn("origin/main", said)

    def test_brought_up_to_date_without_a_code_change_it_merges_on_the_same_word(self):
        self.behind()
        git(["fetch", "-q", "origin"], self.repo)
        git(["merge", "-q", "--no-edit", "origin/main"], self.repo)
        self.green()
        self.assert_merges()


class TestOneMergeAtATimePerRepository(DiffCase):
    def test_a_second_session_waits_while_the_first_holds_the_lane(self):
        ctx = self.ctx()
        self.assertEqual("", mergecheck.take_the_lane(ctx, "s1", {"number": 48, "branch": "feat/x"}))
        said = mergecheck.take_the_lane(ctx, "s2", {"number": 49, "branch": "feat/y"})
        self.assertIn(mergecheck.LANE_TAKEN, said)
        self.assertIn("#48", said)

    def test_the_holder_takes_it_again(self):
        ctx = self.ctx()
        mergecheck.take_the_lane(ctx, "s1", {"number": 48, "branch": "feat/x"})
        self.assertEqual("", mergecheck.take_the_lane(ctx, "s1", {"number": 48, "branch": "feat/x"}))

    def test_a_lane_left_by_a_dead_merge_frees_itself(self):
        ctx = self.ctx()
        mergecheck.take_the_lane(ctx, "s1", {"number": 48, "branch": "feat/x"})
        path = store.tier_b(ctx, mergecheck.LANE_FILE)
        held = store.read_json(path, default={})
        store.write_json(path, {**held, "at": time.time() - mergecheck.LANE_SECONDS - 1})
        self.assertEqual("", mergecheck.take_the_lane(ctx, "s2", {"number": 49, "branch": "feat/y"}))

    def test_a_merge_that_ran_frees_the_lane_and_one_that_never_reported_holds_it(self):
        self.ready()
        self.merge()
        self.assertIsNotNone(mergecheck.lane_holder(self.ctx()), "the judged merge took no lane")
        store.tier_b(self.ctx(), mergecheck.LANE_FILE).unlink()
        proc = self.ran("Bash", {"command": MERGE})
        self.assertNotEqual("deny", self.decision(proc), self.reason(proc))
        self.assertIsNone(mergecheck.lane_holder(self.ctx()), "the merge that ran kept the lane")


class TestHeavyRunsAreOnePerMachine(DiffCase):
    def run_one(self, *command: str) -> subprocess.Popen:
        env = {**os.environ, "XDG_CACHE_HOME": str(self.tmp / "cache")}
        return subprocess.Popen(
            [sys.executable, str(BIN / "claude-bp-ci"), ci.ONE_AT_A_TIME, "--", *command],
            cwd=str(self.repo), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True)

    def test_a_second_run_waits_for_the_first_and_says_for_whom(self):
        first = self.run_one(sys.executable, "-c", "import time; time.sleep(2)")
        time.sleep(0.7)
        second = self.run_one(sys.executable, "-c", "print('second ran')")
        out, err = second.communicate(timeout=60)
        first.communicate(timeout=60)
        self.assertEqual(0, second.returncode, err)
        self.assertIn("second ran", out)
        self.assertIn("waited", err)
        self.assertIn("time.sleep(2)", err)

    def test_the_exit_status_is_the_runs(self):
        proc = self.run_one(sys.executable, "-c", "raise SystemExit(3)")
        proc.communicate(timeout=60)
        self.assertEqual(3, proc.returncode)

    def test_the_pre_push_hook_runs_its_checks_through_it(self):
        self.assertIn(ci.ONE_AT_A_TIME, ci.hook_body(self.ctx()))


class TestTheWordSurvivesARebaseThatChangesNoCode(DiffCase):
    def test_a_rebase_onto_a_moved_trunk_keeps_the_word(self):
        self.ready()
        git(["checkout", "-q", "main"], self.repo)
        self.write("trunk.txt", "moved on\n")
        self.commit("the trunk moves on")
        git(["checkout", "-q", "feat/x"], self.repo)
        git(["rebase", "-q", "main"], self.repo)
        self.green()
        self.assert_merges()

    def test_a_code_change_after_the_word_puts_it_to_the_founder_again(self):
        self.ready()
        self.change("src/app.py", "x = 3\n")
        said = self.refused()
        self.assertIn(mergecheck.CODE_CHANGED, said)
        self.accept()
        self.assert_merges()


class TestWhatDecidesGreenMergesOnTheFoundersWord(DiffCase):
    def test_a_workflow_change_is_put_to_the_founder_and_their_word_after_it_merges(self):
        self.ready({"src/app.py": "x = 1\n", ".github/workflows/ci.yml": "on: push\n"})
        said = self.refused()
        self.assertIn(pullrequest.DECIDES_GREEN, said)
        self.assertIn(".github/workflows/ci.yml", said)
        self.assertIn("Tell the founder", said)
        self.accept()
        self.assert_merges()

    def test_the_files_that_decide_green_are_named_narrowly(self):
        for path in ("Makefile", "ci/rules.mk", ".github/workflows/x.yml", "pytest.ini",
                     "backend/tox.ini", "conftest.py", "jest.config.js"):
            self.assertTrue(mergecheck.decides_green(path), path)
        for path in ("tests/conftest.py", "src/make.py", "docs/Makefile.md", "pyproject.toml"):
            self.assertFalse(mergecheck.decides_green(path), path)


class TestTheRouteIsReadOffTheDiff(DiffCase):
    BIG = "".join(f"value_{n} = {n}\n" for n in range(120))

    def test_a_change_past_a_hundred_logic_lines_needs_a_review(self):
        self.ready({"src/big.py": self.BIG})
        said = self.refused()
        self.assertIn(mergecheck.UNREVIEWED, said)
        self.assertIn("120", said)

    def test_lock_files_assets_and_docs_are_not_logic(self):
        self.ready({"src/app.py": "x = 1\n", "package-lock.json": self.BIG,
                    "uv.lock": self.BIG, "docs/guide.md": self.BIG,
                    "src/generated/api_pb2.py": self.BIG})
        self.assert_merges()

    def test_a_small_change_to_a_risky_path_needs_a_review(self):
        self.ready({"src/auth/login.py": "ok = True\n"})
        said = self.refused()
        self.assertIn(mergecheck.UNREVIEWED, said)
        self.assertIn("auth", said)

    def test_a_review_started_on_the_diff_as_it_stands_lets_it_through(self):
        self.ready({"src/big.py": self.BIG})
        self.reviewed()
        self.assert_merges()

    def test_a_code_commit_after_the_review_asks_for_another(self):
        self.ready({"src/big.py": self.BIG})
        self.reviewed()
        self.change("src/big.py", self.BIG + "late = 1\n")
        self.accept()
        said = self.refused()
        self.assertIn(mergecheck.UNREVIEWED, said)


class TestAMigrationsWholeDiffIsRead(DiffCase):
    def migrated(self, body: str, name: str = "migrations/0002_change.sql") -> None:
        self.ready({name: body})
        self.reviewed()

    def test_a_drop_waits_for_the_founders_migration_word(self):
        self.migrated("DROP TABLE users;\n")
        said = self.refused()
        self.assertIn(mergecheck.DESTRUCTIVE, said)
        self.assertIn("`+migration`", said)

    def test_a_delete_without_where_waits_for_it_too(self):
        self.migrated("DELETE FROM users;\n")
        self.assertIn(mergecheck.DESTRUCTIVE, self.refused())

    def test_an_update_without_where_waits_for_it_too(self):
        self.migrated("UPDATE users SET active = false;\n")
        self.assertIn(mergecheck.DESTRUCTIVE, self.refused())

    def test_a_delete_with_where_is_noted_and_merges(self):
        self.migrated("DELETE FROM users WHERE id = 1;\n")
        self.assert_merges()
        ctx = self.ctx()
        judged = mergecheck.judge(ctx, pullrequest.outstanding(ctx)[0], "main", "feat/x", "s1", "")
        self.assertTrue(any(mergecheck.DATA_NOTED in note for note in judged.notes), judged.notes)

    def test_a_drop_only_in_the_rollback_half_merges(self):
        self.migrated("def upgrade():\n    op.create_table('t')\n\n\n"
                      "def downgrade():\n    op.drop_table('t')\n",
                      name="alembic/versions/0002_t.py")
        self.assert_merges()

    def test_the_founders_word_lets_it_through_and_is_spent_by_the_merge(self):
        self.migrated("DROP TABLE users;\n")
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": "+migration"})
        proc = self.ran("Bash", {"command": MERGE})
        self.assertNotEqual("deny", self.decision(proc), self.reason(proc))
        self.assertFalse(config.approved(self.ctx(), config.APPROVE_MIGRATION),
                         "the word outlived the merge it allowed")


class TestTheStampsThisGateWroteOutliveTheOldRepair(DiffCase):
    """Repair 0029 took every green's tree away, including those a gate past the defect it
    repairs had written: a pass of the very commit being merged, recorded before the clone's
    first session start, then stood for no commit at all."""

    def test_a_stamp_of_this_gate_is_kept_and_one_from_before_1_69_is_taken(self):
        from claude_bestpractice import migrate

        ctx = self.ctx()
        self.write("src/app.py", "x = 1\n")
        self.commit("the work")
        self.green()
        old = store.tier_b(ctx, evidence.GREEN_DIR, "feat-old.json")
        store.write_json(old, {"command": ["pytest"], "tree": "abc", "gate": "1.60.0"})
        migrate._unstamp_greens_a_changed_tracked_file_could_hide(ctx)
        self.assertTrue(evidence.last_green(ctx)["tree"], "this gate's stamp was taken")
        self.assertNotIn("tree", store.read_json(old, default={}))


class TestTheRepairStampsWhatAnEarlierWordWasSaidAbout(DiffCase):
    def test_a_record_with_an_accepted_commit_and_no_diff_gets_its_diff(self):
        self.ready()
        record = pullrequest.outstanding(self.ctx())[0]
        self.assertTrue(record.get(pullrequest.MERGE_ACCEPTED_ON), "the fixture")
        pullrequest._write(self.ctx(), {key: value for key, value in record.items()
                                        if key != pullrequest.MERGE_ACCEPTED_PATCH})
        self.assertEqual("1", pullrequest.stamp_the_accepted_diffs(self.ctx()))
        self.assertTrue(pullrequest.outstanding(self.ctx())[0].get(
            pullrequest.MERGE_ACCEPTED_PATCH))

