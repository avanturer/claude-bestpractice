"""What a repository's `make ci` lacks arrives as cards (decisions 0122, 0143).

The founder's plan: semgrep and gitleaks, a test that a request with no credentials gets 401,
migration lint with expand/contract, up-down-up on a filled database and a verified dump, a build
with a smoke test of the start, e2e with mobile flows one at a time, and two or three screenshots.
The plugin does not write any of it into the repository: it files one ledger card per missing
piece, once, where what the piece guards is in the repository, and the sessions build them
under every gate they already meet.
"""

from __future__ import annotations

import os
import subprocess
import sys

from helpers import BIN, REPO_ROOT, RepoCase

from claude_bestpractice import plan, safetynet, store
from claude_bestpractice.gitctx import resolve

DAY = 86_400.0
T0 = 1_800_000_000.0

FASTAPI = '[project]\nname = "api"\ndependencies = ["fastapi>=0.110", "uvicorn"]\n'
EXPO = '{"name": "app", "dependencies": {"expo": "~51.0.0", "react-native": "0.74.1", "react-dom": "18.2.0"}}'
CI_WITH_GITLEAKS = (
    ".PHONY: ci lint secrets\n"
    "ci: lint\n"
    "\t$(MAKE) secrets\n"
    "lint:\n"
    "\truff check .\n"
    "secrets:\n"
    "\tgitleaks git --redact --exit-code 1\n"
    "unused:\n"
    "\tsemgrep scan --error\n"
)


class SafetyNetCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        # The suite switches the net off for every other fixture (helpers.py); these are about it.
        saved = os.environ.pop(safetynet.OFF_ENV, None)
        if saved is not None:
            self.addCleanup(os.environ.__setitem__, safetynet.OFF_ENV, saved)

    def proposed(self, at: float = T0) -> list[str]:
        return [piece.id for piece, _task in safetynet.propose(self.ctx(), now=at)]

    def cards(self) -> list[plan.Task]:
        return [task for task in plan.load_all(self.ctx()) if task.source == safetynet.SOURCE]


class TestAPieceTheCiRunsGetsNoCard(SafetyNetCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("pyproject.toml", FASTAPI)

    def test_gitleaks_in_a_recipe_ci_calls_is_present(self):
        self.write("Makefile", CI_WITH_GITLEAKS)
        ids = self.proposed()
        self.assertNotIn("gitleaks", ids)
        # Not reached from `ci`: a target nothing calls is not what the CI runs.
        self.assertIn("semgrep", ids)

    def test_a_workflow_counts_only_where_there_is_no_make_ci(self):
        self.write(".github/workflows/ci.yml", "jobs:\n  scan:\n    steps:\n      - run: semgrep ci\n")
        self.assertNotIn("semgrep", [row.piece.id for row in safetynet.survey(self.ctx())
                                     if row.applies and not row.present])
        # The founder asked for the net in `make ci`: a workflow beside it is not that.
        self.write("Makefile", "ci:\n\tpytest\n")
        self.assertIn("semgrep", self.proposed())

    def test_a_package_script_the_recipe_runs_counts(self):
        self.write("web/package.json", '{"scripts": {"lint": "eslint . && npm run scan", '
                                       '"scan": "semgrep scan --error", "e2e": "maestro test"}}')
        self.write("Makefile", "ci:\n\tcd web && npm run lint\n")
        ids = [row.piece.id for row in safetynet.survey(self.ctx()) if row.present]
        self.assertIn("semgrep", ids)
        self.assertNotIn("mobile-e2e", ids)

    def test_migrations_linted_and_rolled_back_are_present(self):
        self.write("backend/app/db/migrations/0001_init.sql", "create table items (id int);\n")
        self.write("Makefile", "ci:\n\tsquawk backend/app/db/migrations/*.sql\n"
                               "\talembic upgrade head && alembic downgrade -1 && alembic upgrade head\n")
        self.assertNotIn("migrations", self.proposed())


class TestAWebBackendIsAskedForItsUnauthenticatedTest(SafetyNetCase):
    def test_a_fastapi_repository_without_one_gets_the_card(self):
        self.write("pyproject.toml", FASTAPI)
        self.assertIn("unauthenticated-401", self.proposed())
        card = next(task for task in self.cards() if "401" in task.title)
        self.assertTrue(card.done_when and card.paths, "a card a session cannot claim as filed")

    def test_a_test_that_asserts_401_without_a_token_is_enough(self):
        self.write("pyproject.toml", FASTAPI)
        self.write("tests/test_auth.py", "def test_no_token(client):\n"
                                         "    assert client.get('/me').status_code == 401\n")
        self.assertNotIn("unauthenticated-401", self.proposed())


class TestOnlyWhatIsThere(SafetyNetCase):
    def test_a_repository_that_ships_nothing_gets_nothing(self):
        self.write("tools/report.py", "print(1)\n")
        self.assertEqual([], self.proposed())
        self.assertEqual([], self.cards())


class TestEachPieceIsCardedOnce(SafetyNetCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("pyproject.toml", FASTAPI)

    def test_a_second_start_adds_nothing(self):
        self.assertTrue(self.proposed())
        self.assertEqual([], self.proposed(at=T0 + 60))
        self.assertEqual([], self.proposed(at=T0 + 3 * DAY))

    def test_the_repository_is_looked_at_once_a_day(self):
        self.proposed()
        self.write("package.json", EXPO)
        self.assertEqual([], self.proposed(at=T0 + 3600), "looked again within the day")
        self.assertIn("mobile-e2e", self.proposed(at=T0 + DAY + 1))

    def test_a_withdrawn_card_is_not_added_again(self):
        first = self.proposed()
        plan.withdraw_filed(self.ctx(), safetynet.SOURCE, lambda _card: True)
        self.assertEqual([], self.cards(), "precondition: every card was withdrawn")
        self.assertEqual([], self.proposed(at=T0 + 2 * DAY))
        # Nor once the record of what was proposed is gone: the ledger still holds the cards.
        store.tier_b(self.ctx(), safetynet.FILE).unlink()
        self.assertEqual([], self.proposed(at=T0 + 4 * DAY))
        self.assertTrue(first)

    def test_a_finished_card_is_not_added_again(self):
        self.proposed()
        for task in self.cards():
            done = plan.plan_dir(self.ctx(), plan.DONE)
            done.mkdir(parents=True, exist_ok=True)
            task.path.rename(done / task.path.name)
        store.tier_b(self.ctx(), safetynet.FILE).unlink()
        self.assertEqual([], self.proposed(at=T0 + 2 * DAY))


class TestAMobileAppIsAskedForFlowsAndScreenshots(SafetyNetCase):
    def test_an_expo_repository_gets_e2e_and_screenshots(self):
        self.write("mobile/package.json", EXPO)
        ids = self.proposed()
        self.assertIn("mobile-e2e", ids)
        self.assertIn("screenshots", ids)
        self.assertNotIn("web-e2e", ids, "an Expo app's react-dom is not a website")
        self.assertNotIn("unauthenticated-401", ids)
        flows = next(task for task in self.cards() if "e2e" in task.title.lower())
        self.assertIn("one at a time", flows.body)


class TestWhatAppliesIsReadFromTheRepository(SafetyNetCase):
    def test_this_plugins_own_repository_ships_nothing_a_piece_guards(self):
        rows = safetynet.survey(resolve(REPO_ROOT))
        self.assertEqual(set(), {row.piece.id for row in rows if row.applies})

    def test_the_migration_card_names_expand_contract_and_the_dump(self):
        self.write("backend/app/db/migrations/0001_init.sql", "create table items (id int);\n")
        self.assertIn("migrations", self.proposed())
        card = next(task for task in self.cards() if "igration" in task.title)
        for asked in ("expand", "contract", "up", "down", "dump"):
            self.assertIn(asked, card.body.lower())

    def test_every_piece_files_under_its_own_name(self):
        names = [plan.slug(piece.title) for piece in safetynet.PIECES]
        self.assertEqual(len(names), len(set(names)))


class TestTheSessionStartSaysItOnce(SafetyNetCase):
    def start(self, session_id: str) -> str:
        env = {name: value for name, value in os.environ.items() if name != safetynet.OFF_ENV}
        self.run_hook("session-start", {"session_id": session_id, "hook_event_name": "SessionStart"},
                      env=env)
        # Kept for `claude-bp status`, never injected (card 0101).
        return self.housekeeping()

    def test_the_start_that_files_them_names_them_and_the_next_is_silent(self):
        self.write("pyproject.toml", FASTAPI)
        first = self.start("s1")
        self.assertIn("safety-net card", first)
        self.assertIn("gitleaks", first)
        self.assertNotIn("safety-net card", self.start("s2"))

    def test_the_command_lists_each_piece(self):
        self.write("pyproject.toml", FASTAPI)
        self.write("Makefile", CI_WITH_GITLEAKS)
        proc = subprocess.run([sys.executable, str(BIN / "claude-bp"), "safetynet"],
                              capture_output=True, text=True, cwd=str(self.repo), timeout=60)
        self.assertEqual(0, proc.returncode, proc.stderr)
        for piece in safetynet.PIECES:
            self.assertIn(piece.id, proc.stdout)
        gitleaks = next(line for line in proc.stdout.splitlines() if "gitleaks" in line)
        self.assertIn("present", gitleaks)
