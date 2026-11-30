"""A credential is a key in a known format, and nothing else (decision 0142).

The scan refuses a write only for what gitleaks' default config spells as a vendor's own token
(`secretformats`, vendored), a private key block, or a password in a URL. Each vendored rule is
held to a value drawn from its own regex, as gitleaks' own tests draw theirs, and the whole set to
every file this repository tracks, ordinary text that must not read as a key. The values are
drawn at run time, so no file of the suite holds one.
"""

from __future__ import annotations

import random
import re
import subprocess
import unittest

from helpers import REPO_ROOT, RepoCase

from claude_bestpractice import config, redact, secretformats, vouch

try:  # Python 3.11 and later
    from re import _constants as sre_constants
    from re import _parser as sre_parse
except ImportError:  # pragma: no cover - Python 3.9 and 3.10
    import sre_constants  # type: ignore[no-redef]
    import sre_parse  # type: ignore[no-redef]

# What a drawn character is picked from: printable ASCII but the quotes a test line wraps it in.
_UNIVERSE = [chr(code) for code in range(33, 127) if chr(code) not in "\"'`\\"]
_CATEGORIES = {
    sre_constants.CATEGORY_DIGIT: str.isdigit,
    sre_constants.CATEGORY_NOT_DIGIT: lambda char: not char.isdigit(),
    sre_constants.CATEGORY_WORD: lambda char: char.isalnum() or char == "_",
    sre_constants.CATEGORY_NOT_WORD: lambda char: not (char.isalnum() or char == "_"),
    sre_constants.CATEGORY_SPACE: lambda char: False,
    sre_constants.CATEGORY_NOT_SPACE: lambda char: True,
}


def drawn(pattern: str, pick: random.Random) -> str:
    """A string `pattern` matches, each free character drawn at random: what gitleaks'
    `secrets.NewSecret` makes of a rule's regex for its own tests."""
    return _draw(sre_parse.parse(pattern, re.ASCII), pick)


def _draw(items, pick: random.Random) -> str:
    return "".join(_draw_one(op, value, pick) for op, value in items)


def _draw_one(op, value, pick: random.Random) -> str:
    """One item of a parsed pattern drawn; an anchor or a look-around has nothing of its own."""
    draw = _DRAWS.get(op)
    return draw(value, pick) if draw else ""


def _repeat(value, pick: random.Random) -> str:
    low, high, body = value
    return "".join(_draw(body, pick) for _ in range(pick.randint(low, min(high, low + 8))))


_DRAWS = {
    sre_constants.LITERAL: lambda value, pick: chr(value),
    sre_constants.NOT_LITERAL: lambda value, pick: pick.choice([c for c in _UNIVERSE if c != chr(value)]),
    sre_constants.ANY: lambda value, pick: pick.choice(_UNIVERSE),
    sre_constants.IN: lambda value, pick: pick.choice([c for c in _UNIVERSE if _in(c, value)]),
    sre_constants.BRANCH: lambda value, pick: _draw(pick.choice(value[1]), pick),
    sre_constants.SUBPATTERN: lambda value, pick: _draw(value[-1], pick),
    sre_constants.MAX_REPEAT: _repeat,
    sre_constants.MIN_REPEAT: _repeat,
}


def _in(char: str, items) -> bool:
    negated = bool(items) and items[0][0] is sre_constants.NEGATE
    found = any(_member(char, op, value) for op, value in items[negated:])
    return found != negated


def _member(char: str, op, value) -> bool:
    if op is sre_constants.LITERAL:
        return char == chr(value)
    if op is sre_constants.RANGE:
        return value[0] <= ord(char) <= value[1]
    if op is sre_constants.CATEGORY:
        return _CATEGORIES[value](char)
    return False


def _sample(rule: tuple, pick: random.Random) -> tuple[str, str]:
    """(a line setting a value drawn from `rule`'s regex under its first keyword, the value ending
    the text as an end anchor may ask; the value)."""
    value = drawn(rule[2], pick)
    return f"{rule[1][0]} = {value}", value


def _a_key() -> str:
    """A GitHub token drawn from its rule's own regex."""
    rule = next(rule for rule in secretformats.RULES if rule[0] == "github-pat")
    return drawn(rule[2], random.Random(3))


class TestEachVendoredRuleFindsItsOwnFormat(unittest.TestCase):
    """Every rule taken from gitleaks finds a key drawn from its own regex, as gitleaks' own test
    values are drawn; what the drawing gives is a key of that vendor's shape."""

    def test_a_key_drawn_from_each_rule_is_refused_under_its_name(self):
        pick = random.Random(20261130)
        for rule in secretformats.RULES:
            with self.subTest(rule=rule[0]):
                line, value = _sample(rule, pick)
                self.assertIn(rule[0], redact.find(line), value)
                self.assertNotIn(value.strip(), redact.scrub(line))

    def test_the_formats_taken_are_tokens_and_none_reads_a_name(self):
        """gitleaks' keyword rules find a value by the name it is set under; none is taken."""
        taken = {rule[0] for rule in secretformats.RULES}
        self.assertNotIn("generic-api-key", taken)
        for rule in secretformats.RULES:
            with self.subTest(rule=rule[0]):
                self.assertNotIn(r"(?:=|>|:{1,3}=|\|\||:|=>|\?=|,)", rule[2])

    def test_a_placeholder_of_a_formats_shape_is_not_a_key(self):
        """gitleaks' own false positives: its entropy floor and allowlist hold here as there."""
        for value in ("ghp_" + "x" * 36, "gho_" + "x" * 36, "github_pat_" + "x" * 82,
                      "AKIA" + "IOSFODNN7" + "EXAMPLE", "sk_live_" + "x" * 24):
            with self.subTest(value=value):
                self.assertEqual([], redact.find(f'key = "{value}"\n'))

    def test_a_rule_runs_only_where_its_keyword_occurs(self):
        """As gitleaks prefilters: `airtable-personnal-access-token` is read where the text
        names Airtable, not on every `pat` followed by hex."""
        rule = next(rule for rule in secretformats.RULES if rule[0] == "airtable-personnal-access-token")
        value = drawn(rule[2], random.Random(1))
        self.assertEqual([], redact.find(f'token = "{value}"\n'))
        self.assertIn(rule[0], redact.find(f'airtable = "{value}"\n'))


class TestOrdinaryTextHoldsNoKnownFormat(unittest.TestCase):
    """Every file this repository tracks under plugin/, tools/ and tests/ is ordinary text to the
    scan: code, prose, regexes, fixtures. None of it is refused."""

    def test_no_tracked_file_reads_as_a_key(self):
        listed = subprocess.run(["git", "ls-files", "plugin", "tools", "tests"], cwd=str(REPO_ROOT),
                                capture_output=True, text=True, check=True).stdout.split()
        found = {}
        for relative in listed:
            try:
                text = (REPO_ROOT / relative).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            hits = redact.find(text, relative)
            if hits:
                found[relative] = hits
        self.maxDiff = None
        self.assertEqual({}, found)


class TestAPasswordInAURL(unittest.TestCase):
    """A password in a URL is one, except a development default (the same word as user and
    password on the machine itself) and a shell's reference to the variable that holds it."""

    AT = "@"

    def test_a_password_is_refused_and_scrubbed(self):
        line = "DATABASE_URL=postgres://app:" + "Zq8vLx2p" + self.AT + "db.internal:5432/app"
        self.assertEqual(["url-credentials"], redact.find(line))
        self.assertEqual("DATABASE_URL=postgres://[REDACTED]" + self.AT + "db.internal:5432/app",
                         redact.scrub(line))

    def test_a_development_default_and_a_reference_are_not(self):
        for line in ("postgres://app:app" + self.AT + "localhost:5432/app",
                     "postgres://postgres:postgres" + self.AT + "127.0.0.1/app",
                     "redis://:${REDIS_PASSWORD}" + self.AT + "redis:6379/0",
                     "postgres://app:$DB_PASSWORD" + self.AT + "db.internal/app"):
            with self.subTest(line=line):
                self.assertEqual([], redact.find(line))
                self.assertEqual(line, redact.scrub(line))


class TestANameIsNoLongerJudged(unittest.TestCase):
    """What the name rule and the fitted judge refused or let through by turns: a value set under
    a secret's name is no key here unless it has a key's format, and one that has is refused
    under any name."""

    def test_a_value_under_a_secrets_name_is_not_refused_for_its_name(self):
        for line in ('DB_PASSWORD="hunter2' + 'hunter2"\n', "API_TOKEN=Zr8Kq2" + "Wm5Np7Tx3Lv9Bc\n",
                     "token_type: " + "bearer_with_refresh\n", "password_mismatch: " + "Passwords do not match\n"):
            with self.subTest(line=line):
                self.assertEqual([], redact.find(line, "config/production.env"))

    def test_a_key_in_a_format_is_refused_under_any_name(self):
        value = _a_key()
        for line in (f"label = '{value}'\n", f"# {value}\n", f"x: {value}\n"):
            with self.subTest(line=line):
                self.assertEqual(["github-pat"], redact.find(line))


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
        self.assertNotIn("credential", self.written(scratch / "probe.env", "GITHUB_TOKEN=" + _a_key() + "\n"))

    def test_a_file_git_ignores_is_not_scanned(self):
        (self.repo / ".gitignore").write_text("local/\n", encoding="utf-8")
        self.assertNotIn("credential", self.written(self.repo / "local" / "keys.env", "GITHUB_TOKEN=" + _a_key() + "\n"))

    def test_a_file_a_commit_could_carry_is(self):
        self.assertIn("credential", self.written(self.repo / "app" / "settings.env", "GITHUB_TOKEN=" + _a_key() + "\n"))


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


class TestASecretsNameIsNoKey(unittest.TestCase):
    """Decision 0142, swept: each vendored rule's keyword written as the NAME a value is set under,
    in the shapes code, prose and config use, with a random value that has no vendor's format.
    None is a key: a rule finds its vendor's token, never a name (#436)."""

    def test_a_keyword_as_a_name_finds_nothing(self):
        pick = random.Random(436)
        alnum = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        found = {}
        for rule in secretformats.RULES:
            for keyword in rule[1]:
                name = re.sub(r"[^0-9A-Za-z]+", "_", keyword).strip("_") or "key"
                value = "".join(pick.choice(alnum) for _ in range(pick.randint(8, 24)))
                for text in (f'{name}_token = "{value}"\n', f"{name.upper()}_SECRET: `{value}`\n",
                             f"{name}: {value}\n"):
                    hits = redact.find(text)
                    if hits:
                        found[text] = hits
        self.assertEqual({}, found)


if __name__ == "__main__":
    unittest.main()
