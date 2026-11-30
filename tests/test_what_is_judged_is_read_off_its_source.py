"""What a rule judges is read off the structure of the thing it judges, never off examples of it.

Card 0048. Five rules each encoded examples: the stage probe looked for payment SDKs' names as
letters anywhere in a manifest's text; the upgrade adopted a TODO note by its name; database
isolation knew one key in one dotenv file; a new branch's type was guessed from words in the
task; a plugin-scoped agent was looked up by its last segment in the project's own agents. Each
is read now from its source: the manifest's grammar, the transcript's record of the Write that
made the file, the value of every dotenv entry the framework loads, the commits, and the
installed plugin's own directory.
"""

from __future__ import annotations

import json
import os
import random
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import REPO_ROOT, RepoCase, a_session_created, git

from claude_bestpractice import manifests, migrate, stage, subagents, worktree
from claude_bestpractice.gitctx import resolve

try:
    import tomllib
except ModuleNotFoundError:
    tomllib = None

try:
    from pip._vendor.packaging.requirements import InvalidRequirement, Requirement
except ImportError:
    Requirement = None

BACKSLASH = chr(92)


# --- 1. a dependency is a name its manifest lists ---------------------------------------------

class TestADependencyIsANameItsManifestLists(RepoCase):
    def probe(self, relpath: str, text: str) -> stage.StageSignals:
        path = self.write(relpath, text)
        try:
            return stage.probe(self.ctx())
        finally:
            path.unlink()

    def test_a_name_inside_another_or_in_prose_is_no_dependency(self):
        """The audit's input: `pinstripe-css`, "not paypal-related", was revenue for good."""
        self.write("package.json", json.dumps({
            "name": "pinstripe-css", "description": "not paypal-related",
            "dependencies": {"left-pad": "1"}}))
        self.write("requirements.txt", "paddlepaddle==2.6\n# stripe comes later\n")
        self.write("pyproject.toml", '[project]\nname = "x"\ndescription = "a stripe alternative"\n'
                                     'dependencies = ["requests"]\n')
        resolved, signals = stage.current(self.ctx())
        self.assertEqual(stage.PROTOTYPE, resolved)
        self.assertFalse(signals.has_payment_dep or signals.has_auth_dep or signals.has_error_tracking)

    def test_each_manifest_names_its_dependencies_by_its_own_grammar(self):
        for relpath, text in (
            ("package.json", '{"devDependencies": {"@stripe/stripe-js": "4"}}'),
            ("requirements-prod.txt", "Stripe[async] >= 5 ; python_version > '3.8'\n"),
            ("pyproject.toml", '[project]\ndependencies = [\n  "yookassa>=3",  # payments\n]\n'),
            ("pyproject.toml", '[tool.poetry.dependencies]\npython = "^3.9"\nstripe = "^5"\n'),
            ("go.mod", "module x\n\nrequire (\n\tgithub.com/stripe/stripe-go/v76 v76.0.0 // indirect\n)\n"),
            ("Gemfile", "source 'https://rubygems.org'\ngem 'stripe', '~> 10'\n"),
            ("Cargo.toml", '[dependencies]\npay = { package = "async-stripe", version = "0.3" }\n'),
        ):
            with self.subTest(relpath=relpath, text=text):
                signals = self.probe(f"backend/{relpath}", text)
                self.assertTrue(signals.has_payment_dep, signals.reasons)
                self.assertEqual(stage.REVENUE, stage.classify(signals))

    def test_a_reason_names_the_dependency_and_its_manifest(self):
        signals = self.probe("mobile/package.json", '{"dependencies": {"@sentry/react-native": "5"}}')
        self.assertIn("error tracking dependency @sentry/react-native in mobile/package.json",
                      signals.reasons)

    def test_a_key_or_a_comment_that_names_a_provider_is_none(self):
        for relpath, text in (
            ("pyproject.toml", '[tool.stripe]\nkey = "x"\n[project]\ndependencies = []\n'),
            ("go.mod", "module github.com/stripe-fan/site\n// require github.com/stripe/stripe-go\n"),
            ("Gemfile", "# gem 'stripe'\ngem 'rails'\n"),
            ("requirements.txt", "-r stripe.txt\nhttps://example.com/stripe-1.0.tar.gz\n"),
        ):
            with self.subTest(relpath=relpath):
                self.assertFalse(self.probe(relpath, text).has_payment_dep)


class TestTheSafetyNetReadsTheSameManifests(RepoCase):
    """`safetynet.shape` read a server framework as a word anywhere in a manifest's text."""

    def test_a_framework_is_a_dependency_not_a_word(self):
        from claude_bestpractice import safetynet

        self.write("requirements.txt", "requests  # a flask app used to live here\n")
        self.write("pyproject.toml", '[project]\ndescription = "not django"\ndependencies = []\n')
        self.assertFalse(safetynet.shape(self.repo).web_backend)
        self.write("api/go.mod", "module x\n\nrequire github.com/labstack/echo/v4 v4.11.0\n")
        self.assertTrue(safetynet.shape(self.repo).web_backend)


def _random_string(rng: random.Random) -> str:
    """A TOML string in one of its four spellings, escapes and line-ending backslashes included."""
    word = rng.choice(["stripe>=1", "a b", "x#y", "q'uote", 'd"q', f"back{BACKSLASH}slash", "é", ""])
    escaped = word.replace(BACKSLASH, BACKSLASH * 2).replace('"', BACKSLASH + '"')
    kind = rng.randrange(4)
    if kind == 0 and "'" not in word:
        return f"'{word}'"
    if kind == 1:
        return f"'''{rng.choice(['', chr(10)])}{word}{chr(10)}{word}'''"
    if kind == 2:
        return (f'"""{rng.choice(["", chr(10)])}{escaped}{BACKSLASH}{chr(10)}   {escaped}'
                f'{BACKSLASH}u00e9"""')
    return '"' + escaped.replace("é", BACKSLASH + "u00E9") + '"'


def _random_value(rng: random.Random, depth: int = 0) -> str:
    kind = rng.randrange(5 if depth < 2 else 2)
    if kind == 0:
        return _random_string(rng)
    if kind == 1:
        return rng.choice(["1", "-2.5e3", "true", "false", "1979-05-27", "1979-05-27 07:32:00Z",
                           "0x1F", "inf", "1_000", _random_string(rng)])
    if kind in (2, 3):
        sep = rng.choice([", ", ",\n  ", " ,  # note\n  "])
        items = sep.join(_random_value(rng, depth + 1) for _ in range(rng.randrange(4)))
        return f"[{rng.choice(['', chr(10)])}{items}{rng.choice(['', ',', ', '])}]"
    keys = sorted({_random_key(rng) for _ in range(rng.randrange(3))})
    return "{" + ", ".join(f"{key} = {_random_value(rng, depth + 1)}" for key in keys) + "}"


def _random_key(rng: random.Random) -> str:
    return rng.choice(["name", "dependencies", '"quoted key"', "'lit'", "a-b_c", "v2"])


def _random_toml(rng: random.Random) -> str:
    """A TOML document of the shapes manifests use, written in the spellings TOML allows."""
    lines = []
    for table in rng.sample(["project", "tool.poetry.dependencies", "tool.x", '"q".t', "dependencies"],
                            k=rng.randrange(1, 4)):
        lines.append(rng.choice([f"[{table}]", f"[ {table} ]  # table"]))
        for key in sorted({_random_key(rng) for _ in range(rng.randrange(1, 5))}):
            lines.append(f"{key}{rng.choice(['=', ' = ', '  =  '])}{_random_value(rng)}"
                         f"{rng.choice(['', '  # trailing', ''])}")
        lines.append(rng.choice(["", "# a comment", "   "]))
    return "\n".join(lines) + "\n"


def _leaves(doc, path=()):
    """Every string in a document by where it is, and the type of every other value."""
    if isinstance(doc, dict):
        for key, item in doc.items():
            yield from _leaves(item, (*path, key))
    elif isinstance(doc, list):
        for index, item in enumerate(doc):
            yield from _leaves(item, (*path, index))
    else:
        yield path, doc if isinstance(doc, str) else None


@unittest.skipIf(tomllib is None, "the reference reader is tomllib, from Python 3.11")
class TestTheReaderForOldPythonsReadsWhatTomllibReads(unittest.TestCase):
    """Below 3.11 there is no `tomllib`, and a manifest is read by `manifests._Toml`. It is held
    here to `tomllib` on generated documents; every TOML file on the machine this was written
    on (1,091 of them) read the same both ways."""

    def test_seeded_documents_read_the_same_both_ways(self):
        rng = random.Random(48)
        compared = 0
        for _ in range(600):
            text = _random_toml(rng)
            try:
                want = tomllib.loads(text)
            except tomllib.TOMLDecodeError:
                continue
            compared += 1
            got = dict(_leaves(manifests._Toml(text).document()))
            for path, leaf in dict(_leaves(want)).items():
                self.assertIn(path, got, text)
                self.assertEqual(leaf, got[path] if leaf is not None else None, f"{path} of\n{text}")
            self.assertEqual(len(dict(_leaves(want))), len(got), text)
        self.assertGreater(compared, 300)


@unittest.skipIf(Requirement is None, "no packaging to hold the name to")
class TestARequirementsNameIsThePep508Name(unittest.TestCase):
    def test_seeded_requirements_name_what_packaging_names(self):
        rng = random.Random(508)
        compared = 0
        for _ in range(2000):
            name = rng.choice(["stripe", "Stripe_SDK", "a", "zope.interface", "x-1.y_2", "A9"])
            line = name + rng.choice(["", " ", "  "]) + rng.choice([
                "", "[async]", "[a, b] ", ">=1.0", " == 2.*", "~=1.4,<2", "(>=1)", "!=3",
                " @ https://example.com/x.whl", "; python_version < '3.9'",
                ">=1 ; sys_platform == 'win32'"])
            try:
                expected = Requirement(line).name
            except InvalidRequirement:
                continue
            compared += 1
            self.assertEqual(expected, manifests.requirement_name(line), line)
        self.assertGreater(compared, 1000)


class TestAStageOnlyLettersRaisedIsLetGo(RepoCase):
    """The ratchet never lowers, so a stage the old reading reached on letters inside a name stood
    for good. The upgrade takes back only a marker today's tree explains that way and no other."""

    def test_a_marker_the_old_reading_alone_explains_is_taken_back(self):
        self.write("package.json", '{"name": "pinstripe-css", "description": "not paypal-related"}')
        stage._record(self.ctx(), stage.REVENUE, stage.StageSignals())

        said = migrate._let_go_of_a_stage_letters_in_a_name_raised(self.ctx())

        self.assertIn("revenue", said)
        self.assertEqual(stage.PROTOTYPE, stage.current(self.ctx())[0])

    def test_a_marker_nothing_in_the_tree_explains_is_held(self):
        """A real SDK, since removed: the case the ratchet exists for."""
        stage._record(self.ctx(), stage.REVENUE, stage.StageSignals())
        self.assertEqual("", migrate._let_go_of_a_stage_letters_in_a_name_raised(self.ctx()))
        self.assertEqual(stage.REVENUE, stage.current(self.ctx())[0])

    def test_a_marker_the_tree_still_reaches_is_held(self):
        self.write("package.json", '{"dependencies": {"stripe": "14"}}')
        stage._record(self.ctx(), stage.REVENUE, stage.StageSignals())
        self.assertEqual("", migrate._let_go_of_a_stage_letters_in_a_name_raised(self.ctx()))
        self.assertEqual(stage.REVENUE, stage.current(self.ctx())[0])


# --- 2. a scratch note is a session's by the record of the Write that made it -----------------

class TestANoteIsASessionsByTheWriteThatMadeIt(RepoCase):
    LIST = "# Launch checklist\n\n- [ ] domain\n- [ ] billing\n- [ ] privacy policy\n"

    def test_a_hand_kept_note_of_that_name_is_left_alone_and_reported(self):
        """The audit's input: a committed `docs/TODO-launch-checklist.md` the founder keeps."""
        note = self.write("docs/TODO-launch-checklist.md", self.LIST)
        self.commit("the launch checklist")

        self.assertEqual([], migrate.parked_by_hand(self.ctx()))
        migrate.repair(self.ctx())

        self.assertEqual(self.LIST, note.read_text(encoding="utf-8"))
        self.assertIn(note, migrate.registries(self.ctx()))

    def test_a_note_a_session_created_is_adopted(self):
        note = self.write("notes/TODO-importer.md", "# Fix the importer\n\nempty prices\n")
        a_session_created(self.repo, note)

        self.assertEqual([note], migrate.parked_by_hand(self.ctx()))
        migrate.repair(self.ctx())
        self.assertIn(migrate.POINTER, note.read_text(encoding="utf-8"))

    def test_one_created_in_another_tree_of_this_repository_is_the_sessions_too(self):
        note = self.write("notes/TODO-importer.md", "# Fix the importer\n")
        a_session_created(self.repo, worktree.home_of(self.ctx()) / "fix-importer" / "notes" / "TODO-importer.md")
        self.assertEqual([note], migrate.parked_by_hand(self.ctx()))

    def test_a_note_a_session_only_updated_is_not_its(self):
        note = self.write("TODO-launch.md", self.LIST)
        a_session_created(self.repo, note, kind="update")
        self.assertEqual([], migrate.parked_by_hand(self.ctx()))

    def test_a_name_a_commit_held_before_the_session_created_it_is_not_its(self):
        note = self.write("TODO-launch.md", self.LIST)
        self.commit("kept by hand")
        a_session_created(self.repo, note, moment=time.time() + 3600)
        self.assertEqual([], migrate.parked_by_hand(self.ctx()))


# --- 3. a database is found by its value, in every dotenv file the framework loads ------------

class TestADatabaseIsFoundByItsValue(RepoCase):
    SHOP = "postgres://localhost:5432/shop"

    def test_any_key_holding_a_postgres_url_names_the_database(self):
        self.write(".env", f"APP=1\nPOSTGRES_URL={self.SHOP}\n")
        self.assertEqual(self.SHOP, worktree.database_of(self.repo))

    def test_every_dotenv_file_the_framework_loads_is_read_and_the_nearer_wins(self):
        self.write(".env.local", f"DATABASE_URL={self.SHOP}\n")
        self.assertEqual(self.SHOP, worktree.database_of(self.repo))
        self.write(".env", "DATABASE_URL=postgres://localhost/base\n")
        self.write(".env.development.local", "DATABASE_URL='postgresql://localhost/dev_local'\n")
        self.assertEqual("postgresql://localhost/dev_local", worktree.database_of(self.repo))

    def test_a_tree_sharing_one_under_another_key_is_told(self):
        other = self.add_worktree("sibling")
        for tree in (self.repo, other):
            (tree / ".env").write_text(f"POSTGRES_URL={self.SHOP}\n", encoding="utf-8")
        self.assertIn("shop", worktree.unisolated_database_line(resolve(other)))

    def test_a_tree_it_makes_gets_its_own_name_under_the_project_s_own_keys(self):
        self.write(".env", f"POSTGRES_URL={self.SHOP}\n"
                           "DIRECT_URL=postgres://localhost:6543/shop?sslmode=require\nKEY=1\n")
        tree = worktree.provision(self.ctx(), "build the importer", "s1")
        body = (tree / ".env").read_text(encoding="utf-8")
        name = worktree.record_for(self.ctx(), tree)[1]["database"]

        self.assertIn(f"POSTGRES_URL=postgres://localhost:5432/{name}\n", body)
        self.assertIn(f"DIRECT_URL=postgres://localhost:6543/{name}?sslmode=require\n", body)
        self.assertIn("KEY=1", body)
        self.assertNotIn("DATABASE_URL", body)

    def test_a_url_in_the_checkout_s_local_file_is_renamed_in_the_tree(self):
        self.write(".env.local", f"DATABASE_URL={self.SHOP}\n")
        tree = worktree.provision(self.ctx(), "build the importer", "s1")
        name = worktree.record_for(self.ctx(), tree)[1]["database"]
        self.assertEqual(f"postgres://localhost:5432/{name}", worktree.database_of(tree))

    def test_a_url_the_plugin_did_not_derive_is_said_not_isolated(self):
        self.write(".env", f"DATABASE_URL={self.SHOP}\n")
        tree = worktree.provision(self.ctx(), "build the importer", "s1")
        (tree / ".env.local").write_text("ANALYTICS_DB=postgres://localhost:5432/elsewhere\n",
                                         encoding="utf-8")
        said = worktree.unisolated_database_line(resolve(tree))
        self.assertIn("elsewhere", said)
        self.assertIn("not isolated", said)


# --- 4. a branch's type is its commits' -------------------------------------------------------

class TestABranchIsNamedForTheWorkNotAGuessedType(RepoCase):
    def test_the_audit_s_instruction_is_no_fix(self):
        """"Add tests for the bug report form" was `fix/`: "bug" was the word it saw."""
        for number, task in enumerate(("Add tests for the bug report form", "почини парсер", "")):
            with self.subTest(task=task):
                tree = worktree.provision(self.ctx(), task, f"s{number}")
                branch = git(["rev-parse", "--abbrev-ref", "HEAD"], tree)
                self.assertTrue(branch.startswith(f"{worktree.BRANCH_PREFIX}/"), branch)

    def test_nothing_guesses_a_type_from_words(self):
        self.assertFalse(hasattr(worktree, "branch_type"))


# --- 5. a plugin's agent is the plugin's ------------------------------------------------------

class TestAPluginsAgentIsResolvedThroughThePlugin(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.home = self.tmp / "home"
        self.write(".claude/agents/reviewer.md", "---\nname: reviewer\nmodel: haiku\n---\nmine\n")

    def install(self, plugin: str, model: str, **entry) -> Path:
        root = self.tmp / "cache" / plugin / model
        (root / "agents").mkdir(parents=True)
        (root / "agents" / "reviewer.md").write_text(
            f"---\nname: reviewer\nmodel: {model}\ntools: Read, Grep\n---\ntheirs\n", encoding="utf-8")
        listing = self.home / ".claude" / "plugins" / "installed_plugins.json"
        listing.parent.mkdir(parents=True, exist_ok=True)
        data = json.loads(listing.read_text(encoding="utf-8")) if listing.exists() else {
            "version": 2, "plugins": {}}
        data["plugins"].setdefault(f"{plugin}@market", []).append(
            {"scope": "user", "installPath": str(root), "version": "1.0.0", **entry})
        listing.write_text(json.dumps(data), encoding="utf-8")
        return root

    def test_the_prefix_names_the_plugin_whose_agent_it_is(self):
        """The audit's input: `someplugin:reviewer` read the project's own reviewer."""
        self.install("someplugin", "opus")
        self.assertEqual("opus", subagents.pinned_tier(self.ctx(), "someplugin:reviewer", self.home))
        self.assertFalse(subagents.writes(self.ctx(), "someplugin:reviewer", self.home))
        self.assertEqual("haiku", subagents.pinned_tier(self.ctx(), "reviewer", self.home))

    def test_a_plugin_not_installed_defines_nothing(self):
        self.assertEqual("", subagents.pinned_tier(self.ctx(), "someplugin:reviewer", self.home))
        self.assertTrue(subagents.writes(self.ctx(), "someplugin:reviewer", self.home))

    def test_an_install_for_another_project_is_not_this_ones(self):
        self.install("someplugin", "opus", scope="project", projectPath=str(self.tmp / "elsewhere"))
        self.assertEqual("", subagents.pinned_tier(self.ctx(), "someplugin:reviewer", self.home))
        self.install("someplugin", "sonnet", scope="local", projectPath=str(self.repo))
        self.assertEqual("sonnet", subagents.pinned_tier(self.ctx(), "someplugin:reviewer", self.home))

    def test_the_running_plugin_is_found_by_its_own_name(self):
        with mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_ROOT": str(REPO_ROOT / "plugin")}):
            self.assertEqual("opus", subagents.pinned_tier(self.ctx(), "bestpractice:planner", self.home))
            self.assertEqual("", subagents.pinned_tier(self.ctx(), "planner", self.home),
                             "a bare name read the plugin's agents")

    def test_a_built_in_is_a_bare_name_only(self):
        self.assertTrue(subagents.searches("Explore"))
        self.assertFalse(subagents.searches("someplugin:explore"))
        self.assertFalse(subagents.searches("Plan"))
        self.assertTrue(subagents.writes(self.ctx(), "someplugin:explore", self.home))
        self.assertFalse(subagents.writes(self.ctx(), "Plan", self.home))


if __name__ == "__main__":
    unittest.main()
