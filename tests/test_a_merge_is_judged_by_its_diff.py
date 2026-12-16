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
import re
import subprocess
import sys
import time
import unittest
from unittest import mock

from helpers import BIN, add_origin, another_clone, git, queued, stub_program
from test_a_merge_takes_the_pushed_commit import MERGE, MergeCase

from vibecode_bestway import ci, config, evidence, mergecheck, pullrequest, sqlscan, store
from vibecode_bestway.gitctx import resolve

REVIEWER = "vibecode-bestway:independent-reviewer"


def verdict_in(text: str) -> int | None:
    """The blocking count a reviewer's reply gives, as the merge gate reads it."""
    return mergecheck._verdict_line(text)[0]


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
        """An `independent-reviewer` started in this tree read the diff as it stands and came back
        clean, naming it: a start alone counts for nothing (card 0102)."""
        self.came_back("Nothing blocks.\nVERDICT: 0 blocking")

    def diff_id(self) -> str:
        """The id a reviewer's brief hands it for the diff at this tree's HEAD."""
        return mergecheck.patch_of(self.ctx(), mergecheck._record_here(self.ctx()), "HEAD")[:8]

    @staticmethod
    def naming(text: str, named: str) -> str:
        """`text` with each verdict line naming the diff `named`, as the definition asks."""
        return re.sub(r"(VERDICT: \d+ blocking)(?! on)", rf"\1 on {named}", text)

    def brief(self, agent: str) -> str:
        """The reviewer `agent` started in this tree: what its SubagentStart brief hands it."""
        proc = self.gate("subagent-brief", {"session_id": "s1", "hook_event_name": "SubagentStart",
                                            "agent_id": agent, "agent_type": REVIEWER})
        return json.loads(proc.stdout or "{}").get("hookSpecificOutput", {}).get(
            "additionalContext", "")

    def came_back(self, text: str, agent: str = "a1") -> str:
        """The reviewer started on the diff as it stands and returned `text`, its verdict naming
        that diff, its PostToolUse as Claude Code 2.1.331 hands one that ran in the foreground.
        What its brief said."""
        said = self.brief(agent)
        text = self.naming(text, self.diff_id())
        self.gate("pr-opened", {
            "session_id": "s1", "hook_event_name": "PostToolUse", "tool_name": "Agent",
            "tool_use_id": f"toolu_{agent}",
            "tool_input": {"subagent_type": REVIEWER, "description": "review the diff",
                           "prompt": "End with VERDICT: 0 blocking if nothing blocks."},
            "tool_response": {"status": "completed", "agentId": agent, "agentType": REVIEWER,
                              "content": [{"type": "text", "text": text}]}})
        return said

    def delta_files(self, brief: str) -> set[str]:
        """The files the command a delta brief hands its reviewer shows a change in, run as the
        reviewer runs it: in this tree, `vbw` being the plugin's own (card 0209)."""
        found = re.search(r"`vbw (diff-since [^`]*)`", brief)
        self.assertIsNotNone(found, brief)
        shown = subprocess.run([sys.executable, str(BIN / "vbw"), *found.group(1).split()],
                               cwd=self.repo, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, shown.returncode, shown.stderr)
        return set(re.findall(r"(?m)^diff --git a/(\S+) b/", shown.stdout))


class TestTheSuiteMustHavePassedOnTheHead(DiffCase):
    def test_a_green_of_an_earlier_commit_does_not_stand_for_the_head(self):
        self.has_a_suite()
        self.ready()
        self.write("src/app.py", "x = 2\n")
        self.commit("a commit nothing ran on")
        said = self.refused()
        self.assertIn(mergecheck.NOT_GREEN_AT_HEAD, said)
        self.assertIn(git(["rev-parse", "HEAD"], self.repo)[:8], said)

    def test_a_green_of_the_head_merges(self):
        self.ready()
        self.assert_merges()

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


class TestGitHubIsNotAsked(GitHubCase):
    """> мы вообще не должны упираться в github action мы же все локально всегда делаем

    GitHub's head and checks were one call and one note on every merge, and right on none of
    them in thirty days (decision 0144)."""

    def test_failed_checks_and_another_head_hold_nothing_and_gh_is_not_asked(self):
        self.ready()
        with self.github(self.jobs(5), head="f" * 40):
            self.assert_merges()
        self.assertEqual([], self.asked())

    def test_a_check_still_running_holds_nothing_and_neither_does_auto(self):
        self.ready()
        running = {**self.FAILED, "status": "IN_PROGRESS", "conclusion": ""}
        with self.github([running]):
            self.assert_merges()
            proc = self.tool("Bash", {"command": "gh pr merge 48 --auto --squash"})
        self.assertNotEqual("deny", self.decision(proc), self.reason(proc))


class TestABranchBehindItsBaseIsBroughtUpToDateFirst(DiffCase):
    def behind(self) -> None:
        self.ready()
        origin = add_origin(self.repo, self.tmp)
        other = another_clone(origin, self.tmp / "other")
        (other / "trunk.txt").write_text("moved on\n")
        git(["add", "-A"], other)
        git(["commit", "-qm", "the trunk moves on"], other)
        git(["push", "-q", "origin", "main"], other)

    def test_a_branch_behind_the_trunk_merges_on_its_own_green(self):
        """Behind its base is no item since decision 0144: the head's green decides."""
        self.behind()
        self.assert_merges()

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

    def lane_holder(self) -> dict | None:
        """The merge holding the lane, or None where it is free."""
        return store.read_json(store.tier_b(self.ctx(), mergecheck.LANE_FILE), default=None) or None

    def test_a_merge_that_ran_frees_the_lane_and_one_that_never_reported_holds_it(self):
        self.ready()
        self.merge()
        self.assertIsNotNone(self.lane_holder(), "the judged merge took no lane")
        store.tier_b(self.ctx(), mergecheck.LANE_FILE).unlink()
        proc = self.ran("Bash", {"command": MERGE})
        self.assertNotEqual("deny", self.decision(proc), self.reason(proc))
        self.assertIsNone(self.lane_holder(), "the merge that ran kept the lane")

    def test_a_merge_a_later_gate_refuses_leaves_the_lane_free(self):
        """Refused after the merge gate let it through, it never runs, and no PostToolUse
        gives the lane back: held, it stood fifteen minutes against every other session."""
        self.ready()
        proc = self.merge_with(" --body '\n<<<<<<< ours\nkept\n=======\ntheirs\n>>>>>>> b\n'")
        self.assertEqual("deny", self.decision(proc), "the conflict markers went through")
        self.assertIn("conflict markers", self.reason(proc))
        self.assertIsNone(self.lane_holder(), "a refused merge holds the lane")

    def merge_with(self, tail: str):
        return self.tool("Bash", {"command": MERGE + tail})


class TestHeavyRunsAreOnePerMachine(DiffCase):
    def run_one(self, *command: str) -> subprocess.Popen:
        env = {**os.environ, "XDG_CACHE_HOME": str(self.tmp / "cache")}
        return subprocess.Popen(
            [sys.executable, str(BIN / "vbw-ci"), ci.ONE_AT_A_TIME, "--", *command],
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

    def test_a_verdict_naming_the_diff_as_it_stands_lets_it_through(self):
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
    """Issue #426. `vbw status` said "ready to merge" while the `independent-reviewer` had
    come back blocking four times on the same branch (5, 3, 2, 1 blocking): only its start was
    recorded, and its `VERDICT:` line was read nowhere."""

    def replied_in_the_background(self, reply: str) -> None:
        """Reviewer a1, sent to the background, came back with `reply` naming the diff at HEAD: the
        entries Claude Code 2.1.331 writes to the transcript, its task notification the last, which
        no hook is handed."""
        reply = self.naming(reply, self.diff_id())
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

    def test_a_code_change_after_it_is_still_held_by_it(self):
        """Card 0102: a fix is new code no reviewer has read; only a verdict on it clears this."""
        self.ready()
        self.came_back(self.BLOCKING)
        self.change("src/app.py", "x = 2\n")
        self.accept()
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())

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

    def test_another_branchs_clean_verdict_clears_nothing_here(self):
        """Review finding on 2.25.0: a reviewer whose start was recorded on another branch came
        back clean, and was filed against this branch's diff, which then merged."""
        self.ready()
        self.came_back(self.BLOCKING, "a1")
        elsewhere = mergecheck._reviews_file(self.ctx(), "feat/other")
        store.write_json(elsewhere, {"branch": "feat/other", mergecheck.STARTED: {
            "0" * 40: {"branch": "feat/other", "head": "1" * 40, "agents": ["a7"]}}})
        self.gate("pr-opened", {
            "session_id": "s1", "hook_event_name": "PostToolUse", "tool_name": "Agent",
            "tool_use_id": "toolu_a7", "tool_input": {"subagent_type": REVIEWER},
            "tool_response": {"status": "completed", "agentId": "a7", "agentType": REVIEWER,
                              "content": [{"type": "text", "text": "VERDICT: 0 blocking on 00000000"}]}})
        self.assertIn(pullrequest.REVIEW_BLOCKING, self.refused())
        held = store.read_json(elsewhere, default={})
        self.assertIn("a7 " + "0" * 40, held.get(mergecheck.VERDICTS) or {})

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
        self.assertEqual(1, verdict_in("VERDICT: 5 blocking\n…\n**VERDICT: 1 blocking, 2 worth fixing**"))
        self.assertIsNone(verdict_in("Verdict: approve."))


class TestAReReviewReadsOnlyWhatChanged(DiffCase):
    """Card 0036: six whole re-reviews of the same two pull requests in one chat, each after a
    small fix. A review of diff D, and one of what changed from D to D', together read D'. The
    reviewer is handed what changed and the earlier findings at SubagentStart; the gate still
    counts a start on the diff as it stands, so nothing about '+merge' or the refusals moves."""

    BIG = TestTheRouteIsReadOffTheDiff.BIG
    FIX = "late = 1\n"
    FINDINGS = ("1. src/big.py:3 divides by zero on an empty cart.\n2. src/big.py:9 leaks the "
                "handle.\n\nVERDICT: 2 blocking, 0 worth fixing")

    def reviewed_then_changed(self, verdict: str, files: dict[str, str] | None = None,
                              start: dict[str, str] | None = None) -> str:
        """`start` (the big change) reviewed with `verdict`, then `files` committed on top and
        the word given again. The head the review read."""
        self.ready(start or {"src/big.py": self.BIG})
        self.came_back(verdict, "a1")
        then = git(["rev-parse", "HEAD"], self.repo)
        for rel, text in (files or {"src/big.py": self.BIG + self.FIX}).items():
            self.write(rel, text)
        self.commit("the fix")
        self.green()
        self.accept()
        return then

    def test_after_a_clean_review_the_refusal_asks_only_for_what_changed(self):
        then = self.reviewed_then_changed("Nothing blocks.\nVERDICT: 0 blocking")
        said = self.refused()
        self.assertIn(mergecheck.UNREVIEWED, said)
        self.assertIn(f"read {then[:8]}", said)
        self.assertIn("only what changed since", said)

    def test_the_next_reviewer_is_handed_what_changed_and_its_verdict_lets_it_through(self):
        then = self.reviewed_then_changed("Nothing blocks.\nVERDICT: 0 blocking")
        brief = self.brief("a1")
        self.assertEqual({"src/big.py"}, self.delta_files(brief))
        self.assertIn(then, brief)
        self.assertIn("VERDICT: 0 blocking", brief)
        self.assertIn(mergecheck.DELTA_REVIEW, brief)
        self.assertIn(mergecheck.UNREVIEWED, self.refused(), "a start alone is no review (card 0102)")
        self.came_back("Fixed as asked.\nVERDICT: 0 blocking", "a1")
        self.assert_merges()

    def test_after_a_blocking_review_the_fix_is_reviewed_with_the_findings_in_hand(self):
        then = self.reviewed_then_changed(self.FINDINGS)
        brief = self.brief("a2")
        self.assertEqual({"src/big.py"}, self.delta_files(brief))
        self.assertIn(then, brief)
        self.assertIn("divides by zero on an empty cart", brief)
        self.assertIn("leaks the handle", brief)

    def test_the_blocking_refusal_says_the_next_reviewer_gets_the_findings(self):
        self.ready({"src/big.py": self.BIG})
        self.came_back(self.FINDINGS, "a1")
        said = self.refused()
        self.assertIn(pullrequest.REVIEW_BLOCKING, said)
        self.assertIn("hands it these findings", said)

    def test_a_change_past_the_threshold_since_the_review_takes_a_whole_review(self):
        more = "".join(f"other_{n} = {n}\n" for n in range(120))
        then = self.reviewed_then_changed("VERDICT: 0 blocking", {"src/more.py": more})
        said = self.refused()
        self.assertIn("120 lines of logic", said)
        self.assertNotIn("only what changed since", said)
        brief = self.brief("a2")
        self.assertNotIn("diff-since", brief)
        self.assertIn(then, brief)
        self.assertIn(mergecheck.WHOLE_REVIEW, brief)

    def test_a_risky_place_the_review_never_read_takes_a_whole_review(self):
        self.reviewed_then_changed("VERDICT: 0 blocking", {"src/auth/login.py": "ok = True\n"})
        said = self.refused()
        self.assertIn("auth", said)
        self.assertNotIn("only what changed since", said)

    def test_a_fix_in_a_risky_place_the_review_read_is_reviewed_as_what_changed(self):
        then = self.reviewed_then_changed("VERDICT: 0 blocking",
                                          {"src/auth/login.py": "ok = False\n"},
                                          start={"src/auth/login.py": "ok = True\n"})
        brief = self.brief("a2")
        self.assertEqual({"src/auth/login.py"}, self.delta_files(brief))
        self.assertIn(then, brief)

    def test_lost_latest_head_keeps_its_blockers_and_requires_the_whole_diff(self):
        self.reviewed_then_changed("Earlier pass.\nVERDICT: 0 blocking")
        self.came_back(self.FINDINGS, "a2")
        path = mergecheck._reviews_file(self.ctx(), "feat/x")
        held = store.read_json(path, default={})
        rows = list(held[mergecheck.VERDICTS].values())
        self.assertEqual([0, 2], [row["blocking"] for row in rows])
        self.change("src/big.py", self.BIG + "late = 2\n")
        self.accept()
        for missing in ("f" * 40, "", "HEAD", self.ctx().head, rows[0]["head"]):
            with self.subTest(head=missing):
                rows[-1]["head"] = missing
                store.write_json(path, held)
                brief = self.brief("a3")
                self.assertIn(mergecheck.WHOLE_REVIEW, brief)
                self.assertIn("divides by zero on an empty cart", brief)
                self.assertNotIn("Earlier pass", brief)
                self.assertNotIn("only what changed since", self.refused())

    def test_a_quoted_path_in_a_new_risky_area_cannot_disappear_from_the_delta(self):
        self.reviewed_then_changed("VERDICT: 0 blocking", {"src/auth/код.py": "ok = True\n"})
        git(["config", "core.quotePath", "true"], self.repo)
        self.assertIn("auth", self.refused())
        self.assertIn(mergecheck.WHOLE_REVIEW, self.brief("a2"))

    @unittest.skipIf(os.name == "nt", "Windows forbids control characters in file names")
    def test_an_ordinary_path_cannot_mask_a_risky_one_with_a_carriage_return(self):
        self.reviewed_then_changed("VERDICT: 0 blocking", {
            "src/auth/log\rin.py": "ok = True\n", "src/other.py": "ok = True\n",
        })
        self.assertIn(mergecheck.WHOLE_REVIEW, self.brief("a2"))
        self.assertNotIn("only what changed since", self.refused())

    def test_a_blocker_survives_an_unchanged_patch_id_and_a_missing_trunk(self):
        self.ready({"src/big.py": self.BIG})
        self.came_back(self.FINDINGS)
        original = self.diff_id()
        for case in ("unchanged", "indentation", "missing trunk"):
            with self.subTest(case=case):
                if case == "indentation":
                    self.change("src/big.py", "    " + self.BIG)
                    self.assertEqual(original, self.diff_id())
                if case == "missing trunk":
                    git(["branch", "-m", "main", "other"], self.repo)
                    self.assertFalse(self.diff_id())
                brief = self.brief("a2")
                self.assertIn("divides by zero on an empty cart", brief)
                self.assertIn(mergecheck.WHOLE_REVIEW, brief)
                if case == "missing trunk":
                    self.assertNotIn("The current diff of this tree", brief)
                    self.assertIn("unverified", brief)

    def test_a_blocking_verdict_kept_without_its_findings_takes_a_whole_review(self):
        """A verdict recorded before card 0036 kept the count and not the findings: a reviewer of
        the fix could not check them, so it reads the whole diff, as every re-review did."""
        self.ready({"src/big.py": self.BIG})
        self.came_back(self.FINDINGS, "a1")
        held = store.read_json(mergecheck._reviews_file(self.ctx(), "feat/x"), default={})
        for row in held[mergecheck.VERDICTS].values():
            row.pop("findings", None)
        store.write_json(mergecheck._reviews_file(self.ctx(), "feat/x"), held)
        self.change("src/big.py", self.BIG + self.FIX)
        self.accept()
        self.assertIn("findings were not kept", self.refused())
        self.assertIn(mergecheck.WHOLE_REVIEW, self.brief("a2"))

    def test_a_trunk_change_brought_in_is_not_part_of_what_changed(self):
        """A base merge brings the trunk's files into `git diff <reviewed> HEAD`; only the
        pull request's own files are the reviewer's."""
        then = self.reviewed_then_changed("VERDICT: 0 blocking")
        git(["checkout", "-q", "main"], self.repo)
        self.write("src/trunk_only.py", "t = 1\n")
        self.commit("on the trunk")
        git(["checkout", "-q", "feat/x"], self.repo)
        git(["merge", "-q", "--no-edit", "main"], self.repo)
        self.green()
        brief = self.brief("a2")
        self.assertEqual({"src/big.py"}, self.delta_files(brief))
        self.assertIn(then, brief)
        self.assertNotIn("trunk_only", brief)

    def test_a_rebase_that_changes_no_code_needs_no_new_review(self):
        self.ready({"src/big.py": self.BIG})
        self.came_back("VERDICT: 0 blocking", "a1")
        git(["checkout", "-q", "main"], self.repo)
        self.write("src/trunk_only.py", "t = 1\n")
        self.commit("on the trunk")
        git(["checkout", "-q", "feat/x"], self.repo)
        git(["rebase", "-q", "main"], self.repo)
        self.green()
        self.assert_merges()

    # A reviewer's whole reply: three findings ranked by damage, the third past 2,500 characters,
    # as the replies measured on this machine run (~3.5-4k characters).
    THREE = ("1. src/big.py:3 divides by zero on an empty cart. " + "Why it matters. " * 90 + "\n"
             "2. src/big.py:9 leaks the handle. " + "Why it matters. " * 90 + "\n"
             "3. src/big.py:12 THIRD-MARK drops the refund. " + "Why it matters. " * 40 + "\n\n"
             "VERDICT: 3 blocking, 0 worth fixing")

    def test_a_whole_reply_reaches_the_next_reviewer_whatever_the_brief_holds(self):
        """Review finding on 2.27.0: findings were cut at 2,500 characters unsaid, so a third
        blocking finding vanished and the delta reviewer was told the rest had been read."""
        self.assertGreater(len(self.THREE), 3_500, "the fixture proves nothing")
        self.reviewed_then_changed(self.THREE)
        brief = self.brief("a2")
        self.assertIn(mergecheck.DELTA_REVIEW, brief)
        where = re.search(r"all of them are in (\S+?):", brief)
        self.assertIsNotNone(where, brief)
        from pathlib import Path

        self.assertIn("THIRD-MARK drops the refund", Path(where.group(1)).read_text(encoding="utf-8"))

    def test_a_blocking_verdict_whose_findings_were_cut_takes_a_whole_review(self):
        """Past `FINDINGS_CHARS` the rest of a reply is not kept: the next reviewer cannot check
        what it never sees, so it reads the whole diff, as for findings never kept."""
        past = "1. src/big.py:3 divides by zero. " + "x" * mergecheck.FINDINGS_CHARS + \
            "\n9. LAST-MARK\nVERDICT: 9 blocking"
        self.ready({"src/big.py": self.BIG})
        self.came_back(past, "a1")
        self.assertIn("reads the whole diff again", self.refused())
        self.change("src/big.py", self.BIG + self.FIX)
        self.accept()
        said = self.refused()
        self.assertIn("findings were cut", said)
        self.assertNotIn("only what changed since", said)
        self.assertIn(mergecheck.WHOLE_REVIEW, self.brief("a2"))

    def test_the_review_section_keeps_to_its_cap_at_its_largest(self):
        since = mergecheck._Since("a" * 40, 9, "f" * mergecheck.FINDINGS_CHARS,
                                  {f"src/file_{n}.py": 1 for n in range(500)},
                                  "; ".join(f"it now touches auth (src/auth/{n}.py)" for n in range(200)),
                                  "b" * 40)
        for whole in (since.whole_because, ""):
            since.whole_because = whole
            self.assertLessEqual(len(mergecheck._review_brief(since, "/tmp/findings.md")),
                                 mergecheck.REVIEW_BRIEF_CHARS)

    def test_a_delta_of_three_hundred_files_is_handed_whole(self):
        """A file list in the brief filled it past ~120 files and the fence cut the list unsaid;
        the command lists them itself."""
        docs = {f"docs/page_{n:03d}.md": f"page {n}\n" for n in range(300)}
        self.reviewed_then_changed("VERDICT: 0 blocking",
                                   {rel: text + "more\n" for rel, text in docs.items()},
                                   start={"src/big.py": self.BIG, **docs})
        brief = self.brief("a2")
        self.assertIn(mergecheck.DELTA_REVIEW, brief)
        self.assertEqual(set(docs), self.delta_files(brief))

    def test_at_its_largest_the_section_leaves_the_founders_newest_words_and_the_card(self):
        """The review section goes first and the fence cuts last: a section of ~3k pushed out
        the founder's newest message and the card. Its room is added to the brief's, and
        the whole stays within what Claude Code keeps of a hook's context."""
        from vibecode_bestway import hookio

        docs = {f"docs/page_{n:03d}.md": f"page {n}\n" for n in range(300)}
        self.ready({"src/big.py": self.BIG, **docs})
        card = self.claim_a_task("s1", "src/big.py")
        for n in range(20):
            self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                         "prompt": f"уточнение NUMBER-{n:02d}: " + "z" * 300})
        self.came_back("1. " + "y" * 9_000 + "\nVERDICT: 4 blocking", "a1")
        for rel, text in docs.items():
            self.write(rel, text + "more\n")
        self.commit("every page")
        self.green()
        # The project's non-goals past the knowledge brief's own budget, as a real one runs.
        self.write(".claude/rules/product.md", "# Product\n\n## Non-goals\n" + "".join(
            f"- **Not thing {n}.** A sentence that says why this is not done here.\n"
            for n in range(40)))
        from vibecode_bestway import knowledge

        self.assertGreater(len(knowledge.subagent_brief(self.ctx(), 1_700)), 1_500,
                           "the fixture proves nothing")
        brief = self.brief("a2")
        self.assertIn("NUMBER-19", brief)
        self.assertIn(f"card {card.id}", brief)
        self.assertLessEqual(len(brief), hookio.MAX_ADDITIONAL_CONTEXT_CHARS)
        self.assertIn(mergecheck.WHOLE_REVIEW, brief)

    def test_the_findings_kept_are_scrubbed_of_credentials(self):
        token = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        self.ready({"src/big.py": self.BIG})
        self.came_back(f"1. src/big.py:1 logs {token}.\nVERDICT: 1 blocking", "a1")
        held = store.read_json(mergecheck._reviews_file(self.ctx(), "feat/x"), default={})
        kept = " ".join(str(row.get("findings")) for row in held[mergecheck.VERDICTS].values())
        self.assertIn("logs", kept)
        self.assertNotIn(token, kept)


class TestOnlyTheMergeGateTellsASessionHowToReview(unittest.TestCase):
    """One source of truth for how a review is asked for: every text that tells a session to
    spawn the `independent-reviewer` is written by `mergecheck._how_to_review`, which knows
    what an earlier review already read. A second wording elsewhere would ask for a whole
    review again, which is the defect card 0036 removed."""

    def test_the_definition_says_what_each_opening_line_asks(self):
        """The brief opens with one of these; the reviewer's definition is where each is
        explained, so a rewording on one side and not the other leaves the reviewer guessing."""
        from pathlib import Path

        root = Path(mergecheck.__file__).resolve().parents[2]
        text = (root / "agents" / "independent-reviewer.md").read_text(encoding="utf-8")
        for line in (mergecheck.DELTA_REVIEW, mergecheck.WHOLE_REVIEW):
            self.assertIn(f'"{line}"', text)

    ASKING = re.compile(
        r"(?i)spawn\W+(?:the\W+|an\W+|a\W+)?\W*`?(?:vibecode-bestway:)?independent-reviewer")

    def asking_in(self, path) -> list[str]:
        """Where `path` holds a string that asks for a reviewer, outside `_how_to_review`."""
        import ast

        tree = ast.parse(path.read_text(encoding="utf-8"))
        allowed = {id(inner) for node in ast.walk(tree) if path.name == "mergecheck.py"
                   and isinstance(node, ast.FunctionDef) and node.name == "_how_to_review"
                   for inner in ast.walk(node)}
        return [f"{path.name}:{node.lineno}" for node in ast.walk(tree)
                if isinstance(node, ast.Constant) and isinstance(node.value, str)
                and self.ASKING.search(node.value) and id(node) not in allowed]

    def test_no_other_string_asks_for_a_reviewer(self):
        from pathlib import Path

        root = Path(mergecheck.__file__).resolve().parents[2]
        sources = [*sorted((root / "lib").rglob("*.py")),
                   *(path for path in sorted((root / "bin").iterdir())
                     if path.is_file() and not path.suffix)]
        self.assertEqual([], [where for path in sources for where in self.asking_in(path)])


class TestAMigrationsWholeDiffIsRead(DiffCase):
    def migrated(self, body: str, name: str = "migrations/0002_change.sql") -> None:
        self.ready({name: body})
        self.reviewed()

    def test_a_numbered_merge_from_main_checks_the_open_worktrees_migration(self):
        self.migrated("DELETE FROM audit_log;\n")
        main = self.tmp / "main checkout"
        git(["worktree", "add", "-q", str(main), "main"], self.repo)
        blocked = self.ran("Bash", {"command": MERGE}, cwd=str(main))
        self.assertIn(mergecheck.DESTRUCTIVE, self.reason(blocked))
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": "+migration"})
        merged = self.ran("Bash", {"command": MERGE}, cwd=str(main))
        self.assertNotEqual("deny", self.decision(merged), self.reason(merged))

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

    def test_a_delete_with_where_merges(self):
        self.migrated("DELETE FROM users WHERE id = 1;\n")
        self.assert_merges()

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

    def test_a_merge_github_cannot_confirm_spends_the_word_too(self):
        """A line whose status is another command's is finished on GitHub's word; where GitHub
        cannot answer, a `+migration` left standing let the next drop through unasked."""
        self.migrated("DROP TABLE users;\n")
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": "+migration"})
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}):
            proc = self.ran("Bash", {"command": MERGE + " | tail -3"})
        self.assertNotEqual("deny", self.decision(proc), self.reason(proc))
        self.assertFalse(config.approved(self.ctx(), config.APPROVE_MIGRATION),
                         "the word outlived a merge GitHub could not confirm")


    def test_the_word_sent_while_the_session_worked_lets_it_through(self):
        """Final review of 2.25.0: `blockers` listed the drop before the transcript was read,
        and `judge`, which read the word there, could not take that copy back."""
        self.migrated("DROP TABLE users;\n")
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(queued("+migration", time.time() + 1)) + "\n")
        proc = self.ran("Bash", {"command": MERGE})
        self.assertNotEqual("deny", self.decision(proc), self.reason(proc))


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

