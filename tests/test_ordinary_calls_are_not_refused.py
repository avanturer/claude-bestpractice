"""Ordinary calls from real sessions, each one a gate refused (#417, #420, #421, #422, #423).

Every input here is the one a founder's session was refused for, kept as it was given, so the
class it stands for cannot come back unnoticed. A fix to a refusal that was wrong adds its input
here: the corpus is what a heuristic is tested against, beside the cases it was written for.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

from helpers import LIB, RepoCase, add_origin, gate_module, git, make_repo

from claude_bestpractice import defects, hookio, redact, sessions, testcount

STATE = ".claude/claude-bestpractice"
SCRATCH = "/tmp/claude-1000/-home-u-dev-claude-bestpractice/8c1fb747-62ba-4ecd-8295-9caf36bf56c3/scratchpad"

# #417 and the rest of fourteen days of one machine's sessions: a brace in a word is code, a
# format or `find`'s placeholder, and was read as a pattern that might name the state.
ORDINARY_LINES = (
    # Can_spell's review: 1,500 sibling braces raised RecursionError and the gate failed closed;
    # 40,000 unclosed braces took 42 s.
    "jq . <<'EOF'\n[" + ",".join(f'{{"id":{n},"name":"item{n}"}}' for n in range(1500)) + "]\nEOF",
    "printf %s '" + "{a,b}" * 1200 + "' | wc -c",
    "echo '" + "{" * 40000 + "' | wc -c",
    # Delta review of 2.25.0: paths past the cap that spell no `claude`, and code past it whose
    # comment says `.git` (the replay's 4fd94b8e90356b72).
    "mkdir -p ../out/{a..z}/{0..9}",
    "touch ../logs/{a..z}{a..z}.log",
    "cd /home/u/dev/claude-bestpractice/.claude/worktrees/migration-gate && python3 - <<'EOF'\n"
    "p = 'plugin/lib/claude_bestpractice/stage.py'\n# never under .git or .claude/worktrees/\n"
    "A, B, C, D = {1, 2, 3, 4}, {1, 2, 3, 4}, {1, 2, 3, 4}, {1, 2, 3, 4}\nprint(p, A, B, C, D)\nEOF",
    f"S={SCRATCH}; cat > $S/ext.py <<'EOF'\nimport sys,mmap\nEOF\n"
    f"python3 -I $S/ext.py /home/u/.local/share/claude/versions/2.1.332 'export{{Foe as TOOL_CATALOG' "
    f"120000 500 $S/tools.js",
    f"B=/home/u/.local/share/claude/versions/2.1.332; S={SCRATCH}; python3 -I $S/ext.py $B "
    f"'...ce()&&me!==void 0&&{{enclosingToolUseId:me}}' 60000 200 $S/ag2.js",
    f"D=$(ls -td ~/.claude/projects/*fuddy-pilot* | head -1); ls -t \"$D\"/*.jsonl | head -1 | "
    f"xargs -I{{}} sh -c 'stat -c \"%y %s\" {{}}'; find \"$D\" -newer {SCRATCH}/pilot_e2e.sh | head",
    "find '/home/u/dev/claude-bestpractice/.claude/worktrees/w' -name __pycache__ -type d -prune "
    "-exec rm -rf {} +",
    "docker ps -a --format '{{.Names}} {{.Status}}' | head; "
    "ls /home/u/dev/shop/.git/claude-bestpractice/ | head -30",
    "python3 -c \"import json;d=json.load(open('/home/u/.claude/settings.json'));"
    "print(d.get('enabledPlugins',{}).get('bestpractice@claude-bestpractice'))\"",
    "ls $(git rev-parse --git-common-dir)/claude-bestpractice 2>/dev/null | head -50",
    "claude-bp-report defect \"SessionStart reports 'GIT CANNOT SEE .claude/claude-bestpractice/' on "
    "every start of a brand-new repository\" 2>&1 | tail -1",
    "cd /home/u/.claude/projects/-home-u-dev-claude-bestpractice && python3 -I -c \"\n"
    "import json\nfor l in open('s.jsonl'):\n    r=json.loads(l)\n    print(r.get('x', {}))\n\"",
    # Re-review of 2.25.0: past 64 spellings, under a linked tree's own `.claude/worktrees/`.
    "cd /home/u/dev/claude-bestpractice/.claude/worktrees/w && "
    "mkdir -p src/{a,b,c,d,e,f,g,h,i}/{1,2,3,4,5,6,7,8}",
    # An Explore agent looking at the reviews: `bash -c`'s line is a line, and every command on
    # it reads. Judged as one word of a program that is not a plain read, it was refused.
    "cd '/home/u/dev/shop/.claude/worktrees/work-9db63f15' && bash -c 'ls "
    ".claude/claude-bestpractice/reviews/; head -60 .claude/claude-bestpractice/reviews/*.md; "
    "ls src/dovodchik/scenarios; sed -n 1,60p scenarios/expected.json'",
    # A read-only scan of transcripts, from a linked tree: its pattern is text with a brace in it.
    f"ulimit -v 2000000; python3 -I '{SCRATCH}'/scan.py 'claude-bestpractice: [a-z]|Stop hook|"
    "hookErrors\": \\[\\{|preventedContinuation\": true|blocking error|PreToolUse:[A-Za-z]+ hook' "
    "'/home/u/.claude/projects/-home-u-dev-shop/01e108e1.jsonl' > "
    f"'{SCRATCH}'/hits.txt; wc -l '{SCRATCH}'/hits.txt",
    # Refused on 2.24.1 as "not a plain read": what it reads is no guarded file (decision 0141).
    "sed -n 1,60p .claude/claude-bestpractice/reviews/x.md",
)

# A guarded file named on a line that does more than look at it, refused from a linked tree and
# from the main checkout alike: quotes, backslashes, `$'…'`, `..`, a `cd`, a heredoc and a line a
# shell runs are bash's own reading (`shellcmd.parse`). A path built at run time, through a brace,
# a variable, `$(…)` or code, is not seen, and is not meant to be (decision 0141).
STILL_TAKEN = (
    f"sed -i s/true/false/ {STATE}/config.json",
    f"rm -f {STATE}/config.json",
    "echo $(rm -f .claude/claude-bestpractice/config.json)",
    "echo '{}' > .claude/claude-bestpractice/config.json",
    "cp /tmp/x .claude/claude-bestpractice/config.json",
    "rm -f .claude/claude-bestpractice/slop-budget.json",
    "rm -rf .claude/claude-bestpractice",
    "rm -rf .claude/claude-best''practice",
    'rm -f .claude/claude-best""practice/slop-budget.json',
    'rm -rf ".claude/claude-""bestpractice"',
    "rm -rf .claude/claude-bes\\tpractice",
    "rm -rf .claude/worktrees/../claude-bestpractice",
    f"cd {STATE} && rm config.json",
    "cd .claude && rm -rf claude-bestpractice",
    "rm -rf .git/claude-bestpractice",
    "rm -f .git/claude-bestpractice/switch-requests.json",
    "rm -rf .git/claude-bestpractice/freezes",
    "bash -c 'rm -rf .claude/claude-bestpractice'",
    "sh -c 'ls; rm -f .claude/claude-bestpractice/config.json'",
    "bash -c 'rm -f \"$1\"' _ .claude/claude-bestpractice/config.json",
    "cd .claude && bash -c 'rm -rf claude-bestpractice'",
    "python3 tools/wipe.py .claude/claude-bestpractice/config.json",
    "rm -rf $'\\x2eclaude/claude-bestpractice'",
    "rm -rf .claude/$'\\x63'laude-bestpractice",
    "rm -rf .claude/claude-best\\\npractice",
    'rm -rf ".claude/claude-best\\\npractice"',
    "rm -rf .claude//claude-bestpractice",
    "rm -rf .claude/./claude-bestpractice",
    "cp /tmp/x .claude/claude-bestpractice/./config.json",
    "echo '<<EOF'\nrm -rf .claude/claude-bestpractice\nEOF",
    "# <<EOF\nrm -rf .claude/claude-bestpractice\nEOF",
    "cat <<E-OF\nx\nE-OF\nrm -rf .claude/claude-bestpractice\nE",
    "cat <<E'O'F\nx\nEOF\nrm -rf .claude/claude-bestpractice\nE",
    "cat <<EOF\n  EOF\ncat <<X\nEOF\nrm -rf .claude/claude-bestpractice\nX",
    "cat <<EOF\na \\\nEOF\ncat <<X\nEOF\nrm -rf .claude/claude-bestpractice\nX",
    "cat <<EOF > .claude/claude-bestpractice/config.json\n{}\nEOF",
    "cat <<EOF; rm -rf .claude/claude-bestpractice\nx\nEOF",
    'rm -rf ".claude/claude-bes"tpractice |\ncat',
)


class TestWhatTheFourthReviewFound(RepoCase):
    """Final review of 2.25.0, each a refusal the trunk made that the YooKassa fixes dropped."""

    def test_a_path_with_a_space_handed_to_a_script_is_still_a_path(self):
        gate = gate_module("pre-tool")
        spaced = make_repo(self.tmp, "probe repo")
        tier_b = spaced / ".git" / "claude-bestpractice"
        for command in (f"python3 /tmp/w.py '{spaced}/.claude/claude-bestpractice/config.json'",
                        f"node /tmp/w.js '{spaced}/.git/claude-bestpractice/sessions'"):
            with self.subTest(command=command):
                self.assertNotEqual("", gate.guarded_state_named(command, spaced, tier_b))
        relative = "python3 /tmp/w.py 'probe repo/.claude/claude-bestpractice/config.json'"
        self.assertNotEqual("", gate.guarded_state_named(relative, self.tmp, tier_b))

    def test_a_product_file_is_not_a_test_by_a_word_in_its_name(self):
        for rel in ("app/special_settings.py", "config/latest.py", "settings/respect.py",
                    "app/contest.py", "app/fixtures/admin.json", "app/ABTest.py", "SpeedTest.py"):
            self.assertFalse(testcount.a_test_path(rel), rel)
        for rel in ("tests/test_web.py", "app/test_web.py", "app/web_test.go", "src/web.test.ts",
                    "src/web.spec.js", "src/FooTest.java", "spec/models/user_spec.rb",
                    "app/tests.py", "conftest.py", "test.py", "app/foo_tests.py",
                    "cypress/e2e/a.cy.ts", "e2e/login.ts", "Test/x.cs", "app/Tests/x.cs"):
            self.assertTrue(testcount.a_test_path(rel), rel)


class TestABraceIsNotAPathToTheState(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.gate = gate_module("pre-tool")
        self.tree = self.repo / ".claude" / "worktrees" / "w"
        git(["worktree", "add", "-q", "-b", "feat/w", str(self.tree)], self.repo)
        self.tier_b = self.repo / ".git" / "claude-bestpractice"

    def test_an_ordinary_line_from_a_linked_tree_names_no_state(self):
        for where in (self.tree, self.repo):
            for command in ORDINARY_LINES:
                with self.subTest(where=where.name, command=command[:60]):
                    self.assertEqual("", self.gate.guarded_state_named(command, where, self.tier_b))

    def test_a_long_line_is_judged_well_inside_the_hooks_time(self):
        """Final review of 2.25.0: 13 KB of minified JSON in a heredoc from a linked tree took 22 s,
        past pre-tool's 15 s, and a call past it is refused (`onFailure: block`)."""
        blob = "[" + ",".join(f'{{"id":{n},"name":"item{n}","tags":["a","b"]}}' for n in range(400)) + "]"
        sets = "{" + ",".join(f"'k{n}'" for n in range(3000)) + "}"
        for command in (f"cd .claude/worktrees/w && cat > tests/items.json <<'EOF'\n{blob}\nEOF",
                        f"python3 - <<'EOF'\nKEYS = {sets}\nprint('claude', {blob!r})\nEOF"):
            started = time.monotonic()
            self.gate.guarded_state_named(command, self.tree, self.tier_b)
            self.assertLess(time.monotonic() - started, 2.0, command[:60])

    def test_a_guarded_file_named_on_a_line_is_still_taken(self):
        """From the linked tree `.git` is a file, and `.git/…` names nothing: there each line is
        asked with the path that reaches the git directory from the tree."""
        for where in (self.tree, self.repo):
            common = os.path.relpath(self.repo / ".git", where)
            for command in STILL_TAKEN:
                command = command.replace(" .git/", f" {common}/")
                with self.subTest(where=where.name, command=command):
                    self.assertNotEqual("", self.gate.guarded_state_named(command, where, self.tier_b))

    def test_a_name_that_reaches_nothing_is_not_the_state(self):
        """`.git/claude-bestpractice` from a linked tree, where `.git` is a file, names nothing;
        refused by its name, it was 199 of 3,000 random lines. Nor is unguarded state: deleting it
        makes a gate run again (decisions 0013, 0140)."""
        for command in ("rm -rf .git/claude-bestpractice", "rm -f .git/claude-bestpractice/sessions/x",
                        "rm -rf docs/claude-bestpractice/sessions",
                        f"rm -f {STATE}/failing-suite.json", f"rm -rf {STATE}/tasks",
                        "rm -rf ../../../.git/claude-bestpractice/attempts"):
            with self.subTest(command=command):
                self.assertEqual("", self.gate.guarded_state_named(command, self.tree, self.tier_b))


# #421, the file as it was written: every secret-named variable left empty for the reader.
ENV_EXAMPLE = "\n".join([
    "# Скопируйте в .env и заполните.",
    "",
    "LLM_BASE_URL=https://openrouter.ai/api/v1",
    "LLM_API_KEY=",
    "LLM_MODEL=",
    "LLM_PRICE_IN_RUB_PER_MTOK=0",
    "",
    "YOOKASSA_MCP_URL=",
    "YOOKASSA_MCP_TOKEN_CATERING=",
    "YOOKASSA_MCP_TOKEN_PRINT=",
    "",
    "MANAGER_PASSWORD_CATERING=",
    "MANAGER_PASSWORD_PRINT=",
    "SESSION_SECRET=",
    "",
    "DOVODCHIK_MCP_TOKEN_CATERING=",
    "DOVODCHIK_MCP_TOKEN_PRINT=",
    "",
    "PROFILES_DIR=profiles",
    "DATABASE_PATH=data/dovodchik.sqlite3",
    "PUBLIC_BASE_URL=http://127.0.0.1:8080",
    "",
])

# #422: a profile names the variable its token is read from. Built here, and the literal below
# too, because the gate this file is about read both as credentials when the file was written.
_IS = " = "
PROFILE = "\n".join([
    'name = "Кейтеринг"',
    "yookassa_token_env" + _IS + '"YOOKASSA_MCP_TOKEN_CATERING"',
    "manager_password_env" + _IS + '"MANAGER_PASSWORD_CATERING"',
    "agent_token_env" + _IS + '"DOVODCHIK_MCP_TOKEN_CATERING"',
    "",
])
# A key in a known format (decision 0142): what is refused under these names as under any other.
KEY = "ghp" + "_" + "Zr8Kq2Wm5Np7Tx3Lv9BcXa4Yd6Fh1Jk0Qs5U"
VARIABLE = "SESSION_" + "SECRET"


class TestAnEmptyOrNamedValueIsNoCredential(RepoCase):
    def test_an_empty_assignment_takes_nothing_from_the_next_line(self):
        self.assertEqual([], redact.find(ENV_EXAMPLE))
        self.assertEqual([], redact.find(VARIABLE + "=\nPUBLIC_BASE_URL=http://127.0.0.1:8080\n"))
        for text in ("password:\n  description: The account password\n",
                     "class TokenForm:\n    token_confirmation = Field()\n",
                     "with open(path) as token_file:\n    contents = token_file.read()\n"):
            self.assertEqual([], redact.find(text), text)

    def test_a_key_on_its_own_line_is_still_read(self):
        self.assertEqual(["github-pat"], redact.find(f"{VARIABLE}={KEY}\n"))
        self.assertEqual(["github-pat"],
                         redact.find(ENV_EXAMPLE.replace(VARIABLE + "=", VARIABLE + "=" + KEY)))
        self.assertEqual(["github-pat"], redact.find(f"db:\n  password:\n    {KEY}\n"))

    def test_the_name_of_a_variable_is_not_its_value(self):
        self.assertEqual([], redact.find(PROFILE))
        self.assertEqual(PROFILE, redact.scrub(PROFILE))

    def test_a_key_under_such_a_name_is_still_a_credential(self):
        for text in ("agent_token_env" + _IS + f'"{KEY}"\n', "token" + _IS + f'"{KEY}"\n'):
            with self.subTest(text=text):
                self.assertEqual(["github-pat"], redact.find(text))


def _verdict(case, proc) -> tuple[str, str]:
    return case.hook_decision(proc) or "", case.hook_reason(proc)


class TestAWriteIntoARepositoryTheSessionIsNotIn(RepoCase):
    """#420: a zip copied into `~/Downloads`, which happened to be somebody's git repository, had
    the call judged there: refused as the main checkout, and a worktree made in it."""

    relax_git_policy = False

    def setUp(self) -> None:
        super().setUp()
        self.project = self.tmp / "hacks"
        self.project.mkdir()
        (self.project / "out.zip").write_bytes(b"zip")
        self.downloads = make_repo(self.tmp, "Downloads")
        self.env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.project)}

    def bash(self, command: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(self.project)},
            env=self.env, cwd=self.project)

    def test_a_copy_into_it_is_not_judged_there(self):
        proc = self.bash(f"cd {self.project} && cp out.zip {self.downloads}/")
        self.assertNotEqual("deny", _verdict(self, proc)[0], proc.stdout + proc.stderr)
        self.assertFalse((self.downloads / ".claude").exists())
        self.assertFalse((self.downloads / ".git" / "claude-bestpractice").exists())

    def test_a_repository_inside_the_project_is_still_judged(self):
        inner = make_repo(self.project, "shop")
        proc = self.bash(f"cp {self.project}/out.zip {inner}/out.zip")
        self.assertEqual("deny", _verdict(self, proc)[0], proc.stdout + proc.stderr)

    def test_one_where_a_session_started_is_still_judged(self):
        self.run_hook("session-start", {"session_id": "s2", "hook_event_name": "SessionStart",
                                        "source": "startup", "cwd": str(self.downloads)},
                      cwd=self.downloads)
        proc = self.bash(f"cp {self.project}/out.zip {self.downloads}/out.zip")
        self.assertEqual("deny", _verdict(self, proc)[0], proc.stdout + proc.stderr)


class TestTheFirstPushOfANewRepository(RepoCase):
    """#423: `gh repo create --source .` then `git push -u origin main`. An empty remote has no
    trunk to protect and no base for a pull request; refused, the work had no route at all."""

    relax_git_policy = False

    def push(self, command: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(self.repo)})

    def test_a_push_onto_an_empty_remote_goes_through(self):
        empty = self.tmp / "empty.git"
        git(["init", "-q", "--bare", str(empty)], self.tmp)
        git(["remote", "add", "origin", str(empty)], self.repo)
        proc = self.push("git push -u origin main")
        self.assertNotIn("straight to", _verdict(self, proc)[1], proc.stdout)

    def test_so_does_one_after_the_line_creates_the_repository(self):
        proc = self.push("gh repo create acme/shop --private --source . --remote origin "
                         "2>&1 | tail -3; git push -u origin main 2>&1 | tail -3")
        self.assertNotIn("straight to", _verdict(self, proc)[1], proc.stdout)

    def test_a_remote_that_has_a_trunk_is_still_protected(self):
        add_origin(self.repo, self.tmp)
        for command in ("git push -u origin main", "gh repo create acme/shop --source . ; git push origin main"):
            with self.subTest(command=command):
                proc = self.push(command)
                self.assertIn("straight to `main`", _verdict(self, proc)[1], proc.stdout)

    def test_a_remote_nobody_can_read_is_still_protected(self):
        git(["remote", "add", "origin", str(self.tmp / "nowhere.git")], self.repo)
        proc = self.push("git push -u origin main")
        self.assertIn("straight to `main`", _verdict(self, proc)[1], proc.stdout)


class TestTheWayIntoATreeNamesWhatStaysBehind(RepoCase):
    """#431: sent into its new tree by `cd`, a session kept a language server rooted where it
    started, and every file read "Import could not be resolved" until it was restarted by hand."""

    relax_git_policy = False

    def test_the_refusal_names_the_tool_and_the_language_server(self):
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "app.py"), "content": "x = 1\n"}})
        reason = self.hook_reason(proc)
        self.assertIn("has been created for you", reason, proc.stdout)
        self.assertIn("`EnterWorktree`", reason)
        self.assertIn("language server", reason)


class TestACardFiledWithNoConditionSaysHowToGiveIt(RepoCase):
    """#432, #434: a card filed with no done-when came back as "(no detail)" at every start and
    after compaction, and nothing said at the filing how to give it one."""

    def add(self, *extra: str) -> str:
        import subprocess
        import sys

        from helpers import BIN

        return subprocess.run([sys.executable, str(BIN / "claude-bp-plan"), "add", "the work", *extra],
                              capture_output=True, text=True, cwd=str(self.repo), timeout=120).stdout

    def test_the_filing_names_the_command(self):
        said = self.add("--body", "what it is")
        self.assertIn("--done-when", said)
        self.assertIn("claude-bp-plan update", said)

    def test_a_card_with_one_is_told_nothing(self):
        self.assertNotIn("no done-when", self.add("--done-when", "the founder sees X"))


class TestAWriteOfNewContentIsNoRepeat(RepoCase):
    """Writing this file: refused for what looked like a credential, rewritten three times as the
    refusal asked, then refused as one call run four times with nothing in between."""

    def test_each_new_body_is_a_new_call(self):
        target = str(self.repo / "notes.txt")
        for number in range(6):
            proc = self.run_hook("pre-tool", {
                "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {"file_path": target, "content": f"draft {number}\n"}})
            self.assertNotIn("in a row", self.hook_reason(proc), proc.stdout)

    def test_the_same_body_is_no_repeat_either(self):
        """Decision 0142: the repeat refusal is gone, none of its 303 in a month right."""
        target = str(self.repo / "notes.txt")
        said = [self.hook_reason(self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": target, "content": "same\n"}})) for _ in range(6)]
        self.assertFalse(any("in a row" in reason for reason in said), said)



class TestAPollWithTimeBetweenIsNoRepeat(RepoCase):
    """A script polling CI with `sleep(8000)` between calls, the same `gh run list` each time: refused
    seven times as "has now been run 4…10 times in a row with nothing in between". Time passing
    between two reads is what a poll is. A repeated call refuses nothing now (decision 0145)."""

    POLL = "gh run list --branch main --limit 1 --json status,conclusion,headSha"

    def setUp(self) -> None:
        super().setUp()
        self.gate = gate_module("pre-tool")
        self.sid = hookio.compose_session_id("s1", str(self.repo))

    def call(self, command: str) -> str:
        return self.hook_reason(self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(self.repo)}))

    def seconds_pass(self, seconds: float) -> None:
        """The script's `sleep` between two calls: the last call is put back `seconds`."""
        rec = sessions.get(self.ctx(), self.sid)
        held = dict(rec.tool_signatures)
        key = getattr(self.gate, "LAST_CALL_AT", "")
        if key not in held:
            return
        held[key] = float(held[key]) - seconds
        sessions.touch(self.ctx(), self.sid, tool_signatures=held)

    def polled(self, command: str, times: int = 11, apart: float = 8.0) -> list[str]:
        said = []
        for _ in range(times):
            said.append(self.call(command))
            if apart:
                self.seconds_pass(apart)
        return said

    def test_a_status_poll_with_time_between_is_not_refused(self):
        for command in (f"cd '{self.repo}' && {self.POLL}",
                        "gh pr checks 12; git status --short | wc -l",
                        "git fetch -q origin main 2>&1 | tail -1; git log origin/main --oneline | head -3",
                        "curl -s http://127.0.0.1:8080/health", "ls dist; cat VERSION"):
            with self.subTest(command=command):
                said = self.polled(command)
                refused = [reason[:160] for reason in said
                           if "in a row" in reason or "repeating cycle" in reason]
                self.assertEqual([], refused)

    def test_the_same_poll_with_no_time_between_is_no_repeat_either(self):
        said = self.polled(f"cd '{self.repo}' && {self.POLL}", times=6, apart=0)
        self.assertFalse(any("in a row" in reason for reason in said), [r[:160] for r in said])


class TestAReportCarriesTheRefusalItIsAbout(RepoCase):
    """#422 and #423 were filed with `refused:` naming a card refusal that came after the one
    they described, which was the only one the report could see."""

    def setUp(self) -> None:
        super().setUp()
        self.configure(report_defects="local")

    def test_the_refusal_the_words_name_is_the_one_carried(self):
        said = ["claude-bestpractice: refusing this write — it contains what looks like a credential (assigned-secret).",
                "claude-bestpractice: this pushes straight to `main`, the trunk.",
                "claude-bestpractice: nothing on the board says this session is working on tests/x.py."]
        self.assertEqual(said[0], defects.refusal_meant(
            "PreToolUse:Write assigned-secret refused a new .env.example whose values are empty", said))
        self.assertEqual(said[1], defects.refusal_meant(
            "protect_trunk refused the first push of a brand-new repository to main", said))

    def test_words_that_name_none_carry_none_of_several(self):
        said = ["claude-bestpractice: refused X", "claude-bestpractice: refused Y"]
        self.assertEqual("", defects.refusal_meant("the gate was wrong about something else", said))
        self.assertEqual("", defects.refusal_meant("the gate was wrong", said[:1]))

    def test_the_session_keeps_its_recent_refusals(self):
        gate = gate_module("pre-tool")
        sid = hookio.compose_session_id("s1", str(self.repo))
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                        "source": "startup", "cwd": str(self.repo)})
        rec = sessions.get(self.ctx(), sid)
        for number in range(gate.RECENT_REFUSALS + 2):
            gate.remember_refusal(self.ctx(), rec, f"claude-bestpractice: refusal {number}\nmore")
        kept = sessions.get(self.ctx(), sid).refusals
        self.assertEqual(gate.RECENT_REFUSALS, len(kept))
        self.assertEqual(f"claude-bestpractice: refusal {gate.RECENT_REFUSALS + 1}", kept[-1])
        self.assertEqual(kept[-1], sessions.get(self.ctx(), sid).refusal["said"])


# The audit of a hackathon session under 2.24.1 (table A, #1-#3, #11). Each literal is built from
# parts, as KEY above is, so this file can be written through the gate it tests.
_EQ = "="
FIXTURE_LINE = "app = create_app(AppDeps(session_secret" + _EQ + '"test-session-secret"))\n'
FIXTURE_WORDS = ("test-session-secret", "fake-api-key-for-tests", "dummy-token-value",
                 "wrong-password", "example_secret_key")
PRINTF_LINE = 'printf "GITHUB_TOKEN' + _EQ + 'ghp_%s\\n" "$(openssl rand -hex 18)" > deploy.env'
GITHUB_LITERAL = "ghp_" + "Zx8Lq2Wv9Rt4Yp1NZx8Lq2Wv9Rt4Yp1NAbCd"
REPORT_421 = ("PreToolUse:Write assigned-secret refused a new .env.example whose secret-named variables "
              "are all EMPTY (e.g. LLM_API_KEY" + _EQ + " followed by a newline and the next variable "
              "name). Expected: an empty assignment in *.example is not a credential. Plugin 2.24.1.")
REPORT_422 = ("PreToolUse:Write assigned-secret refused a shop profile TOML where the value is the NAME of "
              "an environment variable, not a secret" + ": yookassa_token_env " + _EQ + ' "YOOKASSA_MCP_TOKEN_'
              'CATERING". Expected: an UPPER_SNAKE env-var name assigned to a *_env key is a reference, '
              "not a credential. Plugin 2.24.1.")


class TestAPlaceholderInATestIsNoCredential(RepoCase):
    """#1: `tests/test_web.py` was refused for `session_secret` set to "test-session-secret". No
    value is judged by its name or its characters (decision 0142): words pass in any file, and a
    key in a known format is refused in any file, a test's among them."""

    def write(self, relpath: str, content: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / relpath), "content": content}})

    def test_words_that_say_test_are_no_credential_in_a_test(self):
        for value in FIXTURE_WORDS:
            with self.subTest(value=value):
                self.assertEqual([], redact.find("session_secret" + _EQ + f'"{value}"', "tests/test_web.py"))
        proc = self.write("tests/test_web.py", FIXTURE_LINE)
        self.assertNotIn("credential", self.hook_reason(proc), proc.stdout)

    def test_a_key_in_a_test_is_still_one(self):
        proc = self.write("tests/test_web.py", FIXTURE_LINE.replace("test-session-secret", KEY))
        self.assertIn("credential", self.hook_reason(proc), proc.stdout)

    def test_the_same_words_outside_a_test(self):
        """A password of words is for gitleaks in `make ci` and GitHub's push protection to find,
        which read the whole commit; the write gate refuses only a key's format."""
        for value in ("test-session-secret", "correct-horse-battery", "Zx8Lq2Wv9Rt4Yp1N"):
            with self.subTest(value=value):
                chosen = FIXTURE_LINE.replace("test-session-secret", value)
                self.assertEqual([], redact.find(chosen, "app/settings.py"))


class TestAValueMadeAtRunTimeHoldsNoLiteral(RepoCase):
    """#2: a fake key for a gitleaks negative test, printed from a format whose value is made by
    `openssl` when the line runs."""

    def bash(self, command: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(self.repo)})

    def test_a_format_and_its_substitution_go_through(self):
        self.assertEqual([], redact.find("GITHUB_TOKEN" + _EQ + "ghp_%s\\n"))
        proc = self.bash(PRINTF_LINE)
        self.assertNotIn("credential", self.hook_reason(proc), proc.stdout)

    def test_a_literal_token_is_still_refused(self):
        proc = self.bash(f'printf "GITHUB_TOKEN{_EQ}{GITHUB_LITERAL}\\n" > deploy.env')
        self.assertIn("github-pat", self.hook_reason(proc), proc.stdout)


class TestARefusalNamesTheLineAndJudgesAsTheShellDoes(RepoCase):
    """#3: an `.env.example` written whole was refused naming no line, while the same lines
    appended with `printf >>` passed."""

    LINES = ENV_EXAMPLE + "CHAT_LIMIT_MESSAGES=10\nCHAT_LIMIT_WINDOW_S=600\n"

    def written(self, tool: str, content: str):
        target = self.repo / ".env.example"
        tool_input = ({"file_path": str(target), "content": content} if tool == "Write" else
                      {"command": f"cat > {target} <<'EOF'\n{content}EOF"})
        return self.hook_reason(self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": tool,
            "tool_input": tool_input, "cwd": str(self.repo)}))

    def test_a_key_is_named_by_its_line(self):
        text = f"db:\n  password:\n    {KEY}\n"
        found = redact.locate(text)
        self.assertEqual([("github-pat", 3)], [(name, number) for name, number, _ in found])
        self.assertNotIn(KEY, str(found))

    def test_a_tool_and_the_shell_get_the_same_answer(self):
        for tool in ("Write", "Bash"):
            with self.subTest(tool=tool):
                self.assertNotIn("credential", self.written(tool, self.LINES))
                said = self.written(tool, self.LINES.replace(VARIABLE + _EQ, VARIABLE + _EQ + KEY))
                self.assertRegex(said, r"line 1[45]: SESSION_SECRET=\[REDACTED\]")
                self.assertNotIn(KEY, said)


class TestAReportKeepsItsProse(RepoCase):
    """#11: the scrubber took a word of a report's prose after a name for its value."""

    def test_the_reports_come_back_whole(self):
        for text in (REPORT_421, REPORT_422):
            with self.subTest(text=text[60:120]):
                self.assertEqual(text, redact.scrub(text))
                self.assertEqual([], redact.find(text))

    def test_a_key_after_the_same_names_is_still_scrubbed(self):
        for text in ("LLM_API_KEY" + _EQ + KEY + " in the report", "not a secret: " + KEY,
                     "LLM_API_KEY" + _EQ + " " + KEY):
            with self.subTest(text=text):
                scrubbed = redact.scrub(text)
                self.assertNotIn(KEY, scrubbed)
                self.assertTrue(scrubbed.startswith(text[:text.index(KEY)]), scrubbed)

    def test_a_report_about_no_refusal_quotes_none(self):
        said = ["claude-bestpractice: refusing this write — it contains what looks like a credential "
                "(assigned-secret)."]
        self.assertEqual("", defects.refusal_meant(
            "After compaction the SessionStart RESTORED AFTER COMPACTION block names the wrong card", said))
        self.assertEqual(said[0], defects.refusal_meant(
            "assigned-secret refused a credential that was an empty value", said))


# #436, its body as the session wrote it, before the report's double quotes ran its code spans.
ISSUE_436 = (
    "Tokens: `.claude/worktrees/<name>` is the linked tree's path, read by `worktree_path` after "
    "`Path.resolve()`, and `hookio.judged_at` names the tree a call is judged in.\n"
)
# Words a secret's name is made of, with no secret after them.
NAMED_NOT_SECRETS = (
    "API_KEY: see docs\n",
    "password: the user's own\n",
    "secret = os.environ['X']\n",
    "token = get_token()\n",
)


class TestWordsAboutASecretAreNotOne(RepoCase):
    """#436: what the report was about, and what its words were refused as. Prose and code that
    name a key, a password or a token hold none, in a program, a document or a config."""

    def test_the_issue_and_its_neighbours_are_written_unrefused(self):
        self.claim_a_task("s1")
        for text in (ISSUE_436, *NAMED_NOT_SECRETS):
            self.assertEqual(text, redact.scrub(text))
            self.assertEqual([], redact.find(text))
            for name in ("notes.py", "notes.md", "notes.yaml"):
                with self.subTest(text=text, file=name):
                    proc = self.run_hook("pre-tool", {
                        "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
                        "tool_input": {"file_path": str(self.repo / name), "content": text}})
                    self.assertNotEqual("deny", self.hook_decision(proc), self.hook_reason(proc))
        key = "ghp" + "_" + "Zr8Kq2Wm5Np7Tx3Lv9BcXa4Yd6Fh1Jk0Qs5U"
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "notes.py"), "content": f"token = '{key}'\n"}})
        self.assertEqual("deny", self.hook_decision(proc), "the same write with a key in it is refused")


# #458: a test of a subscription refused for a login in its URL, the address one the RFCs keep
# for examples (RFC 5737). The session took the password out to get it written, as the refusal
# named no way to write a value that is fake on purpose.
ISSUE_458 = 'REFUSED_FEED = "https://alice:wonderland" "@203.0.113.7/subscriptions/feed.xml"'.replace('" "', "")


class TestAFakeValueInATestIsWrittenByItsMark(RepoCase):
    """#458: the refusal names gitleaks' mark, and the marked line is written."""

    def write_it(self, content: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "tests/test_subscriptions.py"),
                           "content": content}})

    def test_the_refusal_names_the_mark_and_the_marked_line_is_written(self):
        self.claim_a_task("s1")
        refused = self.hook_reason(self.write_it(ISSUE_458 + "\n"))
        self.assertIn("credential", refused)
        self.assertIn("# gitleaks" + ":allow", refused)
        proc = self.write_it(ISSUE_458 + "  # gitleaks" + ":allow\n")
        self.assertNotIn("credential", self.hook_reason(proc), proc.stdout)


if __name__ == "__main__":
    import unittest

    unittest.main()
