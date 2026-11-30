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

from helpers import BIN, add_origin, another_clone, git, queued, stub_program
from test_a_merge_takes_the_pushed_commit import MERGE, MergeCase

from claude_bestpractice import ci, config, evidence, mergecheck, pullrequest, sqlscan, store
from claude_bestpractice.gitctx import resolve

REVIEWER = "bestpractice:independent-reviewer"


def unguarded(body: str, path: str) -> bool:
    """Does `body`, the migration `path`, DELETE or UPDATE rows with no WHERE of their own?"""
    return any(found.kind == sqlscan.ROWS for found in sqlscan.findings(body, path))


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
    """`gh` first on PATH, answering `pr view` and logging every call it is asked."""

    def setUp(self) -> None:
        super().setUp()
        self.stubs = self.tmp / "stubs"
        self.stubs.mkdir()
        self.calls = self.tmp / "gh-calls.log"
        stub_program(self.stubs, "gh",
                     "#!/bin/sh\n"
                     'printf \'%s\\n\' "$*" >> "$FAKE_GH_LOG"\n'
                     'if [ "$1" = pr ] && [ "$2" = view ]; then printf \'%s\' "$FAKE_GH_VIEW"; '
                     "exit 0; fi\n"
                     "exit 1\n")

    def github(self, checks: list[dict], head: str = ""):
        view = {"headRefOid": head or git(["rev-parse", "HEAD"], self.repo),
                "statusCheckRollup": checks}
        return mock.patch.dict(os.environ, {
            "PATH": f"{self.stubs}{os.pathsep}{os.environ.get('PATH', '')}",
            "FAKE_GH_VIEW": json.dumps(view),
            "FAKE_GH_LOG": str(self.calls),
        })

    def asked(self) -> list[str]:
        """Every `gh` call made, in order."""
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def judged(self):
        return mergecheck.judge(self.ctx(), pullrequest.outstanding(self.ctx())[0], "main",
                                "feat/x", "s1", "")

    FAILED = {"__typename": "CheckRun", "name": "check", "status": "COMPLETED",
              "conclusion": "FAILURE",
              "detailsUrl": "https://github.com/o/r/actions/runs/1/job/77"}

    def jobs(self, count: int) -> list[dict]:
        """`count` failed jobs of one workflow run, as GitHub lists billing-refused ones."""
        return [{**self.FAILED, "name": f"job{n}",
                 "detailsUrl": f"https://github.com/o/r/actions/runs/1/job/{70 + n}"}
                for n in range(count)]


class TestGitHubChecksHoldNothing(GitHubCase):
    """> мы вообще не должны упираться в github action мы же все локально всегда делаем"""

    def test_five_failed_jobs_merge_and_are_one_note(self):
        """Five billing-refused jobs read as `failed: [job3, job4]` past a three-read
        allowance, a refusal the founder's `+merge` did not clear."""
        self.ready()
        with self.github(self.jobs(5)):
            self.assert_merges()
            notes = self.judged().notes
        said = [note for note in notes if mergecheck.CHECKS_NOT_REQUIRED in note]
        self.assertEqual(1, len(said), notes)
        self.assertIn("job0", said[0])

    def test_no_network_is_spent_on_the_checks(self):
        self.ready()
        with self.github(self.jobs(5)):
            self.judged()
        self.assertEqual([], [call for call in self.asked() if not call.startswith("pr view")])

    def test_a_check_still_running_holds_nothing_and_neither_does_auto(self):
        self.ready()
        running = {**self.FAILED, "status": "IN_PROGRESS", "conclusion": ""}
        with self.github([running]):
            self.assert_merges()
            proc = self.tool("Bash", {"command": "gh pr merge 48 --auto --squash"})
        self.assertNotEqual("deny", self.decision(proc), self.reason(proc))

    def test_a_head_github_has_that_this_clone_did_not_judge_holds_the_merge(self):
        self.ready()
        with self.github([], head="f" * 40):
            said = self.refused()
        self.assertIn(mergecheck.GITHUB_MOVED, said)

    def test_passing_checks_are_not_noted(self):
        self.ready()
        passed = {**self.FAILED, "conclusion": "SUCCESS"}
        with self.github([passed]):
            notes = self.judged().notes
        self.assertEqual([], [note for note in notes if mergecheck.CHECKS_NOT_REQUIRED in note])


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

    def test_a_merge_a_later_gate_refuses_leaves_the_lane_free(self):
        """Refused after the merge gate let it through, it never runs, and no PostToolUse
        gives the lane back: held, it stood fifteen minutes against every other session."""
        self.ready()
        proc = self.merge_with(" --body '\n<<<<<<< ours\nkept\n=======\ntheirs\n>>>>>>> b\n'")
        self.assertEqual("deny", self.decision(proc), "the conflict markers went through")
        self.assertIn("conflict markers", self.reason(proc))
        self.assertIsNone(mergecheck.lane_holder(self.ctx()), "a refused merge holds the lane")

    def merge_with(self, tail: str):
        return self.tool("Bash", {"command": MERGE + tail})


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

    def test_the_wait_says_up_front_how_long_it_may_be(self):
        """A push waited behind another repository's `make check-fast`, told only how long that run
        had gone so far: the session could not tell a wait of seconds from one of minutes."""
        slow = (sys.executable, "-c", "import time; time.sleep(1.5)")
        self.run_one(*slow).communicate(timeout=60)
        first = self.run_one(*slow)
        time.sleep(0.7)
        second = self.run_one(sys.executable, "-c", "print('second ran')")
        err = second.communicate(timeout=60)[1]
        first.communicate(timeout=60)
        waiting = err.splitlines()[0]
        self.assertIn("time.sleep(1.5)", waiting)
        self.assertRegex(waiting, r"its last run took \d+s")

    def test_a_run_never_timed_says_so(self):
        first = self.run_one(sys.executable, "-c", "import time; time.sleep(1.5)")
        time.sleep(0.7)
        err = self.run_one(sys.executable, "-c", "pass").communicate(timeout=60)[1]
        first.communicate(timeout=60)
        self.assertIn("no run of it has finished here before", err.splitlines()[0])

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

    LINES = [f"line_{n} = {n}\n" for n in range(1, 11)]

    def near_the_hunk(self) -> None:
        """The word on a change to line 5 of a file the trunk has; then the trunk adds a line
        after line 7, inside the three lines of context `git diff` shows by default, and the
        branch is rebased onto it cleanly."""
        git(["checkout", "-q", "main"], self.repo)
        self.write("src/app.py", "".join(self.LINES))
        self.commit("the module")
        git(["checkout", "-q", "feat/x"], self.repo)
        git(["rebase", "-q", "main"], self.repo)
        changed = self.LINES[:4] + ["line_5 = 50\n"] + self.LINES[5:]
        self.ready({"src/app.py": "".join(changed)})
        git(["checkout", "-q", "main"], self.repo)
        self.write("src/app.py", "".join(self.LINES[:7] + ["added = 1\n"] + self.LINES[7:]))
        self.commit("the trunk adds a line near the hunk")
        git(["checkout", "-q", "feat/x"], self.repo)
        git(["rebase", "-q", "main"], self.repo)
        self.green()

    def test_a_clean_rebase_over_a_trunk_change_near_the_hunk_keeps_the_word(self):
        self.near_the_hunk()
        self.assert_merges()

    def test_a_code_change_after_such_a_rebase_does_not_keep_it(self):
        self.near_the_hunk()
        self.change("src/app.py", (self.repo / "src/app.py").read_text() + "late = 1\n")
        self.assertIn(mergecheck.CODE_CHANGED, self.refused())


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
                     "backend/tox.ini", "conftest.py", "tests/conftest.py", "jest.config.js"):
            self.assertTrue(mergecheck.decides_green(path), path)
        for path in ("src/make.py", "docs/Makefile.md", "pyproject.toml"):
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
                    "src/generated/api_pb2.py": "# Generated by the protocol buffer compiler.  "
                                                "DO NOT EDIT!\n" + self.BIG})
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


class TestTheReviewersVerdictHoldsTheMerge(DiffCase):
    """Issue #426. `claude-bp status` said "ready to merge" while the `independent-reviewer` had
    come back blocking four times on the same branch (5, 3, 2, 1 blocking): only its start was
    recorded, and its `VERDICT:` line was read nowhere."""

    def came_back(self, text: str, agent: str = "a1") -> None:
        """The reviewer started on the diff as it stands and returned `text`, its PostToolUse
        as Claude Code 2.1.331 hands one that ran in the foreground."""
        self.gate("subagent-brief", {"session_id": "s1", "hook_event_name": "SubagentStart",
                                     "agent_id": agent, "agent_type": REVIEWER})
        self.gate("pr-opened", {
            "session_id": "s1", "hook_event_name": "PostToolUse", "tool_name": "Agent",
            "tool_use_id": f"toolu_{agent}",
            "tool_input": {"subagent_type": REVIEWER, "description": "review the diff",
                           "prompt": "End with VERDICT: 0 blocking if nothing blocks."},
            "tool_response": {"status": "completed", "agentId": agent, "agentType": REVIEWER,
                              "content": [{"type": "text", "text": text}]}})

    def replied_in_the_background(self, reply: str) -> None:
        """Reviewer a1, sent to the background, came back with `reply`: the entries Claude Code
        2.1.331 writes to the transcript, its task notification the last, which no hook is handed."""
        now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + 1))
        entries = [
            {"type": "assistant", "timestamp": now, "message": {"content": [
                {"type": "tool_use", "id": "toolu_1", "name": "Agent",
                 "input": {"subagent_type": REVIEWER, "run_in_background": True}}]}},
            {"type": "user", "timestamp": now,
             "toolUseResult": {"isAsync": True, "status": "async_launched", "agentId": "a1"},
             "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1",
                                      "content": "launched"}]}},
            {"type": "queue-operation", "operation": "enqueue", "timestamp": now,
             "content": "<task-notification>\n<task-id>a1</task-id>\n"
                        "<tool-use-id>toolu_1</tool-use-id>\n<status>completed</status>\n"
                        f"<result>{reply}</result>\n</task-notification>"},
        ]
        with self.transcript.open("a", encoding="utf-8") as handle:
            for entry in entries:
                handle.write(json.dumps(entry, separators=(",", ":")) + "\n")

    BLOCKING = "1. src/app.py:1 divides by zero on an empty cart.\n\nVERDICT: 2 blocking, 1 worth fixing"

    def test_a_blocking_verdict_holds_the_merge(self):
        self.ready()
        self.came_back(self.BLOCKING)
        said = self.refused()
        self.assertIn(pullrequest.REVIEW_BLOCKING, said)
        self.assertIn("2 blocking", said)

    def test_the_status_line_says_it_is_blocked(self):
        self.ready()
        record = pullrequest._records(self.ctx())["feat/x"]
        pullrequest.hand_off(self.ctx(), record, [], "s1")
        self.came_back(self.BLOCKING)
        listed = pullrequest._records(self.ctx())["feat/x"].get("blockers") or []
        self.assertTrue(any(pullrequest.REVIEW_BLOCKING in item for item in listed), listed)

    def test_a_later_clean_verdict_on_the_same_diff_lets_it_through(self):
        self.ready()
        self.came_back(self.BLOCKING, "a1")
        self.came_back("Nothing blocks.\nVERDICT: 0 blocking", "a2")
        self.assert_merges()

    def test_a_code_change_after_it_is_not_held_by_it(self):
        self.ready()
        self.came_back(self.BLOCKING)
        self.change("src/app.py", "x = 2\n")
        self.accept()
        self.assert_merges()

    def test_the_founders_word_after_it_was_shown_merges_past_it(self):
        self.ready()
        self.came_back(self.BLOCKING)
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())
        self.accept()
        self.assert_merges()

    def test_a_reply_with_no_count_records_nothing(self):
        self.ready()
        self.came_back("Verdict: approve. Nothing blocks the change.")
        self.assert_merges()

    def test_the_sessions_prompt_quoting_the_format_is_not_its_verdict(self):
        """Sent to the background, the call returns at once with the prompt and no reply."""
        self.ready()
        self.gate("pr-opened", {
            "session_id": "s1", "hook_event_name": "PostToolUse", "tool_name": "Agent",
            "tool_use_id": "toolu_a1",
            "tool_input": {"subagent_type": REVIEWER, "run_in_background": True},
            "tool_response": {"isAsync": True, "status": "async_launched", "agentId": "a1",
                              "prompt": "End with VERDICT: 3 blocking or VERDICT: 0 blocking."}})
        self.assert_merges()

    def test_a_background_reviewers_verdict_is_read_from_the_transcript(self):
        """Its reply reaches the chat as a task notification, which no hook is handed."""
        self.ready()
        self.gate("subagent-brief", {"session_id": "s1", "hook_event_name": "SubagentStart",
                                     "agent_id": "a1", "agent_type": REVIEWER})
        self.replied_in_the_background("Two bugs.\nVERDICT: 3 blocking, 0 worth fixing")
        said = self.refused()
        self.assertIn(pullrequest.REVIEW_BLOCKING, said)
        self.assertIn("3 blocking", said)

    def test_a_reply_heard_before_its_start_was_kept_is_read_back_at_the_merge(self):
        """The founder's own branch: four reviews came back under 2.24.2, which kept only that
        each started. Their replies are in the transcript, after the commit they read."""
        self.ready()
        self.gate("subagent-brief", {"session_id": "s1", "hook_event_name": "SubagentStart",
                                     "agent_type": REVIEWER})
        now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + 1))
        entries = [
            {"type": "assistant", "timestamp": now, "message": {"content": [
                {"type": "tool_use", "id": "toolu_9", "name": "Agent",
                 "input": {"subagent_type": REVIEWER}}]}},
            {"type": "user", "timestamp": now,
             "toolUseResult": {"status": "completed", "agentId": "a9", "agentType": REVIEWER,
                               "content": [{"type": "text", "text": "VERDICT: 5 blocking"}]},
             "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_9",
                                      "content": [{"type": "text", "text": "VERDICT: 5 blocking"}]}]}},
        ]
        with self.transcript.open("a", encoding="utf-8") as handle:
            for entry in entries:
                handle.write(json.dumps(entry, separators=(",", ":")) + "\n")
        self.assertIn("5 blocking", self.refused())

    def test_another_branchs_clean_verdict_clears_nothing_here(self):
        """Review finding on 2.25.0: a reviewer whose start was recorded on another branch came
        back clean, and was filed against this branch's diff, which then merged."""
        self.ready()
        self.came_back(self.BLOCKING, "a1")
        elsewhere = mergecheck._reviews_file(self.ctx(), "feat/other")
        store.write_json(elsewhere, {"branch": "feat/other", mergecheck.STARTED: {
            "a7": {"patch": "0" * 40, "head": "1" * 40}}})
        self.gate("pr-opened", {
            "session_id": "s1", "hook_event_name": "PostToolUse", "tool_name": "Agent",
            "tool_use_id": "toolu_a7", "tool_input": {"subagent_type": REVIEWER},
            "tool_response": {"status": "completed", "agentId": "a7", "agentType": REVIEWER,
                              "content": [{"type": "text", "text": "VERDICT: 0 blocking"}]}})
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())
        held = store.read_json(elsewhere, default={})
        self.assertIn("a7", held.get(mergecheck.VERDICTS) or {})

    def test_a_verdict_is_heard_from_a_tree_on_another_branch(self):
        """Review finding on 2.25.0: a background reviewer's reply, read back where the merge
        runs, was filed only under that tree's branch, and the branch it reviewed merged."""
        self.ready()
        self.gate("subagent-brief", {"session_id": "s1", "hook_event_name": "SubagentStart",
                                     "agent_id": "a1", "agent_type": REVIEWER})
        other = self.tmp / "on-main"
        git(["worktree", "add", "-q", "-b", "feat/elsewhere", str(other)], self.repo)
        self.replied_in_the_background("VERDICT: 4 blocking")
        self.assertEqual(1, mergecheck.hear_the_reviews(resolve(other), str(self.transcript)))
        record = pullrequest._records(self.ctx())["feat/x"]
        self.assertTrue(mergecheck.blocking_review(self.ctx(), record, "feat/x"))

    def test_an_unrecorded_reply_is_not_filed_where_no_review_started(self):
        """Re-review finding on 2.25.0: a reply whose start no branch recorded, heard from a tree
        whose branch no review started on, was filed there and held its pull request."""
        self.ready()
        self.gate("subagent-brief", {"session_id": "s1", "hook_event_name": "SubagentStart",
                                     "agent_id": "a1", "agent_type": REVIEWER})
        other = self.tmp / "on-y"
        git(["worktree", "add", "-q", "-b", "feat/y", str(other)], self.repo)
        self.assertFalse(mergecheck.heard_a_review(resolve(other), "a9", "VERDICT: 3 blocking",
                                                   time.time() + 5))
        self.assertFalse(mergecheck._reviews_file(self.ctx(), "feat/y").exists())

    def test_the_last_verdict_line_is_the_one_read(self):
        self.assertEqual(1, mergecheck.verdict_in("VERDICT: 5 blocking\n…\n**VERDICT: 1 blocking, 2 worth fixing**"))
        self.assertIsNone(mergecheck.verdict_in("Verdict: approve."))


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

    def test_an_update_whose_values_are_quoted_is_read_to_its_where(self):
        """`'g', source` ended the statement at the quote and comma: 20 of fuddy's 248 SQL
        migrations were held for a WHERE they have."""
        self.migrated("UPDATE foods SET unit = 'g', source = 'usda' WHERE id = 1;\n"
                      "UPDATE foods SET name = COALESCE(name, '') WHERE name IS NULL;\n")
        self.assert_merges()

    def test_sql_statements_end_at_their_semicolon_only(self):
        sql = "migrations/0003_x.sql"
        for guarded in ("UPDATE foods SET unit = 'g', source = 'usda' WHERE id = 1;",
                        "UPDATE foods SET name = COALESCE(name, '')\n\nWHERE name IS NULL;",
                        "DELETE FROM x WHERE (a, b) = ('1', '2');"):
            self.assertFalse(unguarded(guarded, sql), guarded)
        for losing in ("DELETE FROM x;\nSELECT 1 WHERE true;",
                       "UPDATE foods SET unit = 'g', source = 'usda';\nDELETE FROM y WHERE id = 1;",
                       "DELETE FROM x"):
            self.assertTrue(unguarded(losing, sql), losing)

    def test_a_semicolon_inside_a_quoted_value_ends_nothing(self):
        """`summary = 'цепочка аминокислот; активный компонент'` ended the statement before its
        WHERE: 12 of fuddy's 244 SQL migrations were held, none of them losing a row."""
        sql = "migrations/0202_x.sql"
        for guarded in ("UPDATE t SET summary = 'a; b', x = 'it''s; fine' WHERE code = 'e1';",
                        "UPDATE t SET body = $$one; two$$ WHERE id = 1;",
                        "UPDATE t SET body = $q$one; two$q$ WHERE id = 1;"):
            self.assertFalse(unguarded(guarded, sql), guarded)
        self.assertTrue(unguarded("UPDATE t SET summary = 'a; WHERE b';", sql))
        py = "alembic/versions/0003_x.py"
        self.assertFalse(unguarded(
            'op.execute("UPDATE t SET s = \'a; b\' WHERE id = 1")', py))

    def test_python_sql_ends_at_its_semicolon_or_its_string_literal(self):
        py = "alembic/versions/0003_x.py"
        for guarded in ('op.execute("UPDATE foods SET unit = \'g\', source = \'usda\' WHERE id = 1")',
                        'op.execute("""\nUPDATE foods SET name = COALESCE(name, \'\')\n'
                        'WHERE name IS NULL\n""")',
                        "op.execute('DELETE FROM x WHERE id = 1')"):
            self.assertFalse(unguarded(guarded, py), guarded)
        for losing in ('op.execute("DELETE FROM x")\nop.execute("SELECT 1 WHERE true")',
                       'op.execute("""\nUPDATE foods SET unit = \'g\', source = \'usda\'\n""")\n'
                       'op.execute("DELETE FROM y WHERE id = 1")',
                       'op.execute("DELETE FROM x; SELECT 1 WHERE true")'):
            self.assertTrue(unguarded(losing, py), losing)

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


    def test_the_word_sent_while_the_session_worked_lets_it_through(self):
        """Final review of 2.25.0: `blockers` listed the drop before the transcript was read,
        and `judge`, which read the word there, could not take that copy back."""
        self.migrated("DROP TABLE users;\n")
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(queued("+migration", time.time() + 1)) + "\n")
        proc = self.ran("Bash", {"command": MERGE})
        self.assertNotEqual("deny", self.decision(proc), self.reason(proc))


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

    def test_a_diff_stamped_with_three_lines_of_context_is_stamped_again(self):
        """Stamped before the diff was read with no context, the id is another algorithm's,
        and the next rebase would put the merge to the founder again."""
        self.ready()
        record = pullrequest.outstanding(self.ctx())[0]
        pullrequest._write(self.ctx(), {**record, pullrequest.MERGE_ACCEPTED_PATCH: "0" * 40})
        self.assertEqual("1", pullrequest.stamp_the_accepted_diffs(self.ctx()))
        self.assertEqual(
            mergecheck.patch_of(self.ctx(), record, record[pullrequest.MERGE_ACCEPTED_ON]),
            pullrequest.outstanding(self.ctx())[0][pullrequest.MERGE_ACCEPTED_PATCH])
        self.assertEqual("", pullrequest.stamp_the_accepted_diffs(self.ctx()))


class TestAFetchOutOfTimeIsStoppedTheWayGitCleansUp(DiffCase):
    def test_a_call_past_its_time_is_sent_sigterm_before_any_sigkill(self):
        """SIGKILLed mid-update, `git fetch` leaves `<ref>.lock` behind and every later fetch
        and push of the clone fails on it; on SIGTERM git removes its lock files."""
        stubs = self.tmp / "stubs"
        stubs.mkdir()
        marker = self.tmp / "terminated"
        slow = stub_program(stubs, "slow", "#!/bin/sh\n"
                            f"trap 'echo term > \"{marker}\"; exit 143' TERM\n"
                            "sleep 20 &\nwait\n")
        started = time.monotonic()
        self.assertIsNone(mergecheck._run(self.ctx(), [str(slow)], 0.5, None))
        self.assertLess(time.monotonic() - started, 10)
        self.assertTrue(marker.exists(), "the call was killed, not terminated")

