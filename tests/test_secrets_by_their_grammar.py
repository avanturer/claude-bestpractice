"""A credential is a literal its file's own grammar finds, judged by its characters (card 0049).

The scan read every write with one pattern and a stack of exemptions, each written for the
example it was filed for: a literal default after a shell's ':-' passed for the brace before it,
an unquoted value for a dot in it, a quoted one for a word it began with. Ordinary code was
refused beside them. A literal is now what `tokenize`, JSON, the dotenv line, `shlex`, a
YAML line grammar or the C family's string syntax says it is, and a credential is one whose
characters change class as a random draw's do, at thresholds fitted on this machine's committed
writes. The values below are made up and assembled from pieces, so no file of the suite holds
one whole.
"""

from __future__ import annotations

import ast
import json
import random
import shutil
import string
import subprocess
import sys
import unittest

from helpers import REPO_ROOT, RepoCase

from claude_bestpractice import config, literals, redact, vouch

sys.path.insert(0, str(REPO_ROOT / "tools"))

import fit_secret_judge  # noqa: E402

K1 = "Xk9p" + "Q2mLr7tB"
K2 = "a8F3kQ9z" + "P2mX7rT1"
K3 = "Kx9fQ2" + ".pLm7RtZq"
K4 = "k9F2mQ8" + "rT3pL7"
WORD = "".join(map(chr, (0x43F, 0x430, 0x440, 0x43E, 0x43B, 0x44C)))
D = "$" + "{"


class TestWhatTheAuditFoundMissed(unittest.TestCase):
    """Each let through by an exemption written for another example, now read and caught."""

    MISSED = (
        ("docker-compose.yml",
         "services:\n  db:\n    environment:\n      POSTGRES_PASSWORD: " + D + "POSTGRES_PASSWORD:-" + K1 + "}\n"),
        ("deploy.sh", 'export API_TOKEN="' + D + 'API_TOKEN:-' + K2 + '}"\n'),
        (".env", "SESSION_SECRET=" + K3 + "\n"),
        (None, "SESSION_SECRET=" + K3),
        (".env", "API_KEY=xxx" + K4 + "\n"),
        ("app/settings.py", 'API_KEY = "your_' + K4 + '"\n'),
        ("app/settings.py", 'API_KEY = "config.' + K1 + '"\n'),
        ("app/settings.py", 'API_KEY = "' + K1 + '..."\n'),
        ("app/settings.py", 'TOKEN = "k9F%' + 'sQ8m"\n'),
        ("app/settings.py", 'API_TOKEN = "X-Kx9fQ2' + '-Lm7RtZq"\n'),
        ("app/settings.py", 'API_KEY_A8F3KQ9Z = "a8f3' + 'kq9z"\n'),
        (".env", "DB_PASSWORD=Xk9(" + "pQ2]mLr7\n"),
        (".env", "API_TOKEN=4820391756" + "4829301746\n"),
    )
    ORDINARY = (
        ("config/auth.yml", "token_type: bearer_with_refresh\n"),
        ("src/session.ts", "const token = session?.user?.accessToken\n"),
        (None, "const token = session?.user?.accessToken"),
        ("config/locales/en.yml", "en:\n  errors:\n    password_mismatch: Passwords do not match\n"),
        (None, "password_mismatch: Passwords do not match"),
    )

    def test_each_miss_is_caught(self):
        for path, text in self.MISSED:
            with self.subTest(path=path, text=text):
                self.assertEqual(["assigned-secret"], redact.find(text, path))

    def test_the_ordinary_lines_pass(self):
        for path, text in self.ORDINARY:
            with self.subTest(path=path, text=text):
                self.assertEqual([], redact.find(text, path))
                self.assertEqual(text, redact.scrub(text))


class TestTheGrammarSaysWhatALiteralIs(unittest.TestCase):
    def read(self, text: str, path: str | None) -> list[tuple[str, str]]:
        return [(found.name, found.value) for found in literals.read(text, path)]

    def test_code_is_no_literal_where_its_grammar_says_so(self):
        self.assertEqual([], self.read("token = session.user.token\npassword = make_password(seed)\n", "a.py"))
        self.assertEqual([], self.read("// const password = 'commented out';\nconst token = getToken();\n", "a.ts"))
        self.assertEqual([], self.read("# token = 'commented'\n", "a.rb"))

    def test_the_c_family_strings_and_names(self):
        text = ('const password: string = "p1";\nconst re = /["\']/g; const apiKey = `k' + D + 'x}y`;\n'
                'var secret string = "g1"\ncfg := Config{Password: "g2"}\nh = { :token => \'r1\' }\n')
        self.assertEqual([("password", "p1"), ("apiKey", "ky"), ("secret", "g1"), ("Password", "g2"),
                          ("token", "r1")], self.read(text, "a.ts"))

    def test_python_joins_what_its_compiler_joins(self):
        text = ('password = "ab" "cd"\nx = f"to{y}ken"\ndef f(token: str = "q1"):\n    pass\n'
                'env["API_KEY"] = "e1"\n')
        self.assertEqual([("password", "abcd"), ("x", "token"), ("token", "q1"), ("API_KEY", "e1")],
                         self.read(text, "a.py"))

    def test_a_fragment_is_read_on_past_what_it_cannot_close(self):
        self.assertEqual([("secret", "s1")], self.read('    secret = "s1"\n  call(\n', "a.py"))

    def test_dotenv_lines(self):
        text = ("export A_TOKEN='lit " + D + "X}'\nB_SECRET=bare # comment\n# C_TOKEN=commented\n"
                'D_KEY="q\\"uoted"\n')
        self.assertEqual([("A_TOKEN", "lit " + D + "X}"), ("B_SECRET", "bare"), ("D_KEY", 'q"uoted')],
                         self.read(text, ".env.production"))

    def test_yaml_values_by_its_line_grammar(self):
        text = ("password:\n  description: not a value\nsecret:\n  on-the-next-line\nkey: |\n  one\n  two\n"
                'token: "q\\"uoted" # comment\n')
        self.assertEqual([("description", "not a value"), ("secret", "on-the-next-line"), ("key", "one\ntwo"),
                          ("token", 'q"uoted')], self.read(text, "config.yml"))

    def test_a_compose_environment_list_sets_its_names(self):
        text = "services:\n  a:\n    environment:\n      - DB_TOKEN=abc" + D + "X}\n"
        self.assertIn(("DB_TOKEN", "abc"), self.read(text, "compose.yaml"))

    def test_a_shell_word_by_shlex(self):
        text = "mysql --password=pw#x app # tok=c\nX='multi\nline'\n"
        self.assertEqual([("password", "pw#x"), ("X", "multi\nline")], self.read(text, "run.sh"))

    def test_a_markdown_fence_by_the_language_it_names(self):
        text = 'Set it up:\n```python\npassword = name\ntoken = "lit"\n```\n'
        self.assertEqual([("token", "lit")], self.read(text, "README.md"))

    def test_an_interpreter_named_on_the_first_line(self):
        self.assertEqual([], self.read("#!/usr/bin/env python3\ntoken = raw.strip()\n", "plugin/bin/gate"))

    def test_a_shell_default_is_set_under_the_variable_it_defaults(self):
        self.assertIn(("DB_PASSWORD", "x1"), self.read('pw="' + D + 'DB_PASSWORD:-x1}"\n', None))
        self.assertEqual([], [pair for pair in self.read(': "' + D + 'MAIL_PASSWORD:?required}"\n', None)
                              if pair[0] == "MAIL_PASSWORD"])


class TestTheReadingIsTheProgramsOwn(unittest.TestCase):
    """Asked of the program the grammar belongs to, on generated inputs."""

    def setUp(self) -> None:
        self.pick = random.Random(49)

    def word(self, alphabet: str, longest: int = 12) -> str:
        return "".join(self.pick.choice(alphabet) for _ in range(self.pick.randint(1, longest)))

    def test_what_python_makes_of_a_string(self):
        alphabet = string.ascii_letters + string.digits + "\"'\\{}$ \t" + WORD
        for _ in range(300):
            left, right = self.word(alphabet), self.word(alphabet)
            text = f"secret = {left!r} {right!r}\n"
            with self.subTest(text=text):
                self.assertEqual([ast.literal_eval(f"{left!r} {right!r}")],
                                 [found.value for found in literals.read(text, "a.py")])

    def test_what_json_makes_of_a_value(self):
        alphabet = string.printable + WORD
        for _ in range(200):
            document = {f"token_{n}": self.word(alphabet) for n in range(3)}
            text = json.dumps({"nested": document}, ensure_ascii=self.pick.random() < 0.5,
                              indent=self.pick.choice((None, 2)))
            with self.subTest(text=text):
                read = {found.name: found.value for found in literals.read(text, "a.json")}
                self.assertEqual(document, {name: value for name, value in read.items()
                                            if name.startswith("token_")})

    @unittest.skipUnless(shutil.which("bash"), "bash is the program the default belongs to")
    def test_what_bash_makes_of_a_default(self):
        alphabet = string.ascii_letters + string.digits + "._-/:@%+"
        cases = []
        for _ in range(60):
            operator = self.pick.choice((":-", "-", ":=", "="))
            inner = D + "W" + self.pick.choice((":-", "-")) + self.word(alphabet) + "}"
            word = self.word(alphabet) + (inner if self.pick.random() < 0.3 else "")
            cases.append(D + "V" + operator + word + "}"
                         + self.pick.choice(("", D + "V2}", "$V3", self.word(alphabet))))
        # Each unset again: `:=` and `=` assign the variable, as the shell does.
        script = "; ".join(f"unset V V2 V3 W; printf '%s\\0' \"{case}\"" for case in cases)
        made = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                              check=True, timeout=30).stdout.split("\0")[:-1]
        self.assertEqual(len(cases), len(made))
        for case, bash_made in zip(cases, made):
            with self.subTest(case=case):
                self.assertEqual(bash_made, literals.substituted(case))


class TestTheJudgeIsMeasured(unittest.TestCase):
    """The thresholds are `tools/fit_secret_judge.py`'s. Here they are held to what they measure
    on a set committed with the tree: the tool's seeded keys and the audit's misses, against the
    literals of this repository's own `plugin/` and `tools/`."""

    def negatives(self) -> list:
        files = subprocess.run(["git", "ls-files", "plugin", "tools"], cwd=REPO_ROOT, capture_output=True,
                               text=True, check=True).stdout.split()
        found = {}
        for name in files:
            try:
                text = (REPO_ROOT / name).read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for literal in literals.read(text, name):
                found.setdefault((literal.name, literal.value, literal.certain), literal)
        return list(found.values())

    def test_precision_and_recall_at_the_fitted_thresholds(self):
        measured = fit_secret_judge.measure(fit_secret_judge.positives(), self.negatives(), redact.FITTED)
        self.assertGreaterEqual(measured["recall_named"], 0.997, measured)
        self.assertGreaterEqual(measured["recall_in_doubt"], 0.976, measured)
        self.assertEqual(0, measured["refused_as_written"], measured)
        self.assertEqual(1.0, measured["precision_named"], measured)
        self.assertLessEqual(measured["refused_in_doubt"], 0.01 * measured["negatives"], measured)
        self.assertGreaterEqual(measured["precision_in_doubt"], 0.99, measured)

    def test_the_keys_are_the_same_for_the_same_seed(self):
        self.assertEqual(fit_secret_judge.fake_keys(50), fit_secret_judge.fake_keys(50))
        self.assertEqual(3011, len(fit_secret_judge.positives()))

    def test_a_placeholder_by_its_shape(self):
        for value in ("changeme", "your-api-key-here", "CHANGE_ME", "<your-token>", "{{ token }}",
                      "[REDACTED]", "correct_horse_battery", "Passwords do not match", "xxxxxxxxxxxx",
                      "12345678", "1043.7712", WORD + "-" + WORD + "-2024"):
            with self.subTest(value=value):
                self.assertFalse(redact.is_credential("API_KEY", value))

    def test_a_name_that_is_about_a_secret_asks_more(self):
        """`token_type`, `ascApiKeyId`: a value one switch from words is no key there, a drawn one is."""
        self.assertFalse(redact.is_credential("ascApiKeyId", "ABCD123456"))
        self.assertTrue(redact.is_credential("API_KEY", "ABCD123456"))
        self.assertTrue(redact.is_credential("ascApiKeyId", K2))


class TestWhatANameThatIsTheSecretHolds(unittest.TestCase):
    """Decision 0131: under a name that ends in what it holds, where a known grammar says the value
    is a literal, in a file a commit carries, a value is a credential whatever its characters. A
    password a person chose reads as words, as a placeholder does, and only structure tells them
    apart: a test's or a template's file, an environment lookup's default with nothing drawn in
    it, a value shaped as a placeholder (nothing, one character over and over, a bracketed
    template, the words of its own name)."""

    COMPOSE = "services:\n  db:\n    environment:\n"
    REFUSED = (
        ("config/production.env", "PROD_DB_PASSWORD=postgres\n"),
        ("app/settings.py", 'PASSWORD = "correcthorsebatterystaple"\n'),
        ("deploy.sh", "export DEPLOY_TOKEN=correct_horse_battery\n"),
        ("docker-compose.yml", COMPOSE + "      - POSTGRES_PASSWORD=correctHorseBattery\n"),
        ("src/config.ts", 'export const apiKey = "hunter2hunter2";\n'),
        ("app/settings.py", 'SECRET_KEY = "12345678abcd"\n'),
        (None, '{"url": "amqp://guest:rabbitpass@mq:5672"}'),
        ("app/settings.py", 'SECRET_KEY = os.environ.get("SECRET_KEY", "' + K1 + '")\n'),
        ("docker-compose.yml", COMPOSE + "      POSTGRES_PASSWORD: " + D + "POSTGRES_PASSWORD:-" + K1 + "}\n"),
        ("tests/test_web.py", 'session_secret = "' + K2 + '"\n'),
    )
    PASSED = (
        (".env.example", "API_KEY=\nLLM_API_KEY=your-api-key-here\nADMIN_PASSWORD=CHANGE_ME\n"
                         "DATABASE_URL=postgresql://gen_user:CHANGE_ME@HOST:5432/app\n"),
        ("config/settings.example.yaml", "password: correcthorsebattery\n"),
        ("app/settings.py", 'SECRET_KEY = os.environ.get("SECRET_KEY", "change-me-in-production")\n'),
        ("app/settings.py", 'SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-insecure")\n'),
        ("src/config.ts", 'export const token = process.env.API_TOKEN ?? "local-dev-token";\n'),
        ("docker-compose.yml", COMPOSE + "      POSTGRES_PASSWORD: " + D + "POSTGRES_PASSWORD:-postgres}\n"),
        ("config/application.yml", "spring:\n  datasource:\n    password: " + D + "DB_PASSWORD:localdev}\n"),
        ("config/database.yml", "db:\n  password:\n    " + D + "DB_PASSWORD}\n"),
        ("tests/test_web.py", 'session_secret = "wrong-horse-battery"\n'),
        ("app/settings.py", 'API_KEY = "your-api-key-here"\nPASSWORD = "********"\nTOKEN = "<token>"\n'
                            'SECRET = ""\nPIN_PASSWORD = "00000000"\n'),
        ("config/auth.yml", "token_type: bearer_with_refresh\n"),
        (None, "'loss_per_token': '0.41321987'"),
    )

    def test_a_password_a_person_chose_is_refused(self):
        for path, text in self.REFUSED:
            with self.subTest(path=path, text=text):
                self.assertTrue(redact.find(text, path))

    def test_what_structure_says_stands_in_for_one_is_not(self):
        for path, text in self.PASSED:
            with self.subTest(path=path, text=text):
                self.assertEqual([], redact.find(text, path))


class TestTextOfNoKnownGrammar(unittest.TestCase):
    """With no grammar to say a value is a literal at all (a note, a query, a shell command's
    words), its characters judge it, at the fitted thresholds: a bare word after `name =` with
    spaces is a variable in code as often, and asks the most."""

    WORDS = ("PASSWORD=correcthorsebatterystaple", "DB_PASSWORD=correct_horse_battery",
             "PROD_DB_PASSWORD=postgres", 'DB_PASSWORD = "correct-horse-battery"', "API_KEY=CORRECTHORSE",
             '        mock_cfg.VISION_API_KEY = "test-key"', 'token = "YOOKASSA_MCP_TOKEN_CATERING"\n',
             "TOKEN=abc...defghijk", "PASSWORD=1234-abcd-5678", 'API_TOKEN = "Abcd-Efgh-Ijkl"',
             "password: correcthorsebattery", 'print("token: abcdefghij, user")')
    IN_DOUBT = ("password = admin123456", "password = hunter22", "obj.password = hunter22",
                "this.password = p@ssw0rd!x", "session_token = new_token2", "  password: Hunter2SuperSecret")

    def test_words_pass(self):
        for text in self.WORDS:
            with self.subTest(text=text):
                self.assertEqual([], redact.find(text))

    def test_a_bare_word_asks_more_and_a_drawn_one_is_caught(self):
        for text in self.IN_DOUBT:
            with self.subTest(text=text):
                self.assertEqual([], redact.find(text))
                name = text.split("=")[0].split(":")[0].strip()
                self.assertEqual(["assigned-secret"], redact.find(name + ' = "' + K1 + '"'))

    def test_where_the_grammar_is_known_the_same_word_is_read_as_it_is(self):
        self.assertEqual(["assigned-secret"], redact.find("PASSWORD=admin123456\n", "deploy/prod.env"))
        self.assertEqual(["assigned-secret"], redact.find('password = "admin123456"\n', "app/settings.py"))
        self.assertEqual([], redact.find("password = admin123456\n", "app/settings.py"))


class TestTheScanAsksGitWhereTheWriteLands(RepoCase):
    """A credential matters where a commit could carry it: in a working tree, at a path git does
    not ignore. The audit's own probe file, in a scratch directory, was refused."""

    def written(self, path, content: str) -> str:
        return self.hook_reason(self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(path), "content": content}}))

    def test_a_scratch_file_outside_every_repository_is_not_scanned(self):
        scratch = self.tmp / "scratch"
        scratch.mkdir()
        self.assertNotIn("credential", self.written(scratch / "probe.env", "API_TOKEN=" + K1 + "\n"))

    def test_a_file_git_ignores_is_not_scanned(self):
        (self.repo / ".gitignore").write_text("local/\n", encoding="utf-8")
        self.assertNotIn("credential", self.written(self.repo / "local" / "keys.env", "API_TOKEN=" + K1 + "\n"))

    def test_a_file_a_commit_could_carry_is(self):
        self.assertIn("credential", self.written(self.repo / "app" / "settings.env", "API_TOKEN=" + K1 + "\n"))


class TestAVouchAsksGitWhatItIgnores(RepoCase):
    """A read is vouched for only where it cannot reach a file git ignores: asked of git, not of a
    list of names. A tracked `.env.example` is in every clone already; an ignored `local.json` is
    where this project keeps its keys."""

    def setUp(self) -> None:
        super().setUp()
        (self.repo / ".gitignore").write_text("secrets/\nlocal.json\n", encoding="utf-8")
        (self.repo / "secrets").mkdir()
        (self.repo / "secrets" / "prod.json").write_text("{}", encoding="utf-8")
        (self.repo / "local.json").write_text("{}", encoding="utf-8")
        (self.repo / "src").mkdir()
        (self.repo / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
        (self.repo / ".env.example").write_text("API_KEY=\n", encoding="utf-8")

    def vouches(self, line: str) -> str:
        cfg = config.load(self.ctx())
        return vouch.for_bash(self.ctx(), line, ["make", "test"], self.repo,
                              require_worktree=cfg.require_worktree, protect_trunk=cfg.protect_trunk)

    def test_what_git_ignores_is_not_read_unasked(self):
        for line in ("cat local.json", "cat secrets/prod.json", "head *.json", "grep -rn TODO .",
                     "grep -R TODO", "ls -R", "tree", "rg -u TODO", "rg --no-ignore TODO secrets"):
            with self.subTest(line=line):
                self.assertEqual("", self.vouches(line))

    def test_what_git_tracks_or_would_is_read_unasked(self):
        for line in ("cat .env.example", "grep -rn TODO src", "rg TODO", "ls src", "cat src/*.py"):
            with self.subTest(line=line):
                self.assertNotEqual("", self.vouches(line))


if __name__ == "__main__":
    unittest.main()
