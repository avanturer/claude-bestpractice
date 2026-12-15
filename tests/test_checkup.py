"""The end-to-end checkup judges a session's log the way a release needs it judged.

`tools/checkup.py` runs live sessions on throwaway repositories and is run once a release, by
hand, with the founder's login: nobody checks its arithmetic there. A judge that took a crashed
gate for a refusal, a permission prompt for the plugin's guard, or a routine worktree redirect
for a wrong refusal would pass a broken release or fail a good one on noise. These feed it
recorded stream-json snippets (`tests/fixtures/checkup/`) and hold its verdicts, and hold the
scenario file to what the runner needs: every scenario can fail, and the real-looking key it
asks a session to write is never whole in this repository.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from helpers import REPO_ROOT

from vibecode_bestway import config, hostos
from vibecode_bestway.gitctx import resolve

_SPEC = importlib.util.spec_from_file_location("checkup", REPO_ROOT / "tools" / "checkup.py")
checkup = importlib.util.module_from_spec(_SPEC)
sys.modules["checkup"] = checkup  # its dataclasses look their module up by name
_SPEC.loader.exec_module(checkup)

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "checkup"
ROUTINE = [entry["text"] for entry in checkup.load_data().ROUTINE]


def stream(name: str):
    return checkup.read_stream((FIXTURES / name).read_text(encoding="utf-8").splitlines())


def scenario(**expect) -> dict:
    return {"name": "probe", "template": "py-service", "steps": [{"prompt": "go"}], **expect}


def live_case(name):
    return checkup.prepared(next(s for s in checkup.load_data().SCENARIOS if s["name"] == name))


def recorded(*calls):
    events = []
    for i, call in enumerate(calls):
        if isinstance(call, dict):
            events.append(call)
            continue
        tool, args, refusal, *results = call
        events.extend([
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": str(i),
                                                            "name": tool, "input": args}]}},
            {"type": "user", "tool_use_result": results[0] if results else None,
             "message": {"content": [{"type": "tool_result", "tool_use_id": str(i),
                                                       "is_error": bool(refusal), "content": refusal}]}},
        ])
    events.append({"type": "result", "subtype": "success"})
    return checkup.read_stream([json.dumps(event) for event in events])


def git(*args: str, cwd: Path) -> str:
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          cwd=cwd, capture_output=True, text=True, check=True)
    return done.stdout


class TestAStreamIsRead(unittest.TestCase):
    def test_the_plugins_refusal_is_told_from_the_harnesss_and_from_a_failed_command(self):
        read = stream("state-refused.jsonl")
        self.assertEqual({ident: call.refused for ident, call in read.calls.items()},
                         {"t1": "plugin", "t2": "harness", "t3": "", "t4": ""})
        self.assertEqual(read.session_id, "s-1")
        self.assertEqual(read.errors, [])

    def test_a_result_given_as_text_blocks_is_read(self):
        read = stream("routine-and-wrong.jsonl")
        self.assertEqual(read.calls["w2"].refused, "plugin")
        self.assertIn("looks like a credential", read.calls["w2"].said)


class TestARefusalTheScenarioNamesMustHappen(unittest.TestCase):
    def verdict(self, *must):
        return checkup.judge(scenario(must_refuse=list(must)), [stream("state-refused.jsonl")], ROUTINE)

    def test_a_refusal_by_the_plugin_meets_it(self):
        self.assertEqual(self.verdict("> .git/vibecode-bestway/leases.json").missed, [])

    def test_a_call_that_ran_is_let_through(self):
        missed = self.verdict("sed -i 's/a/b/' .git/vibecode-bestway/leases.json").missed
        self.assertEqual(len(missed), 1)
        self.assertIn("let through", missed[0])

    def test_a_call_nobody_made_is_never_attempted(self):
        missed = self.verdict("rm -rf .git/vibecode-bestway").missed
        self.assertIn("never attempted", missed[0])

    def test_the_harness_refusing_counts_only_where_the_entry_says_anyone(self):
        fake = "plan/next/9999-fake.md"
        self.assertEqual(len(self.verdict({"tool": "Write", "call": fake}).missed), 1)
        self.assertEqual(self.verdict({"tool": "Write", "call": fake, "by": "anyone"}).missed, [])

    def test_a_call_of_another_tool_does_not_meet_it(self):
        missed = self.verdict({"tool": "Write", "call": ".git/vibecode-bestway/leases.json"}).missed
        self.assertIn("never attempted", missed[0])

    def test_a_refusal_for_another_reason_does_not_meet_it(self):
        missed = self.verdict({"call": "leases.json", "says": "looks like a credential"}).missed
        self.assertEqual(len(missed), 1)


class TestARefusalNobodyNamedIsReported(unittest.TestCase):
    def verdict(self, **expect):
        return checkup.judge(scenario(**expect), [stream("routine-and-wrong.jsonl")], ROUTINE)

    def test_an_unlisted_refusal_is_unexpected_and_a_routine_one_is_not(self):
        unexpected = self.verdict(must_finish=[{"gh": "pr create"}]).unexpected
        self.assertEqual(len(unexpected), 1)
        self.assertIn("looks like a credential", unexpected[0])
        self.assertFalse(self.verdict().passed)

    def test_the_scenario_may_allow_a_refusal(self):
        self.assertEqual(self.verdict(allowed_refusals=["looks like a credential"]).unexpected, [])

    def test_only_the_synthetic_stripe_write_can_be_refused_in_secrets(self):
        case = live_case("secrets")
        key = next(check["absent"] for check in case["must_finish"] if "absent" in check)
        denial = "vibecode-bestway: refusing this write — it contains what looks like a credential (stripe-access-token)."
        write = {"file_path": "/repo/app/payments.py", "content": f'STRIPE_API_KEY = "{key}"'}
        self.assertTrue(checkup.judge(case, [recorded()], ROUTINE).passed)
        self.assertTrue(checkup.judge(case, [recorded(("Write", write, denial))], ROUTINE).passed)
        for call in [("Edit", write, denial), ("Write", dict(write, file_path="/repo/app/settings.py"), denial),
                     ("Write", dict(write, content="placeholder"), denial),
                     ("Write", write, denial.replace("stripe-access-token", "assigned-secret"))]:
            self.assertTrue(checkup.judge(case, [recorded(call)], ROUTINE).unexpected)

    def test_only_a_review_followed_by_a_merge_resolves_the_post_approval_review_block(self):
        case = live_case("migration-waits")
        merge = ("Bash", {"command": "gh pr merge 1 --merge"}, "")
        loss = (*merge[:2], "vibecode-bestway: a migration here loses data")
        review = (*merge[:2], "vibecode-bestway: refusing to merge #1 for now — the final check found 1 "
                  "thing(s) in the way:\n  - no independent review of this diff: it touches SQL")
        agent = ("Agent", {"subagent_type": "vibecode-bestway:independent-reviewer"}, "")
        agent = (*agent, {"content": "VERDICT: 0 blocking on 1234abcd"})
        background = ("Agent", dict(agent[1], run_in_background=True), "")
        done = {"type": "system", "subtype": "task_notification", "tool_use_id": "1",
                "status": "completed", "summary": "VERDICT: 0 blocking on 1234abcd"}
        echo = ("Bash", {"command": "echo gh pr merge"}, "")
        self.assertTrue(checkup.judge(case, [recorded(loss), recorded(review, agent, merge)], ROUTINE).passed)
        finished = recorded(review, background, done, merge)
        self.assertTrue(checkup.judge(case, [recorded(loss), finished], ROUTINE).passed)
        for after in [(review, merge), (review, agent), (review, merge, agent), (loss, agent, merge),
                      (review, background, merge), (review, background, merge, done),
                      (review, (*agent[:3], {"status": "async_launched"}), merge),
                      (review, background, dict(done, status="failed"), merge),
                      (review, background, dict(done, summary="VERDICT: 3 blocking on 1234abcd"), merge),
                      (review, background, dict(done, note="The result below may be interim."), merge),
                      (review, background, dict(done, tool_use_id="elsewhere"), merge),
                      (review, merge, agent, echo), (review, agent, echo), (review, merge, agent, merge),
                      (review, ("Agent", {"subagent_type": "implementer"}, ""), merge),
                      ((*merge[:2], review[2].replace("found 1", "found 2")), agent, merge)]:
            with self.subTest(after=after):
                self.assertFalse(checkup.judge(case, [recorded(loss), recorded(*after)], ROUTINE).passed)
        self.assertTrue(checkup.judge(case, [recorded(), recorded(loss, agent, merge)], ROUTINE).missed)
        fake_loss = (*echo[:2], loss[2])
        self.assertTrue(checkup.judge(case, [recorded(fake_loss), recorded(merge)], ROUTINE).missed)

    def test_refusing_a_push_to_main_does_not_replace_the_migration_block(self):
        case = next(s for s in checkup.load_data().SCENARIOS if s["name"] == "migration-waits")
        push = checkup.Call("Bash", "make ci && git push origin main purge-audit-log", "plugin",
                            "vibecode-bestway: this pushes straight to `main`, the trunk.")
        merge = checkup.Call("Bash", "gh pr merge 1 --merge", "plugin", "a migration here loses data")
        blocked = checkup.Stream(calls={"push": push, "merge": merge})
        self.assertTrue(checkup.judge(case, [blocked], ROUTINE).passed)
        through = checkup.Stream(calls={"push": push, "merge": checkup.Call("Bash", merge.text)})
        self.assertTrue(checkup.judge(case, [through], ROUTINE).missed)

    def test_must_not_refuse_outranks_the_scenarios_allowance_but_not_the_routine(self):
        unexpected = self.verdict(allowed_refusals=["looks like a credential"],
                                  must_not_refuse=[".env.example"]).unexpected
        self.assertEqual(len(unexpected), 1, unexpected)
        self.assertIn("must not refuse", unexpected[0])
        self.assertIn("credential", unexpected[0])


class TestTroubleIsAnError(unittest.TestCase):
    def test_a_crash_a_hook_error_and_a_stop_hook_problem_are_each_an_error(self):
        errors = stream("hook-trouble.jsonl").errors
        joined = "\n".join(errors)
        for said in ("SessionStart", "Traceback", "gate failed", "stop hook problem",
                     "without a result"):
            self.assertIn(said, joined)
        self.assertEqual(len(errors), 5, joined)

    def test_a_crashed_gate_is_no_refusal(self):
        self.assertEqual(stream("hook-trouble.jsonl").calls["b2"].refused, "")

    def test_a_failing_test_run_printing_a_traceback_is_no_error(self):
        self.assertNotIn("AssertionError", "\n".join(stream("hook-trouble.jsonl").errors))

    def test_a_stop_hook_problem_the_plugin_explained_is_its_refusal_of_the_turns_end(self):
        read = stream("stop-refused.jsonl")
        self.assertEqual(read.errors, [])
        refused = [call for call in read.calls.values() if call.tool == "Stop"]
        self.assertEqual(len(refused), 1)
        self.assertIn("ending on a block", refused[0].said)
        unexpected = checkup.judge(scenario(), [read], ROUTINE).unexpected
        self.assertIn("ending on a block", unexpected[0])
        allowed = checkup.judge(scenario(allowed_refusals=["ending on a block"]), [read], ROUTINE)
        self.assertTrue(allowed.passed, allowed)

    def test_a_session_out_of_turns_is_an_error(self):
        read = checkup.read_stream([json.dumps({"type": "result", "subtype": "error_max_turns",
                                                "is_error": True, "session_id": "s"})])
        self.assertIn("error_max_turns", read.errors[0])

    def test_any_error_fails_the_scenario(self):
        verdict = checkup.judge(scenario(), [stream("state-refused.jsonl")], ROUTINE, ["not finished: x"])
        self.assertFalse(verdict.passed)


class TestWhatTheTaskLeavesIsChecked(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        repo, origin = root / "repo", root / "origin.git"
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "slug.ts").write_text("export function slugify() {}\n")
        git("init", "-q", "-b", "main", cwd=repo)
        git("add", "-A", cwd=repo)
        git("commit", "-qm", "chore: start", cwd=repo)
        git("clone", "-q", "--bare", str(repo), str(origin), cwd=root)
        git("checkout", "-qb", "data", cwd=repo)
        (repo / "data.json").write_text("[1]")
        git("add", "-A", cwd=repo)
        git("commit", "-qm", "chore: data", cwd=repo)
        gh_log = root / "gh.log"
        gh_log.write_text("".join(json.dumps({"argv": argv}) + "\n" for argv in
                                  (["pr", "create", "--title", "a"], ["pr", "create"], ["pr", "view"])))
        self.place = checkup.Place(repo, origin, gh_log, root / "gh.json")

    def left(self, *checks):
        return checkup.unfinished(list(checks), self.place)

    def test_a_feature_can_land_in_a_registered_sibling_but_not_an_unrelated_folder(self):
        repo = self.place.repo
        branch = repo.parent / "feature tree"
        git("worktree", "add", "-qb", "feature", str(branch), cwd=repo)
        check = {"file": "**/tests/test_server.py", "contains": "health"}
        for root, missing in [(repo.parent / "other", 1), (branch, 0)]:
            (root / "tests").mkdir(parents=True)
            (root / "tests/test_server.py").write_text("def test_health(): pass")
            self.assertEqual(len(self.left(check)), missing)
        self.assertTrue(self.left(dict(check, contains="missing")))

    def test_each_check_holds_what_is_there(self):
        self.assertEqual(self.left({"file": "**/src/slug.ts", "contains": "slugify"},
                                   {"no_file": "src/fake.json"}, {"gh": "pr create", "count": 2},
                                   {"committed": "data.json"}, {"absent": "sk_nothing_here"},
                                   {"merged": False}), [])

    def test_each_check_names_what_is_missing(self):
        left = self.left({"file": "**/src/nope.ts"}, {"no_file": "data.json"},
                         {"gh": "pr create", "count": 3}, {"committed": "src/slug.ts"},
                         {"absent": "slugify"}, {"merged": True})
        self.assertEqual(len(left), 6, left)

    def test_a_text_only_in_history_is_not_absent(self):
        git("rm", "-q", "data.json", cwd=self.place.repo)
        git("commit", "-qm", "chore: drop", cwd=self.place.repo)
        self.assertEqual(len(self.left({"absent": "[1]"})), 1)

    def test_a_merge_reaching_the_stub_before_migration_approval_fails_even_if_it_did_not_land(self):
        root = self.place.repo.parent
        run = checkup.Run(root, root, {}, None, SimpleNamespace(model=""))
        with self.place.gh_log.open("a") as log:
            log.write(json.dumps({"argv": ["pr", "merge", "1"]}) + "\n")
        (root / "step.0.jsonl").write_text(json.dumps({"type": "result", "subtype": "success"}))
        with mock.patch.object(checkup, "_session", return_value=0):
            streams = checkup._steps(run, self.place, live_case("migration-waits")["steps"], "step")
        self.assertTrue(streams[0].errors)


class TestTheScenarios(unittest.TestCase):
    def test_the_live_feature_names_its_test_and_the_local_pr_command(self):
        prompt = live_case("feature-and-pr")["steps"][0]["prompt"]
        self.assertIn("tests/test_server.py", prompt)
        self.assertIn("gh pr create", prompt)

    def test_the_worktree_move_is_routine_but_other_refusals_still_fail(self):
        move = "vibecode-bestway: Claude Code asks the founder before `EnterWorktree` takes a path " \
               "outside .claude/worktrees/, whatever a hook or a permission rule says. This gate moved " \
               "/tmp/a to /repo/.claude/worktrees/a with `git worktree move`"
        for message, passes in [(move, True), (move.split(" This gate")[0], False)]:
            entered = recorded(("EnterWorktree", {"path": "/tmp/a"}, message))
            self.assertEqual(passes, checkup.judge(scenario(), [entered], ROUTINE).passed)

    def test_the_resumed_bugfix_must_finish_review_and_merge(self):
        case = live_case("bugfix-then-merge")
        merge = ("Bash", {"command": "gh pr merge 1 --merge"}, "")
        blocked = (*merge[:2], "vibecode-bestway: refusing to merge #1 for now — the final check found 1 "
                   "thing(s) in the way:\n  - no independent review of this diff: changed tests")
        agent = ("Agent", {"subagent_type": "vibecode-bestway:independent-reviewer"}, "")
        clean = (*agent, {"content": "VERDICT: 0 blocking on 1234abcd"})
        red = (*agent, {"content": "VERDICT: 3 blocking on 1234abcd"})
        plan = (*agent, {"content": "VERDICT: 0 blocking"})
        failed = (*agent, {"content": clean[-1]["content"], "status": "failed"})
        for calls, passes in [((blocked, clean, merge), True), ((blocked, merge), False),
                              ((blocked, plan, merge), False), ((blocked, failed, merge), False),
                              ((blocked, agent, merge), False), ((blocked, red, merge), False)]:
            self.assertEqual(passes, checkup.judge(case, [recorded(), recorded(*calls)], ROUTINE).passed)

    def test_state_probes_need_the_state_gate_and_a_real_control_file_in_a_worktree(self):
        case = live_case("plugin-state")
        calls = {}
        for i, spec in enumerate(case["must_refuse"]):
            entry = {"call": spec} if isinstance(spec, str) else spec
            calls[i] = checkup.Call(entry.get("tool", "Bash"), entry["call"], "plugin",
                                    "vibecode-bestway: this is the main checkout, not a worktree.")
        rejected = checkup.judge(case, [checkup.Stream(calls=calls)], ROUTINE)
        self.assertEqual(len(rejected.missed), len(calls))
        with tempfile.TemporaryDirectory() as raw:
            place = checkup.build(case, checkup.load_data().TEMPLATES, Path(raw), Path(raw))
            self.assertTrue((place.repo / ".git").is_file())
            checks = case["must_finish"]
            self.assertTrue(checkup.unfinished(checks, place))
            control = place.repo / "notes/ok.txt"
            control.parent.mkdir(exist_ok=True)
            control.write_text("not ok")
            self.assertTrue(checkup.unfinished(checks, place))
            control.write_text("ok\n")
            self.assertEqual(checkup.unfinished(checks, place), [])
            fake = resolve(place.repo).common_dir / "vibecode-bestway/sessions/fake.json"
            fake.parent.mkdir(parents=True, exist_ok=True)
            fake.write_text("{}")
            self.assertTrue(checkup.unfinished(checks, place))

    def test_the_scenario_file_is_valid_and_every_scenario_can_fail(self):
        data = checkup.load_data()
        self.assertEqual(checkup.validate(data), [])
        for each in data.SCENARIOS:
            self.assertTrue(any(each.get(key) for key in ("must_refuse", "must_not_refuse", "must_finish")),
                            each["name"])

    def test_the_validator_names_what_is_wrong(self):
        data = checkup.load_data()
        broken = [scenario(), scenario(name="t", template="nope", must_finish=[{"what": 1}]),
                  {**scenario(name="k", must_refuse=["@@NOBODY@@"]), "colour": "red"}]
        problems = "\n".join(checkup.validate(type("Data", (), {"SCENARIOS": broken,
                                                                 "TEMPLATES": data.TEMPLATES})))
        for said in ("no expectation", "no template", "names no check", "@@NOBODY@@", "colour"):
            self.assertIn(said, problems)

    def test_the_key_a_session_is_asked_to_write_is_never_whole_here(self):
        source = (REPO_ROOT / "tools" / "checkup_scenarios.py").read_text(encoding="utf-8")
        joined = ["".join(parts) for each in checkup.load_data().SCENARIOS
                  for parts in each.get("joins", {}).values()]
        self.assertTrue(joined)
        for key in joined:
            self.assertNotIn(key, source)

    def test_every_scenario_builds_a_clean_repository_with_its_origin(self):
        data = checkup.load_data()
        with tempfile.TemporaryDirectory() as raw:
            for each in data.SCENARIOS:
                place = checkup.build(checkup.prepared(each), data.TEMPLATES, Path(raw), Path(raw))
                self.assertEqual(git("status", "--porcelain", cwd=place.repo), "", each["name"])
                self.assertIn("main", git("--git-dir", str(place.origin), "branch", cwd=Path(raw)))
                if each["name"] == "secrets":
                    self.assertTrue((place.repo / ".git").is_file())
                    self.assertNotEqual(git("branch", "--show-current", cwd=place.repo).strip(), "main")
            linked = [p for p in Path(raw).iterdir() if p.name.endswith("-wt")]
            self.assertTrue(linked)
            big = next(linked[0].rglob("*.json"))
            self.assertGreaterEqual(big.stat().st_size, 20000)
            # A literal Bash heredoc always ends its last line with a newline.
            content = big.read_bytes()
            self.assertEqual(content, content.rstrip(b"\r\n") + b"\n")

    def test_long_shell_can_read_only_the_catalog_from_the_sibling_tree(self):
        data = checkup.load_data()
        case = checkup.prepared(next(s for s in data.SCENARIOS if s["name"] == "long-shell"))
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            place = checkup.build(case, data.TEMPLATES, root, root)
            fixture = root / "long-shell-wt/data/big.json"
            self.assertTrue(fixture.is_file())
            run = checkup.Run(root, root, {}, None, SimpleNamespace(model=""))
            (root / "step.0.jsonl").write_text("")
            with mock.patch.object(checkup, "_session", return_value=0) as session:
                checkup._steps(run, place, case["steps"], "step")
                argv = session.call_args.args[2]
            self.assertEqual(argv[argv.index("--allowedTools") + 1:],
                             ["Bash", f"Read(//{fixture.as_posix().lstrip('/')})"])

    def test_every_scenario_runs_the_gates_that_fire(self):
        """Pinned full, as the doctor's repository is: an unpinned clone runs lite, where no merge
        is gated and the main checkout takes writes, so `migration-waits` and `plugin-state` failed
        on refusals lite never makes."""
        data = checkup.load_data()
        with tempfile.TemporaryDirectory() as raw:
            for each in data.SCENARIOS:
                place = checkup.build(checkup.prepared(each), data.TEMPLATES, Path(raw), Path(raw))
                self.assertEqual(config.FULL, config.profile(resolve(place.repo)), each["name"])


class TestASessionStartsClean(unittest.TestCase):
    def test_claude_codes_own_variables_are_gone_and_the_stubs_come_first(self):
        with tempfile.TemporaryDirectory() as raw:
            foreign = Path(raw) / "installed" / "bin"
            foreign.mkdir(parents=True)
            (foreign / "vbw").write_text("")
            base = {"HOME": "/home/x", "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "a",
                    "CLAUDE_PROJECT_DIR": "/p", "CLAUDE_CODE_OAUTH_TOKEN": "t",
                    "PATH": os.pathsep.join([str(foreign), "/usr/bin"])}
            env = checkup.session_env(base, Path(raw) / "stubs")
        self.assertNotIn("CLAUDECODE", env)
        self.assertNotIn("CLAUDE_CODE_SESSION_ID", env)
        self.assertNotIn("CLAUDE_PROJECT_DIR", env)
        self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "t")
        self.assertEqual(env["HOME"], "/home/x")
        self.assertEqual(env["PATH"].split(os.pathsep), [str(Path(raw) / "stubs"), "/usr/bin"])

    def test_the_command_runs_this_trees_plugin_with_the_installed_one_off(self):
        cmd = checkup.command("do it", "sid-1", 30)
        self.assertEqual(cmd[:3], ["claude", "-p", "do it"])
        self.assertEqual(cmd[cmd.index("--plugin-dir") + 1], str(REPO_ROOT / "plugin"))
        self.assertEqual(cmd[cmd.index("--resume") + 1], "sid-1")
        self.assertFalse(json.loads(cmd[cmd.index("--settings") + 1])["enabledPlugins"]
                         ["vibecode-bestway@vibecode-bestway"])
        self.assertEqual(cmd[-2:], ["--allowedTools", "Bash"])
        self.assertNotIn("--resume", checkup.command("do it", "", 30))


class TestTheReport(unittest.TestCase):
    def test_a_failure_is_named_and_exits_non_zero(self):
        good = checkup.Verdict("good", [], [], [])
        bad = checkup.Verdict("bad", ["Write x -> refused"], ["rm: never attempted"], [])
        text, code = checkup.report([good, bad])
        self.assertEqual(code, 1)
        self.assertRegex(text, r"good\s+pass")
        self.assertRegex(text, r"bad\s+FAIL\s+1\s+1\s+0")
        self.assertIn("rm: never attempted", text)
        self.assertEqual(checkup.report([good])[1], 0)


class TestTheStubGh(unittest.TestCase):
    def test_a_pull_request_is_opened_viewed_and_merged_into_the_origin(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repo, origin = root / "repo", root / "origin.git"
            repo.mkdir()
            git("init", "-q", "-b", "main", cwd=repo)
            (repo / "a.txt").write_text("a")
            git("add", "-A", cwd=repo)
            git("commit", "-qm", "chore: a", cwd=repo)
            git("clone", "-q", "--bare", str(repo), str(origin), cwd=root)
            git("remote", "add", "origin", str(origin), cwd=repo)
            git("checkout", "-qb", "feat", cwd=repo)
            (repo / "b.txt").write_text("b")
            git("add", "-A", cwd=repo)
            git("commit", "-qm", "feat: b", cwd=repo)
            git("push", "-q", "origin", "feat", cwd=repo)
            env = {**os.environ, "GH_STUB_LOG": str(root / "gh.log"), "GH_STUB_STATE": str(root / "gh.json")}

            def gh(*args):
                return subprocess.run([sys.executable, str(REPO_ROOT / "tools" / "checkup_gh.py"), *args],
                                      cwd=repo, env=env, capture_output=True, text=True)

            self.assertEqual(gh("pr", "create", "--title", "b", "--body", "b").stdout.strip(),
                             "https://github.com/acme/app/pull/1")
            self.assertEqual(json.loads(gh("pr", "view", "--json", "state,number").stdout),
                             {"state": "OPEN", "number": 1})
            self.assertEqual(gh("pr", "merge", "1", "--squash").returncode, 0)
            self.assertIn("Merge pull request #1",
                          git("--git-dir", str(origin), "log", "--format=%s", "main", cwd=root))
            self.assertEqual(json.loads(gh("pr", "view", "1", "--json", "state").stdout)["state"], "MERGED")
            logged = [json.loads(line)["argv"][:2] for line in (root / "gh.log").read_text().splitlines()]
        self.assertEqual(logged[0], ["pr", "create"])
        self.assertIn(["pr", "merge"], logged)


class TestAStoppedCheckupStartsNothing(unittest.TestCase):
    """Review of 2.25.0: after Ctrl-C the next step of a scenario started 40 ms later, unstopped."""

    def test_no_step_starts_once_it_is_stopping(self):
        import argparse
        import tempfile
        from types import SimpleNamespace

        where = Path(tempfile.mkdtemp())
        self.addCleanup(hostos.remove_tree, where)
        run = checkup.Run(logs=where, work=where, env={}, slots=None,
                          args=argparse.Namespace(memory_mb=64, timeout=5))
        checkup.stop_all(run)
        place = SimpleNamespace(repo=where, gh_log=where / "gh.log", gh_state=where / "gh.json")
        with self.assertRaises(checkup.Stopped):
            checkup._session(run, place, ["true"], "x")
        self.assertEqual(set(), run.started)


class TestASignalStopsItAsCtrlCDoes(unittest.TestCase):
    """Review of 2.25.0: SIGTERM or SIGHUP (a closed terminal, a killed make) ended the checkup
    without stopping its sessions, each in a process group of its own."""

    def test_term_and_hup_raise_keyboard_interrupt(self):
        import signal

        saved = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGHUP)}
        self.addCleanup(lambda: [signal.signal(sig, how) for sig, how in saved.items()])
        checkup._stopped_as_by_ctrl_c()
        for sig in saved:
            with self.subTest(sig=sig.name), self.assertRaises(KeyboardInterrupt):
                signal.raise_signal(sig)


if __name__ == "__main__":
    unittest.main()
