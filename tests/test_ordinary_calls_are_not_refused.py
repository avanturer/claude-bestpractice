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
    # Refused on 2.24.1 as "not a plain read": sed and awk read, as their own scripts say.
    "sed -n 1,60p .claude/claude-bestpractice/reviews/x.md",
    "sed -n '/^## /p;s/a/b/g' .claude/claude-bestpractice/config.json",
    "awk '$1 > 5 {print $2}' .claude/claude-bestpractice/config.json",
)

# What the brace was there to catch, which must still be caught from a linked tree.
STILL_TAKEN = (
    # sed and awk whose own script writes a file or runs a command.
    f"sed -i s/true/false/ {STATE}/config.json",
    f"sed 's/x/y/w {STATE}/config.json' /tmp/in",
    f"sed -n 1w{STATE}/config.json /tmp/in",
    f"awk '{{print > \"{STATE}/config.json\"}}' /tmp/in",
    f"awk '{{print}}' /tmp/in | awk '{{system(\"rm {STATE}/config.json\")}}'",
    f"rm -f {STATE}/{{failing-suite,last-green}}.json",
    f"rm -rf {STATE}/{{stage,config.json}}",
    f"rm -rf .claude/{{claude-bestpractice,other}}",
    f"cd {STATE} && rm {{config,failing-suite}}.json",
    "rm -rf $(git rev-parse --git-common-dir)/claude-bestpractice/sessions",
    "echo $(rm -f .claude/claude-bestpractice/config.json)",
    # Found reviewing 2.25.0: a sequence spells any one character, and a list past the cap was
    # read as written; each deletes or writes the state in bash.
    "echo '{}' > .claude/claude-bestpractice/c{o..o}nfig.json",
    "cp /tmp/x .claude/claude-bestpractice/c{o..o}nfig.json",
    "rm -rf .claude/claude-bestpractice/s{t..t}age",
    "rm -f .claude/claude-bestpractice/{a,b,c,d,e,f,g,h,}{a,b,c,d,e,f,g,h,}config.json",
    "rm -rf .claude/claude-{bestpractice,x}",
    # Re-review of 2.25.0, true on origin/main too: quotes and a backslash inside the name.
    "rm -rf .claude/claude-best''practice",
    'rm -rf .claude/claude-best""practice/stage',
    'rm -rf ".claude/claude-""bestpractice"',
    "rm -rf .claude/claude-bes\\tpractice",
    # Final review of 2.25.0, true on origin/main too: a path through `..`.
    "rm -rf .claude/worktrees/../claude-bestpractice",
    # Fourth review of 2.25.0: `..` later in code, a quoted space inside a brace, a brace inside
    # the word `claude`, and Tier B through a brace.
    "python3 -c \"import shutil; shutil.rmtree('.claude/claude-bestpractice'); print('../../x')\"",
    "python3 - <<'EOF'\nimport shutil\nshutil.rmtree('.claude/claude-bestpractice')\n"
    "sys.path.insert(0, '../../lib')\nEOF",
    'rm -rf .claude/claude-{x,"a b",best}practice',
    "rm -rf .claude/claude-{x,'a b',best}practice",
    "cd .claude && rm -rf cl{a,}ude-bestpractice",
    "cd .claude && rm -rf c{laude,x}-bestpractice/stage",
    "rm -rf .git/claude-{bestpractice,x}",
    # A shell's `-c` line is judged as the line it is, and what it is handed after it too.
    "bash -c 'rm -rf .claude/claude-bestpractice'",
    "sh -c 'ls; rm -f .claude/claude-bestpractice/config.json'",
    "bash -c 'rm -f \"$1\"' _ .claude/claude-bestpractice/config.json",
    "cd .claude && bash -c 'rm -rf claude-bestpractice'",
    "C=.claude/claude-bestpractice; bash -c \"rm -rf $C\"",
    "export C=.claude/claude-bestpractice; bash -c 'rm -rf \"$C\"'",
    # A script handed a path of the state, with no space in it, is handed that path.
    "python3 tools/wipe.py .claude/claude-bestpractice/config.json",
    # Full review of 2.25.0: a list past the cap with `.claude` its last item, `..` inside a brace,
    # and Tier B through a brace inside the word `claude` with no literal `claude` on the line.
    "rm -rf {" + ",".join(f"a{n}" for n in range(70)) + ",.claude}/claude-bestpractice",
    "rm -rf {" + ",".join(f"a{n}" for n in range(70)) + ",.claude}/claude-bestpractice/failing-suite.json",
    "rm -rf .claude/worktrees/{..,x}/claude-bestpractice/failing-suite.json",
    # Delta review of 2.25.0: one brace edge inside `.claude` or `..` defeated a rule written for
    # what lay past the cap; and a letter range spells what it does not write.
    "rm -rf {" + ",".join(f"a{n}" for n in range(70)) + ",.}claude/claude-bestpractice",
    "rm -rf {" + ",".join(f"a{n}" for n in range(70)) + ",.cl{a,}ude}/claude-bestpractice",
    "rm -rf .{" + ",".join(f"a{n}" for n in range(70)) + ",claude}/claude-bestpractice",
    "rm -rf {" + ",".join(f"a{n}" for n in range(70)) + ",.c}laude/claude-bestpractice/config.json",
    "rm -rf {" + ",".join(f"a{n}" for n in range(70)) + ",.{.,}}/.{.,}/claude-bestpractice",
    "rm -rf .git/{b..d}laude-bestpractice",
    # Its review: a sequence before a list was read as text, and nesting past 32 was not read.
    "rm -rf .git/{b..d}laude-bestpractice{,}",
    "rm -rf .git/{b..d}laude-bestpractice/{x,y}",
    'rm -rf "$(git rev-parse --git-common-dir)"/{b..d}laude-bestpractice{,}',
    "rm -rf .{b..d}laude/{b..d}laude-bestpractice/config.json{,}",
    "rm -rf .git/" + "{x," * 40 + "c" + "}" * 40 + "laude-bestpractice",
    # And its review: `${x}` inside a list, a `}` with no comma before it, a quoted or escaped `}`.
    'rm -rf "$(git rev-parse --git-common-dir)"/{c,${x}}laude-bestpractice',
    "rm -rf .git/{${x},c}laude-bestpractice",
    'rm -rf "$(git rev-parse --git-common-dir)"/{x}y,c}laude-bestpractice',
    "rm -rf .claude/{x}y,c}laude-bestpractice/config.json",
    "rm -rf \"$(git rev-parse --git-common-dir)\"/{c,'}'}laude-bestpractice",
    'rm -rf "$(git rev-parse --git-common-dir)"/{c,\\}}laude-bestpractice',
    'rm -rf "$(git rev-parse --git-common-dir)"/cl{a,}ude-bestpractice',
    "rm -rf $(git rev-parse --git-common-dir)/cl{a,}ude-bestpractice/sessions",
    # Card 0037, each a line bash hands the state to `rm` that the state gate let through, found by
    # comparing it with bash (tests/test_parsers_agree_with_bash.py): ANSI-C and locale quoting,
    # a backslash-newline, `.` and a doubled slash, a heredoc read where bash reads none or past
    # where bash ends it, the rest of a heredoc's line, and a pipe continued on the next line.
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
                        f"node /tmp/w.js '{spaced}/.git/claude-bestpractice/sessions'",
                        # Sixth review of 2.25.0: the same path behind a flag, a name, a variable.
                        f"python3 /tmp/w.py --config='{spaced}/.claude/claude-bestpractice/config.json'",
                        f"python3 /tmp/w.py 'out={spaced}/.claude/claude-bestpractice/config.json'",
                        "python3 /tmp/w.py \"$HOME/x y/.claude/claude-bestpractice/config.json\""):
            with self.subTest(command=command):
                self.assertNotEqual("", gate.guarded_state_named(command, spaced, tier_b))
        relative = "python3 /tmp/w.py 'probe repo/.claude/claude-bestpractice/config.json'"
        self.assertNotEqual("", gate.guarded_state_named(relative, self.tmp, tier_b))
        # Seventh review: relative behind a flag or a name, and a path in a structured argument.
        for command in ("python3 /tmp/w.py --config='probe repo/.claude/claude-bestpractice/config.json'",
                        "python3 /tmp/w.py 'out=probe repo/.claude/claude-bestpractice/config.json'",
                        "python3 /tmp/w.py 'my key=probe repo/.claude/claude-bestpractice/config.json'",
                        "python3 w.py '{\"path\": \".claude/claude-bestpractice/config.json\"}'",
                        "python3 w.py 'path: .claude/claude-bestpractice/config.json'"):
            with self.subTest(command=command):
                self.assertNotEqual("", gate.guarded_state_named(command, self.tmp, tier_b))
        # The cost: a needle spelling a path to the state is refused too; it goes in a file.
        needle = "python3 -I /tmp/scan.py 'head -60 .claude/claude-bestpractice/reviews' /tmp/x.jsonl"
        self.assertNotEqual("", gate.guarded_state_named(needle, spaced, tier_b))

    def test_a_substitution_never_closed_fills_nothing(self):
        name = "DB_" + "PASS" + "WORD"
        for text in (f'{name}="p$(Zq8vLm3Kx9RtW2"\n', f'{name.lower()} = "Tr0u$(b4dor9Lk"\n'):
            with self.subTest(text=text):
                self.assertEqual(["assigned-secret"], redact.find(text), text)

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

    def test_a_long_sequence_is_spelled_no_further_than_the_cap(self):
        """Re-review of 2.25.0: the whole range was built before the cut, 5 GB for {1..100000000}.
        Asked in a process held to 512 MB: run against the old code in-process, it took 36 GB of
        the shared machine before another session stopped it."""
        probe = ("import resource, sys; resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20));"
                 f"sys.path.insert(0, {str(LIB)!r}); from claude_bestpractice import shellcmd;"
                 "print(len(shellcmd.brace_expanded('x{1..1000000000}')))")
        done = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, text=True,
                              timeout=30)
        self.assertEqual("64", done.stdout.strip(), done.stderr[-400:])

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

    def test_a_long_brace_list_is_spelled_no_further_than_the_cap(self):
        """Final review of 2.25.0: every item of the first list was built whole, 355 MB."""
        probe = ("import resource, sys; resource.setrlimit(resource.RLIMIT_AS, (256 << 20, 256 << 20));"
                 f"sys.path.insert(0, {str(LIB)!r}); from claude_bestpractice import shellcmd;"
                 "word = '{' + ','.join(str(n) for n in range(3000)) + '}' + 'x' * 200000;"
                 "print(len(shellcmd.brace_expanded(word)) <= 65)")
        done = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, text=True,
                              timeout=30)
        self.assertEqual("True", done.stdout.strip(), done.stderr[-400:])

    def test_what_a_brace_can_spell_is_asked_of_its_structure_with_no_cap(self):
        """Delta review of 2.25.0: past the cap, every rule about the spellings was one brace short."""
        from claude_bestpractice import shellcmd

        many = "{" + ",".join(f"a{n}" for n in range(5000)) + "}"
        self.assertTrue(shellcmd.can_spell(many + "{x,.c}laude", "claude"))
        self.assertTrue(shellcmd.can_spell("x{1..1000000000}" + many + "/{b..d}laude", "claude"))
        self.assertFalse(shellcmd.can_spell("../out/{a..z}/{0..9}" + many, "claude"))

    def test_braces_are_read_as_bash_reads_them(self):
        """Three reviews of 2.25.0 each found a word the brace reader and bash read apart: a sequence
        before a list, `${x}` inside a list, a `}` with no comma before it, a quoted `}`. Kept as a
        check against bash itself: what it can spell, and what it expands to, on random words."""
        import random
        import tempfile
        from concurrent.futures import ThreadPoolExecutor
        from claude_bestpractice import shellcmd

        pick = random.Random(429)
        atoms = ["c", "l", "a", "u", "d", "e", "x", "cl", "aude", "{", "}", ",", "{a..e}", "{b..d}",
                 "{c..c}", "{,}", "{x,c}", "{1..3}", "..", "'", '"', "'}'", "'{'", "','", '"}"', "\\}",
                 "\\{", "\\,", "${x}", "$x", "$(printf c)", '"$(printf ,)"', "${x:-a}"]
        words = ["".join(pick.choice(atoms) for _ in range(pick.randint(1, 10))) for _ in range(500)]
        where = tempfile.mkdtemp()

        def made(word):
            done = subprocess.run(["env", "-i", "PATH=/usr/bin:/bin", "x=Q", "bash", "--norc",
                                   "--noprofile", "-c", "set -f; printf '%s\\001' " + word],
                                  capture_output=True, text=True, timeout=10, cwd=where)
            return None if done.returncode or done.stderr else done.stdout

        with ThreadPoolExecutor(8) as pool:
            outcomes = list(pool.map(made, words))
        judged = [(word, out) for word, out in zip(words, outcomes) if out is not None]
        for word, out in judged:
            with self.subTest(word=word):
                self.agrees(shellcmd, word, out)
        self.assertGreater(len(judged), 300)

    def agrees(self, shellcmd, word: str, out: str) -> None:
        """A parameter's value is not known to the reader: with `$` in the word, only the safe
        direction holds, what bash spells the reader can."""
        if "claude" in out:
            self.assertTrue(shellcmd.can_spell(word, "claude"))
        if "$" in word:
            return
        self.assertEqual("claude" in out, shellcmd.can_spell(word, "claude"))
        spelled = [w for w in out.split("\x01") if w]
        if len(spelled) <= 64:
            self.assertEqual(sorted(spelled),
                             sorted(w for w in shellcmd.brace_expanded(word, unquote=True) if w))

    def test_a_brace_that_expands_to_the_state_is_still_taken(self):
        for where in (self.tree, self.repo):
            for command in STILL_TAKEN:
                with self.subTest(where=where.name, command=command):
                    self.assertNotEqual("", self.gate.guarded_state_named(command, where, self.tier_b))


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
LITERAL = "Zx8Lq2Wv9" + "Rt4Yp1N"
VARIABLE = "SESSION_" + "SECRET"


class TestAnEmptyOrNamedValueIsNoCredential(RepoCase):
    def test_an_empty_assignment_takes_nothing_from_the_next_line(self):
        self.assertEqual([], redact.find(ENV_EXAMPLE))
        self.assertEqual([], redact.find(VARIABLE + "=\nPUBLIC_BASE_URL=http://127.0.0.1:8080\n"))
        # Found reviewing 2.25.0: a value on the next, indented line is still the key's.
        for text in (f"password:\n  {LITERAL}\n", f"db:\n  password:\n    {LITERAL}\n",
                     '{"api_token":\n  "' + LITERAL + '"}', f'API_KEY =\n  "{LITERAL}"\n'):
            self.assertEqual(["assigned-secret"], redact.find(text), text)
        for text in ("password:\n  description: The account password\n",
                     "class TokenForm:\n    token_confirmation = Field()\n",
                     "with open(path) as token_file:\n    contents = token_file.read()\n"):
            self.assertEqual([], redact.find(text), text)
        # Final review of 2.25.0: base64 padding and a comment after the value.
        for text in ("password:\n  cGFzc3dvcmQxMjM0NTY=\n", f"password:\n  {LITERAL}  # prod\n"):
            self.assertEqual(["assigned-secret"], redact.find(text), text)

    def test_a_value_on_its_own_line_is_still_read(self):
        self.assertEqual(["assigned-secret"], redact.find(f"{VARIABLE}={LITERAL}\n"))
        self.assertEqual(["assigned-secret"],
                         redact.find(ENV_EXAMPLE.replace(VARIABLE + "=", VARIABLE + "=" + LITERAL)))

    def test_the_name_of_a_variable_is_not_its_value(self):
        self.assertEqual([], redact.find(PROFILE))
        self.assertEqual(PROFILE, redact.scrub(PROFILE))

    def test_a_literal_under_such_a_name_is_still_a_credential(self):
        for text in ("agent_token_env" + _IS + f'"{LITERAL}"\n', "token" + _IS + f'"{LITERAL}"\n'):
            with self.subTest(text=text):
                self.assertEqual(["assigned-secret"], redact.find(text))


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

    def test_the_same_body_is_still_a_repeat(self):
        target = str(self.repo / "notes.txt")
        said = [self.hook_reason(self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": target, "content": "same\n"}})) for _ in range(6)]
        self.assertTrue(any("in a row" in reason for reason in said), said)


class TestAPollWithTimeBetweenIsNoRepeat(RepoCase):
    """A script polling CI with `sleep(8000)` between calls, the same `gh run list` each time: refused
    seven times as "has now been run 4…10 times in a row with nothing in between". Time passing
    between two reads is what a poll is; a call that writes, repeated, is still a loop."""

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

    def test_the_same_poll_with_no_time_between_is_still_a_repeat(self):
        said = self.polled(f"cd '{self.repo}' && {self.POLL}", times=6, apart=0)
        self.assertTrue(any("in a row" in reason for reason in said), [r[:160] for r in said])

    def test_a_call_that_writes_is_still_a_repeat_however_far_apart(self):
        for command in ("echo x >> notes.txt", f"{self.POLL} > runs.json",
                        "curl -s -o page.html http://127.0.0.1:8080/"):
            with self.subTest(command=command):
                said = self.polled(command, times=6)
                self.assertTrue(any("in a row" in reason for reason in said), [r[:160] for r in said])
                self.call("pwd")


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
# parts, as LITERAL above is, so this file can be written through the gate it tests.
_EQ = "="
FIXTURE_LINE = "app = create_app(AppDeps(session_secret" + _EQ + '"test-session-secret"))\n'
FIXTURE_WORDS = ("test-session-secret", "fake-api-key-for-tests", "dummy-token-value",
                 "wrong-password", "example_secret_key")
RANDOM_IN_A_TEST = ("Zx8Lq2Wv9Rt4Yp1N", "test_9f8a7b6c5d4e3f2a1b0c")
PRINTF_LINE = 'printf "GITHUB_TOKEN' + _EQ + 'ghp_%s\\n" "$(openssl rand -hex 18)" > deploy.env'
GITHUB_LITERAL = "ghp_" + "Zx8Lq2Wv9Rt4Yp1NZx8Lq2Wv9Rt4Yp1NAb"
REPORT_421 = ("PreToolUse:Write assigned-secret refused a new .env.example whose secret-named variables "
              "are all EMPTY (e.g. LLM_API_KEY" + _EQ + " followed by a newline and the next variable "
              "name). Expected: an empty assignment in *.example is not a credential. Plugin 2.24.1.")
REPORT_422 = ("PreToolUse:Write assigned-secret refused a shop profile TOML where the value is the NAME of "
              "an environment variable, not a secret" + ": yookassa_token_env " + _EQ + ' "YOOKASSA_MCP_TOKEN_'
              'CATERING". Expected: an UPPER_SNAKE env-var name assigned to a *_env key is a reference, '
              "not a credential. Plugin 2.24.1.")


class TestAPlaceholderInATestIsNoCredential(RepoCase):
    """#1: `tests/test_web.py` was refused for `session_secret` set to "test-session-secret". A
    test's literal is judged by its characters (`testcount.is_test_file`); outside a test, under a
    name that is the secret itself, it is a credential whatever they are (decision 0138)."""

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

    def test_a_random_value_in_a_test_is_still_one(self):
        for value in RANDOM_IN_A_TEST:
            with self.subTest(value=value):
                self.assertEqual(["assigned-secret"],
                                 redact.find("session_secret" + _EQ + f'"{value}"', "tests/test_web.py"))
        proc = self.write("tests/test_web.py", FIXTURE_LINE.replace("test-session-secret", LITERAL))
        self.assertIn("credential", self.hook_reason(proc), proc.stdout)

    def test_the_same_words_outside_a_test(self):
        """`test-session-secret` holds the words of its own name, `session_secret`, and nothing drawn:
        a placeholder by its shape in any file. Words that are not its name's are a password there."""
        self.assertEqual([], redact.find(FIXTURE_LINE, "app/settings.py"))
        chosen = FIXTURE_LINE.replace("test-session-secret", "correct-horse-battery")
        self.assertEqual([], redact.find(chosen, "tests/test_web.py"))
        self.assertEqual(["assigned-secret"], redact.find(chosen, "app/settings.py"))
        proc = self.write("app/settings.py", chosen)
        self.assertIn("credential", self.hook_reason(proc), proc.stdout)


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
        self.assertIn("github-token", self.hook_reason(proc), proc.stdout)
        self.assertEqual(["assigned-secret"], redact.find("TOKEN" + _EQ + f'"{LITERAL}%s"'))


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

    def test_a_value_on_the_next_line_is_named_by_its_line(self):
        text = f"db:\n  password:\n    {LITERAL}\n"
        found = redact.locate(text)
        self.assertEqual([("assigned-secret", 2)], [(name, number) for name, number, _ in found])
        self.assertNotIn(LITERAL, str(found))

    def test_a_tool_and_the_shell_get_the_same_answer(self):
        for tool in ("Write", "Bash"):
            with self.subTest(tool=tool):
                self.assertNotIn("credential", self.written(tool, self.LINES))
                said = self.written(tool, self.LINES.replace(VARIABLE + _EQ, VARIABLE + _EQ + LITERAL))
                self.assertRegex(said, r"line 1[45]: SESSION_SECRET=\[REDACTED\]")
                self.assertNotIn(LITERAL, said)


class TestAReportKeepsItsProse(RepoCase):
    """#11: the scrubber took a word of a report's prose after a name for its value."""

    def test_the_reports_come_back_whole(self):
        for text in (REPORT_421, REPORT_422):
            with self.subTest(text=text[60:120]):
                self.assertEqual(text, redact.scrub(text))
                self.assertEqual([], redact.find(text))

    def test_a_value_after_the_same_names_is_still_scrubbed(self):
        for text in ("LLM_API_KEY" + _EQ + LITERAL + " in the report", "not a secret: " + LITERAL,
                     "LLM_API_KEY" + _EQ + " " + LITERAL):
            with self.subTest(text=text):
                scrubbed = redact.scrub(text)
                self.assertNotIn(LITERAL, scrubbed)
                self.assertTrue(scrubbed.startswith(text[:text.index(LITERAL)]), scrubbed)

    def test_a_report_about_no_refusal_quotes_none(self):
        said = ["claude-bestpractice: refusing this write — it contains what looks like a credential "
                "(assigned-secret)."]
        self.assertEqual("", defects.refusal_meant(
            "After compaction the SessionStart RESTORED AFTER COMPACTION block names the wrong card", said))
        self.assertEqual(said[0], defects.refusal_meant(
            "assigned-secret refused a credential that was an empty value", said))


if __name__ == "__main__":
    import unittest

    unittest.main()
