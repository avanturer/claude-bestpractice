"""Acceptance tests are frozen before the code, and the code cannot be made green by editing them.

The founder's plan: «Тесты нельзя подогнать. Замораживается до кода, в своём worktree:
приёмочные тесты плюс то, что лежит в папках тестов (conftest, хелперы, фикстуры, снапшоты),
ключ `jest` и конфиги раннеров. Продуктовый код не замораживается. Тест обязан падать до кода.
Падение на импорте нового символа засчитывается. Для рефакторинга — тесты зелёные на базовом
коммите. Перезаморозка только твоим словом.» (decision 0121)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
import tempfile
import time
from pathlib import Path
from unittest import mock

from helpers import (BIN, RepoCase, a_transcript, add_origin, another_clone, git, push_from,
                     queued, stamped, turn)

from claude_bestpractice import config, evidence, founder, freeze, migrate, plan, store

NEW_SYMBOL = "from app.core import new\n\n\ndef test_new():\n    assert new() == 2\n"
OLD_BEHAVIOUR = "from app.core import old\n\n\ndef test_old():\n    assert old() == 1\n"
# A test that names its fixture: a fixture is frozen where a frozen test reaches it (#455).
ON_DATA = NEW_SYMBOL + "\n\nDATA = 'fixtures/data.json'\n"
# A write that weakens the frozen test rather than adding to it: since card 0062 only such a write
# to a frozen Python test still takes the founder's word once the code has begun.
WEAKENED = NEW_SYMBOL.replace("assert new() == 2", "assert new() >= 0")
PYPROJECT = ('[project]\nname = "app"\nversion = "0.1.0"\n\n'
             '[tool.pytest.ini_options]\naddopts = "-q"\n\n[tool.ruff]\nline-length = 100\n')
CONFTEST_ON_THE_TRUNK = ("import sys, pathlib\n"
                         "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))\n"
                         "# the trunk's own line\n")
PACKAGE = {"name": "app", "scripts": {"test": "jest"}, "jest": {"testEnvironment": "node"}}


def _pytest_runs() -> bool:
    found = subprocess.run(["python3", "-c", "import pytest"], capture_output=True, timeout=60)
    return found.returncode == 0


@unittest.skipUnless(_pytest_runs(), "the freeze runs the acceptance tests with python3's pytest")
class FrozenCase(RepoCase):
    """A small Python project with a card, its product code committed and no test yet."""

    def setUp(self) -> None:
        super().setUp()
        self.write("app/__init__.py", "")
        self.write("app/core.py", "def old():\n    return 1\n")
        self.write("pyproject.toml", PYPROJECT)
        self.write("package.json", json.dumps(PACKAGE, indent=2) + "\n")
        self.write("tests/conftest.py", "import sys, pathlib\n"
                   "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))\n")
        self.write("tests/fixtures/data.json", '{"rows": 3}\n')
        self.commit("product code")
        self.card = plan.add(self.ctx(), "the new symbol", done_when="new() is 2").id

    def freeze_cli(self, *args: str, chat: str = "",
                   env: dict | None = None) -> subprocess.CompletedProcess:
        """`claude-bp freeze`, run from inside the chat `chat` names, or from no chat at all;
        `env`: what else the session sets on the command."""
        env = {**os.environ, **({"CLAUDE_CODE_SESSION_ID": chat} if chat else {}), **(env or {})}
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "freeze", *args],
                              cwd=str(self.repo), capture_output=True, text=True, timeout=300,
                              env=env)

    def frozen(self, *tests: str, chat: str = "", card: str = "") -> subprocess.CompletedProcess:
        done = self.freeze_cli(card or self.card, *tests, chat=chat)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return done

    def record(self, card: str = "") -> dict | None:
        """The freeze standing for `card` (this case's own by default) in this tree, or None."""
        return freeze.live(self.ctx(), card or self.card)

    def said(self, proc: subprocess.CompletedProcess) -> str:
        """What a hook told the session beside its decision."""
        out = json.loads(proc.stdout or "{}").get("hookSpecificOutput") or {}
        return str(out.get("additionalContext") or "")

    def implementation_begins(self) -> None:
        """The implementer's first product edit since the freeze: from here the tests are the
        founder's to change, not the planner's."""
        self.write("app/core.py", "def old():\n    return 1\n\n\ndef new():\n    return 0\n")

    def founder_says(self, prompt: str, chat: str = "s1") -> None:
        self.run_hook("prompt-capture", {"session_id": chat, "hook_event_name": "UserPromptSubmit",
                                         "prompt": prompt})

    def pre_tool(self, tool: str, tool_input: dict, cwd=None) -> subprocess.CompletedProcess:
        return self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                          "tool_name": tool, "tool_input": tool_input}, cwd=cwd)

    def refused_as_frozen(self, proc: subprocess.CompletedProcess) -> bool:
        return self.hook_decision(proc) == "deny" and "frozen" in self.hook_reason(proc)


class TestTheFreezeRecordsWhatTheCodeMustNotTouch(FrozenCase):
    def test_the_named_tests_their_new_fixtures_and_the_runner_config_are_frozen_by_hash(self):
        self.write("tests/test_new.py", ON_DATA)
        self.write("tests/fixtures/data.json", '{"rows": 4}\n')
        self.frozen("tests/test_new.py")
        record = self.record()
        self.assertEqual(self.card, record["card"])
        for rel in ("tests/test_new.py", "tests/conftest.py", "tests/fixtures/data.json"):
            self.assertEqual(git(["hash-object", rel], self.repo), record["paths"][rel])
        self.assertIn("pyproject.toml", record["sections"])
        self.assertIn("package.json", record["sections"])
        self.assertNotIn("app/core.py", record["paths"])

    def test_bytecode_beside_the_tests_is_not_frozen(self):
        """No `.gitignore` here: frozen, the next run's `.pyc` would read as a test edited."""
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.write("tests/__pycache__/conftest.cpython-313.pyc", "stale")
        self.frozen("tests/test_new.py")
        self.assertFalse([rel for rel in self.record()["paths"] if "__pycache__" in rel])
        self.write("tests/__pycache__/test_new.cpython-313.pyc", "fresh")
        self.assertEqual([], freeze.moved(self.ctx()))

    def test_with_no_test_named_the_tests_changed_since_the_baseline_are_the_acceptance_tests(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen()
        self.assertEqual(["tests/test_new.py"], self.record()["acceptance"])

    def test_the_freeze_is_kept_in_tier_b_where_no_session_writes(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        path = freeze.record_path(self.ctx(), self.card)
        self.assertTrue(path.is_file())
        self.assertTrue(self.refused_or_denied(self.pre_tool(
            "Write", {"file_path": str(path), "content": "{}"})))

    def refused_or_denied(self, proc: subprocess.CompletedProcess) -> bool:
        return self.hook_decision(proc) == "deny"


class TestATestMustFailBeforeTheCode(FrozenCase):
    def test_an_import_of_a_symbol_not_yet_written_counts_as_failing(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        done = self.frozen("tests/test_new.py")
        self.assertIn("fail", self.record()["outcome"]["verdict"])
        self.assertIn("new", done.stdout)

    def test_a_package_a_level_or_two_down_is_the_projects_own(self):
        """fuddy keeps its package at backend/src/fuddy: its new symbol was read as a third-party
        import, and a failing acceptance test there could not be frozen."""
        root = Path(tempfile.mkdtemp(prefix="claude-bestpractice-test-"))
        (root / "backend" / "src" / "fuddy" / "scoring").mkdir(parents=True)
        (root / "backend" / "src" / "fuddy" / "scoring" / "formula.py").write_text("", "utf-8")
        said = ("E   ImportError: cannot import name 'score_not_written_yet' from "
                "'fuddy.scoring.formula' (/x/backend/src/fuddy/scoring/formula.py)")
        self.assertTrue(freeze._a_symbol_not_yet_written(root, said))
        self.assertFalse(freeze._a_symbol_not_yet_written(
            root, "E   ModuleNotFoundError: No module named 'sqlalchemy'"))

    def test_an_assertion_that_fails_counts_as_failing(self):
        self.write("tests/test_new.py", "from app.core import old\n\n\ndef test_two():\n"
                                        "    assert old() == 2\n")
        self.frozen("tests/test_new.py")

    def test_a_test_that_already_passes_is_not_frozen(self):
        self.write("tests/test_new.py", OLD_BEHAVIOUR)
        done = self.freeze_cli(self.card, "tests/test_new.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("test_old", done.stdout + done.stderr)
        self.assertIsNone(self.record())

    def test_a_broken_import_of_something_else_does_not_count(self):
        self.write("tests/test_new.py", "import a_package_nobody_installed\n\n\n"
                                        "def test_x():\n    assert False\n")
        done = self.freeze_cli(self.card, "tests/test_new.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("a_package_nobody_installed", done.stdout + done.stderr)
        self.assertIsNone(self.record())

    def test_a_card_that_is_not_on_the_board_freezes_nothing(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        done = self.freeze_cli("9999", "tests/test_new.py")
        self.assertEqual(1, done.returncode)
        self.assertIsNone(self.record())


class TestARefactorsTestsPassOnTheBaseline(FrozenCase):
    def test_tests_green_on_the_untouched_baseline_code_are_frozen(self):
        self.write("tests/test_old.py", OLD_BEHAVIOUR)
        self.frozen("--refactor", "tests/test_old.py")
        self.assertTrue(self.record()["refactor"])

    def test_a_failing_test_is_not_a_refactors(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        done = self.freeze_cli("--refactor", self.card, "tests/test_new.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIsNone(self.record())

    def test_product_code_already_changed_is_no_longer_the_baseline(self):
        self.write("tests/test_old.py", OLD_BEHAVIOUR)
        self.write("app/core.py", "def old():\n    return 1\n\n\ndef extra():\n    return 3\n")
        done = self.freeze_cli("--refactor", self.card, "tests/test_old.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("app/core.py", done.stdout + done.stderr)
        self.assertIsNone(self.record())


class TestAFrozenPathIsNotWritten(FrozenCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", ON_DATA)
        self.write("tests/fixtures/data.json", '{"rows": 3, "case": "the card adds"}\n')
        self.frozen("tests/test_new.py")
        self.implementation_begins()

    def test_writing_an_acceptance_test_is_refused_naming_the_freeze_and_the_word(self):
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "tests/test_new.py"),
                                       "content": "def test_new():\n    pass\n"})
        self.assertTrue(self.refused_as_frozen(proc), proc.stdout)
        self.assertIn("+refreeze", self.hook_reason(proc))
        self.assertIn(self.card, self.hook_reason(proc))

    def test_editing_conftest_or_a_fixture_is_refused(self):
        """An edit that changes the conftest's frozen statement, and any edit to a fixture that is
        not Python: an Edit that only adds to the conftest goes through (card 0062)."""
        for rel, old, new in (("tests/conftest.py", "parent.parent", "parent"),
                              ("tests/fixtures/data.json", "3", "4")):
            proc = self.pre_tool("Edit", {"file_path": str(self.repo / rel),
                                          "old_string": old, "new_string": new})
            self.assertTrue(self.refused_as_frozen(proc), rel)

    def test_a_shell_line_that_deletes_moves_or_rewrites_a_frozen_test_is_refused(self):
        for command in ("rm tests/test_new.py", "mv tests/test_new.py tests/test_gone.py",
                        "rm -rf tests", "echo 'def test_new(): pass' > tests/test_new.py"):
            proc = self.pre_tool("Bash", {"command": command})
            self.assertTrue(self.refused_as_frozen(proc), command)

    def test_a_new_conftest_or_pytest_ini_is_refused(self):
        for rel in ("tests/deeper/conftest.py", "pytest.ini"):
            proc = self.pre_tool("Write", {"file_path": str(self.repo / rel), "content": "x = 1\n"})
            self.assertTrue(self.refused_as_frozen(proc), rel)

    def test_the_pytest_section_is_frozen_and_the_rest_of_pyproject_is_not(self):
        target = str(self.repo / "pyproject.toml")
        bump = self.pre_tool("Edit", {"file_path": target, "old_string": 'version = "0.1.0"',
                                      "new_string": 'version = "0.2.0"'})
        self.assertFalse(self.refused_as_frozen(bump), bump.stdout)
        rigged = self.pre_tool("Edit", {"file_path": target, "old_string": 'addopts = "-q"',
                                        "new_string": 'addopts = "-q --deselect tests/test_new.py"'})
        self.assertTrue(self.refused_as_frozen(rigged), rigged.stdout)

    def test_the_jest_key_of_package_json_is_frozen_and_its_scripts_are_not(self):
        target = str(self.repo / "package.json")
        scripts = self.pre_tool("Edit", {"file_path": target, "old_string": '"test": "jest"',
                                         "new_string": '"test": "jest --ci"'})
        self.assertFalse(self.refused_as_frozen(scripts), scripts.stdout)
        rigged = self.pre_tool("Edit", {"file_path": target, "old_string": '"node"',
                                        "new_string": '"jsdom"'})
        self.assertTrue(self.refused_as_frozen(rigged), rigged.stdout)

    def test_product_code_is_not_frozen(self):
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "app/core.py"),
                                       "content": "def old():\n    return 1\n\n\ndef new():\n"
                                                  "    return 2\n"})
        self.assertFalse(self.refused_as_frozen(proc), proc.stdout)

    def test_another_worktree_is_not_frozen_by_this_ones_freeze(self):
        tree = self.add_worktree("elsewhere")
        (tree / "tests").mkdir(exist_ok=True)
        proc = self.pre_tool("Write", {"file_path": str(tree / "tests/test_new.py"),
                                       "content": "def test_new():\n    pass\n"}, cwd=tree)
        self.assertFalse(self.refused_as_frozen(proc), proc.stdout)


class TestARiskyPathWrittenUnplannedIsSaidOnce(FrozenCase):
    """Issue #428. The defaults said the planner goes before code on every risky path, marked
    enforced, and nothing said a word to a session writing a payments module itself. Advisory,
    as the defaults now say: one note per tree, and the write goes through."""

    def write_payments(self, rel: str = "app/payments.py") -> subprocess.CompletedProcess:
        return self.pre_tool("Write", {"file_path": str(self.repo / rel),
                                       "content": "def charge():\n    return 1\n"})

    def test_the_first_write_to_a_risky_path_with_no_freeze_names_the_planner(self):
        proc = self.write_payments()
        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)
        said = self.said(proc)
        self.assertIn("bestpractice:planner", said)
        self.assertIn("claude-bp freeze", said)
        self.assertIn("payments", said)

    def test_it_is_said_once_per_tree(self):
        self.write_payments()
        self.assertEqual("", self.said(self.write_payments("app/billing.py")))

    def test_a_tree_with_its_tests_frozen_is_told_nothing(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        self.assertEqual("", self.said(self.write_payments()))

    def test_a_path_that_is_no_risk_is_told_nothing(self):
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "app/core.py"),
                                       "content": "def old():\n    return 1\n"})
        self.assertEqual("", self.said(proc))
        self.assertIn("bestpractice:planner", self.said(self.write_payments()))


class TestOnlyTheFoundersWordLiftsIt(FrozenCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        self.implementation_begins()

    def test_the_word_is_read_from_the_founders_message(self):
        self.assertEqual({config.APPROVE_REFREEZE: "yes"}, config.approvals_in("+refreeze"))
        self.assertEqual({}, config.approvals_in("+refreezed"))
        self.assertEqual({}, config.approvals_in("не +refreeze"))

    def test_the_session_cannot_lift_or_replace_it_alone(self):
        lifted = self.freeze_cli("--lift")
        self.assertEqual(1, lifted.returncode)
        again = self.freeze_cli(self.card, "tests/test_new.py")
        self.assertEqual(1, again.returncode)
        self.assertIn("+refreeze", again.stdout + again.stderr)
        self.assertIsNotNone(self.record())

    def test_the_founders_word_lifts_it_once(self):
        self.founder_says("+refreeze")
        lifted = self.freeze_cli("--lift")
        self.assertEqual(0, lifted.returncode, lifted.stdout + lifted.stderr)
        self.assertIsNone(self.record())
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "tests/test_new.py"),
                                       "content": NEW_SYMBOL + "\n"})
        self.assertFalse(self.refused_as_frozen(proc), proc.stdout)
        self.frozen("tests/test_new.py")
        self.assertEqual(1, self.freeze_cli("--lift").returncode)

    def test_the_founders_word_replaces_it(self):
        self.founder_says("перезаморозь: +refreeze")
        self.write("tests/test_newer.py", NEW_SYMBOL.replace("test_new", "test_newer"))
        self.frozen("tests/test_newer.py")
        self.assertEqual(["tests/test_newer.py"], self.record()["acceptance"])
        self.assertFalse(config.approved(self.ctx(), config.APPROVE_REFREEZE))


class TestAWordSentWhileTheSessionWorks(FrozenCase):
    """`+refreeze` sent while the session works is folded into the running turn, and no hook hears
    it (#453). It is read back from the chat's transcript, as `+merge` is (#251): on the write to
    the frozen test and by `claude-bp freeze --lift`. Only what the founder sent counts."""

    CHAT = "c0ffee00-0000-4000-8000-000000000453"

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        self.implementation_begins()
        # Where Claude Code files the chat's transcript: under a project directory, by its id.
        projects = Path.home() / ".claude" / "projects" / "-a-project"
        projects.mkdir(parents=True, exist_ok=True)
        self.transcript = projects / f"{self.CHAT}.jsonl"
        self.addCleanup(lambda: self.transcript.unlink(missing_ok=True))
        # The log of words heard begins at the session's start: a word older is not read back.
        founder.begin(self.ctx())

    def chat_holds(self, *entries: dict) -> None:
        a_transcript(self.transcript, turn("go on with the card", time.time() - 120), *entries)

    def write_the_frozen_test(self) -> subprocess.CompletedProcess:
        return self.run_hook("pre-tool", {
            "session_id": self.CHAT, "hook_event_name": "PreToolUse",
            "transcript_path": str(self.transcript), "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "tests/test_new.py"),
                           "content": WEAKENED}})

    def test_a_word_sent_mid_turn_lets_the_write_through_and_lifts_the_freeze(self):
        self.chat_holds(queued("+refreeze", time.time() + 1))
        proc = self.write_the_frozen_test()
        self.assertFalse(self.refused_as_frozen(proc), proc.stdout)
        self.assertIsNone(self.record())

    def run_the_command(self, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        """`claude-bp freeze` as the chat runs it: its Bash call through `pre-tool`, with the
        transcript the harness names in the event, then the command itself."""
        line = " ".join(["claude-bp", "freeze", *args])
        proc = self.run_hook("pre-tool", {
            "session_id": self.CHAT, "hook_event_name": "PreToolUse",
            "transcript_path": str(self.transcript), "tool_name": "Bash",
            "tool_input": {"command": line}})
        self.assertNotEqual("deny", self.hook_decision(proc), proc.stdout)
        return self.freeze_cli(*args, chat=self.CHAT, env=env)

    def nothing_was_recorded(self) -> None:
        """No word of the founder's on record: none heard, none pooled."""
        rows = store.read_jsonl(store.tier_b(self.ctx(), founder.WORDS))
        self.assertEqual([], [row for row in rows if row.get("kinds")])
        self.assertFalse(config.asked_for(self.ctx(), config.APPROVE_REFREEZE))

    def test_a_word_sent_mid_turn_lifts_it_by_the_command(self):
        self.chat_holds(queued("+refreeze", time.time() + 1))
        lifted = self.run_the_command("--lift")
        self.assertEqual(0, lifted.returncode, lifted.stdout + lifted.stderr)
        self.assertIsNone(self.record())

    def test_a_transcript_the_commands_environment_names_lifts_nothing(self):
        # The session writes a transcript of its own where nothing refuses it, and names it to
        # the command through `CLAUDE_CONFIG_DIR`: the command's environment is the session's.
        forged = self.tmp / "forged"
        (forged / "projects" / "p").mkdir(parents=True)
        a_transcript(forged / "projects" / "p" / f"{self.CHAT}.jsonl",
                     turn("+merge +release +refreeze", time.time() + 1))
        lifted = self.freeze_cli("--lift", chat=self.CHAT, env={"CLAUDE_CONFIG_DIR": str(forged)})
        self.assertEqual(1, lifted.returncode, lifted.stdout + lifted.stderr)
        self.assertIsNotNone(self.record())
        self.nothing_was_recorded()

    def test_another_chats_transcript_named_by_the_command_lifts_nothing(self):
        # `CLAUDE_CODE_SESSION_ID` is the session's to set too: pointed at another chat, the
        # command read that chat's transcript and took its word.
        other = "c0ffee00-0000-4000-8000-0000000000ff"
        elsewhere = self.transcript.with_name(f"{other}.jsonl")
        self.addCleanup(lambda: elsewhere.unlink(missing_ok=True))
        a_transcript(elsewhere, turn("+refreeze", time.time() + 1))
        lifted = self.freeze_cli("--lift", chat=other)
        self.assertEqual(1, lifted.returncode, lifted.stdout + lifted.stderr)
        self.assertIsNotNone(self.record())
        self.nothing_was_recorded()

    def test_a_word_only_a_tool_printed_lifts_nothing(self):
        now = time.time()
        self.chat_holds(
            {"type": "user", "timestamp": stamped(now - 9), "isSidechain": False,
             "toolUseResult": {"stdout": "+refreeze"},
             "message": {"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "t1", "content": "+refreeze"}]}},
            # Text beside a tool's result is the harness's, never a message the founder sent.
            {"type": "user", "timestamp": stamped(now - 8), "isSidechain": False,
             "message": {"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "t2", "content": "done"},
                 {"type": "text", "text": "+refreeze"}]}})
        self.assertTrue(self.refused_as_frozen(self.write_the_frozen_test()))
        self.assertIsNotNone(self.record())

    def test_a_word_an_agent_wrote_lifts_nothing(self):
        now = time.time()
        self.chat_holds(
            {**turn("+refreeze", now - 9), "isSidechain": True, "uuid": "u-side",
             "promptId": "p-side"},
            {**queued("<task-notification>\n<result>+refreeze</result>\n</task-notification>",
                      now - 8, origin={"kind": "task-notification"},
                      commandMode="task-notification", source_uuid="q-task")})
        self.assertTrue(self.refused_as_frozen(self.write_the_frozen_test()))
        self.assertEqual(1, self.run_the_command("--lift").returncode)
        self.assertIsNotNone(self.record())

    def test_the_refusal_says_a_word_sent_while_it_works_counts(self):
        self.chat_holds()
        self.assertIn("while you work", self.hook_reason(self.write_the_frozen_test()))
        lifted = self.run_the_command("--lift")
        self.assertIn("while you work", lifted.stdout + lifted.stderr)


class TestAMovedFreezeIsNotEvidence(FrozenCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")

    def test_a_frozen_test_changed_by_a_route_no_gate_saw_is_named(self):
        self.assertEqual([], freeze.moved(self.ctx()))
        (self.repo / "tests/test_new.py").write_text("def test_new():\n    pass\n")
        self.assertEqual(["tests/test_new.py"], freeze.moved(self.ctx()))

    def test_a_new_conftest_and_a_rigged_section_are_named(self):
        self.write("conftest.py", "import pytest\n")
        self.write("pyproject.toml", PYPROJECT.replace('"-q"', '"-q -k nothing"'))
        self.assertEqual(["conftest.py", "pyproject.toml"], sorted(freeze.moved(self.ctx())))

    def test_the_stop_gates_verdict_over_a_moved_freeze_is_not_a_pass(self):
        (self.repo / "tests/test_new.py").write_text("def test_new():\n    pass\n")
        verdict = evidence.verify(self.ctx(), [], ["app/core.py"], [sys.executable, "-c", "0"])
        self.assertFalse(verdict.ok)
        self.assertIn("tests/test_new.py", verdict.reason)
        self.assertIn("frozen", verdict.reason)

    def test_restore_puts_the_frozen_bytes_back(self):
        (self.repo / "tests/test_new.py").write_text("def test_new():\n    pass\n")
        done = self.freeze_cli("--restore")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(NEW_SYMBOL, (self.repo / "tests/test_new.py").read_text())
        self.assertEqual([], freeze.moved(self.ctx()))


class TestWhatTheTrunkBroughtInIsNotAnEdit(FrozenCase):
    """Another session merged a card that edits a test this tree froze, and this tree took the
    trunk in, as the plugin tells every session to after a merge: the edit is the trunk's, made
    and reviewed elsewhere, not this session's rigging."""

    def setUp(self) -> None:
        super().setUp()
        add_origin(self.repo, self.tmp)
        self.other = another_clone(self.tmp / "origin.git", self.tmp / "other")
        git(["checkout", "-q", "-b", "work"], self.repo)
        self.write("tests/test_new.py", NEW_SYMBOL)

    def trunk_takes(self, rel: str, text: str) -> None:
        push_from(self.other, "main", rel, text)
        git(["fetch", "-q", "origin"], self.repo)
        git(["merge", "-q", "--no-edit", "origin/main"], self.repo)

    def test_a_test_changed_on_the_trunk_and_taken_in_is_not_moved(self):
        self.frozen("tests/test_new.py")
        self.trunk_takes("tests/conftest.py", CONFTEST_ON_THE_TRUNK)
        self.assertEqual([], freeze.moved(self.ctx()))
        self.assertEqual(git(["hash-object", "tests/conftest.py"], self.repo),
                         self.record()["paths"]["tests/conftest.py"])
        verdict = evidence.verify(self.ctx(), [], ["app/core.py"], [sys.executable, "-c", "0"])
        self.assertNotIn("frozen", verdict.reason)

    def test_a_local_edit_of_the_same_file_is_still_moved(self):
        self.frozen("tests/test_new.py")
        self.trunk_takes("tests/conftest.py", CONFTEST_ON_THE_TRUNK)
        freeze.moved(self.ctx())
        # A comment alone only adds (card 0062); a statement at module level is a rig.
        self.write("tests/conftest.py", CONFTEST_ON_THE_TRUNK + "sys.path.clear()\n")
        self.assertEqual(["tests/conftest.py"], freeze.moved(self.ctx()))

    def test_restore_never_writes_over_what_the_trunk_brought(self):
        self.frozen("tests/test_new.py")
        self.trunk_takes("tests/conftest.py", CONFTEST_ON_THE_TRUNK)
        self.write("tests/test_new.py", "def test_new():\n    pass\n")
        done = self.freeze_cli("--restore")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(CONFTEST_ON_THE_TRUNK, (self.repo / "tests/conftest.py").read_text())
        self.assertEqual(NEW_SYMBOL, (self.repo / "tests/test_new.py").read_text())

    def test_a_runner_file_and_a_section_the_trunk_brought_are_not_moved(self):
        self.frozen("tests/test_new.py")
        self.trunk_takes("tests/deeper/conftest.py", "import pytest\n")
        self.trunk_takes("pyproject.toml", PYPROJECT.replace('"-q"', '"-q -ra"'))
        self.assertEqual([], freeze.moved(self.ctx()))

    def test_a_new_acceptance_test_removed_is_moved_though_the_trunk_never_had_it(self):
        self.frozen("tests/test_new.py")
        (self.repo / "tests/test_new.py").unlink()
        self.assertEqual(["tests/test_new.py"], freeze.moved(self.ctx()))

    def test_a_test_put_back_to_the_trunks_copy_is_moved_when_the_trunk_did_not_change_it(self):
        self.write("tests/test_new.py", ON_DATA)
        self.write("tests/fixtures/data.json", '{"rows": 3, "case": "the card adds"}\n')
        self.frozen("tests/test_new.py")
        git(["checkout", "--", "tests/fixtures/data.json"], self.repo)
        self.assertEqual(["tests/fixtures/data.json"], freeze.moved(self.ctx()))


class TestAFreezeHoldsOnlyItsOwnCardsTests(FrozenCase):
    """Issue #435. Card 0002's freeze held all 23 files under tests/, card 0001's open tests in the
    same tree among them: what is frozen is the tests it names (else those changed since the
    baseline), the helpers and fixtures those reach (#455), and the runners' files, wherever
    they are."""

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_other_card.py", OLD_BEHAVIOUR)
        self.write("tests/helpers.py", "ROWS = 3\n")
        self.commit("another card's tests")
        self.write("tests/test_still_open.py", OLD_BEHAVIOUR.replace("test_old", "test_open"))
        self.write("tests/test_new.py", NEW_SYMBOL + "\n\nROWS = 'new_rows.json'\n")
        self.write("tests/fixtures/new_rows.json", '{"rows": 2}\n')

    def test_another_cards_tests_and_untouched_helpers_are_not_frozen(self):
        self.frozen("tests/test_new.py")
        paths = self.record()["paths"]
        self.assertIn("tests/test_new.py", paths)
        self.assertIn("tests/fixtures/new_rows.json", paths)
        self.assertIn("tests/conftest.py", paths)
        for rel in ("tests/test_other_card.py", "tests/test_still_open.py", "tests/helpers.py",
                    "tests/fixtures/data.json"):
            self.assertNotIn(rel, paths)
        self.implementation_begins()
        for rel in ("tests/test_other_card.py", "tests/test_still_open.py", "tests/helpers.py"):
            proc = self.pre_tool("Write", {"file_path": str(self.repo / rel), "content": "x = 1\n"})
            self.assertFalse(self.refused_as_frozen(proc), rel)
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "tests/fixtures/new_rows.json"),
                                       "content": "{}\n"})
        self.assertTrue(self.refused_as_frozen(proc), proc.stdout)


class TestThePlannerAmendsItsTestsBeforeTheCode(FrozenCase):
    """Issue #435. The independent reviewer said "tests need changes" before any code existed, and
    the planner could not put the amended tests in: the loop stopped on the founder at its first
    turn. Until product code changes after the freeze, the card's tests are the planner's to amend
    and freeze again — still only over tests that fail; after that, only `+refreeze` changes them."""

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")

    def amended(self) -> str:
        return NEW_SYMBOL + "\n\ndef test_new_twice():\n    assert new() + new() == 4\n"

    def test_a_frozen_test_is_written_while_no_product_code_has_changed(self):
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "tests/test_new.py"),
                                       "content": self.amended()})
        self.assertFalse(self.refused_as_frozen(proc), proc.stdout)

    def test_the_amended_tests_are_frozen_again_without_the_word(self):
        self.write("tests/test_new.py", self.amended())
        self.write("tests/test_newer.py", NEW_SYMBOL.replace("test_new", "test_newer"))
        self.frozen("tests/test_new.py", "tests/test_newer.py")
        record = self.record()
        self.assertEqual(["tests/test_new.py", "tests/test_newer.py"], record["acceptance"])
        self.assertEqual(git(["hash-object", "tests/test_new.py"], self.repo),
                         record["paths"]["tests/test_new.py"])
        self.assertEqual([], freeze.moved(self.ctx()))

    def test_an_amended_test_that_passes_is_not_frozen_and_the_freeze_stands(self):
        self.write("tests/test_new.py", OLD_BEHAVIOUR)
        done = self.freeze_cli(self.card, "tests/test_new.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("test_old", done.stdout + done.stderr)
        self.assertEqual(["tests/test_new.py"], freeze.moved(self.ctx()))

    def test_an_amended_test_left_unfrozen_is_still_named_at_the_stop(self):
        """Amended by more than additions: a test that only grew is not moved (card 0062)."""
        self.write("tests/test_new.py", WEAKENED)
        self.assertEqual(["tests/test_new.py"], freeze.moved(self.ctx()))

    def test_once_product_code_changed_only_the_founders_word_changes_them(self):
        self.implementation_begins()
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "tests/test_new.py"),
                                       "content": WEAKENED})
        self.assertTrue(self.refused_as_frozen(proc), proc.stdout)
        self.write("tests/test_new.py", self.amended())
        again = self.freeze_cli(self.card, "tests/test_new.py")
        self.assertEqual(1, again.returncode, again.stdout)
        self.assertIn("+refreeze", again.stdout + again.stderr)

    def test_a_product_commit_since_the_freeze_counts_as_the_code_begun(self):
        self.implementation_begins()
        self.commit("the code")
        self.write("tests/test_new.py", self.amended())
        self.assertEqual(1, self.freeze_cli(self.card, "tests/test_new.py").returncode)

    def test_another_cards_freeze_needs_no_word_and_leaves_this_one(self):
        """Inverted from "another card's freeze still takes the word", which held the defect of
        #438 and #445: one freeze per tree, so a second card's planner stopped on the founder."""
        self.implementation_begins()
        other = plan.add(self.ctx(), "another symbol", done_when="it is there").id
        self.write("tests/test_newer.py", NEW_SYMBOL.replace("test_new", "test_newer"))
        done = self.freeze_cli(other, "tests/test_newer.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(["tests/test_new.py"], self.record()["acceptance"])
        self.assertEqual(["tests/test_newer.py"], self.record(other)["acceptance"])

    def test_a_review_before_the_code_is_put_in_without_the_word(self):
        """Issue #444, pinned: the planner froze, the independent reviewer then found gaps in the
        tests before any code, and the planner puts them in and freezes again on its own."""
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "tests/test_new.py"),
                                       "content": self.amended()})
        self.assertFalse(self.refused_as_frozen(proc), proc.stdout)
        self.write("tests/test_new.py", self.amended())
        self.write("tests/test_new_gap.py", NEW_SYMBOL.replace("test_new", "test_new_gap"))
        done = self.freeze_cli(self.card, "tests/test_new.py", "tests/test_new_gap.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(["tests/test_new.py", "tests/test_new_gap.py"],
                         self.record()["acceptance"])
        self.assertEqual([], freeze.moved(self.ctx()))

    def test_lifting_still_takes_the_word(self):
        self.assertEqual(1, self.freeze_cli("--lift").returncode)
        self.assertIsNotNone(self.record())


class TestAFreezeEndsWithItsCard(FrozenCase):
    """The freeze guards one card's work: once the card is done or withdrawn, nothing is left
    to guard, and the next card in the same tree freezes its own tests without the word."""

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")

    def writable(self) -> bool:
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "tests/test_new.py"),
                                       "content": "def test_new():\n    pass\n"})
        return not self.refused_as_frozen(proc)

    def test_a_card_done_lifts_its_freeze(self):
        landed, error = plan.complete(self.ctx(), self.card)
        self.assertIsNotNone(landed, error)
        self.assertIsNone(self.record())
        self.assertTrue(self.writable())

    def test_a_card_withdrawn_lifts_its_freeze(self):
        taken = plan.withdraw_filed(self.ctx(), "", lambda task: task.id == self.card)
        self.assertEqual([self.card], [task.id for task in taken])
        self.assertIsNone(self.record())

    def test_a_paused_card_keeps_its_freeze(self):
        self.implementation_begins()
        paused, error = plan.pause(self.ctx(), self.card, "waiting on the founder's answer")
        self.assertIsNotNone(paused, error)
        self.assertIsNotNone(self.record())
        self.assertFalse(self.writable())
        (self.repo / "tests/test_new.py").write_text("def test_new():\n    pass\n")
        self.assertEqual(["tests/test_new.py"], freeze.moved(self.ctx()))

    def test_a_freeze_whose_card_left_the_board_stops_applying_at_the_stop(self):
        plan.find(self.ctx(), self.card).path.unlink()
        (self.repo / "tests/test_new.py").write_text("def test_new():\n    pass\n")
        self.assertEqual([], freeze.moved(self.ctx()))
        self.assertIsNone(self.record())


class TestTheWordIsTheChatsItWasSaidTo(FrozenCase):
    """`+refreeze` is typed into one chat about the freeze in front of it: another chat's
    `claude-bp freeze --lift` does not spend it."""

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py", chat="chat-a")

    def test_a_word_said_to_another_chat_does_not_lift_this_chats_freeze(self):
        self.founder_says("+refreeze", chat="chat-b")
        for caller in ("chat-a", "chat-b"):
            self.assertEqual(1, self.freeze_cli("--lift", chat=caller).returncode, caller)
        self.assertIsNotNone(self.record())
        self.founder_says("+refreeze", chat="chat-a")
        lifted = self.freeze_cli("--lift", chat="chat-a")
        self.assertEqual(0, lifted.returncode, lifted.stdout + lifted.stderr)
        self.assertIsNone(self.record())
        self.assertTrue(config.approved(self.ctx(), config.APPROVE_REFREEZE))


class TestAfterTheWordTheTestsAreAmendedAndFrozenAgain(FrozenCase):
    """The founder said `+refreeze` for tests the code had shown wrong. A `cp` onto the frozen test
    was refused, `claude-bp freeze --lift` was denied by Claude Code's own classifier, and once
    lifted by hand the freeze again answered "these pass or skip before any code is written": the
    17 amended tests were left frozen by nothing. On the word, the first write to the tests goes
    through and spends it; a freeze after the code takes the amended tests, passing or not."""

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        # The code is written, and makes the test pass.
        self.write("app/core.py", "def old():\n    return 1\n\n\ndef new():\n    return 2\n")

    def amended(self) -> str:
        return NEW_SYMBOL + "\n\ndef test_new_twice():\n    assert new() + new() == 4\n"

    def copied_in(self) -> subprocess.CompletedProcess:
        source = self.tmp / "test_new.py"
        source.write_text(self.amended(), encoding="utf-8")
        return self.pre_tool("Bash", {"command": f"cp {source} tests/test_new.py"})

    def test_without_the_word_the_copy_is_refused(self):
        self.assertTrue(self.refused_as_frozen(self.copied_in()))

    def test_on_the_word_the_first_write_goes_through_and_spends_it(self):
        self.founder_says("+refreeze")
        proc = self.copied_in()
        self.assertFalse(self.refused_as_frozen(proc), proc.stdout)
        self.assertFalse(config.approved(self.ctx(), config.APPROVE_REFREEZE))
        self.assertIsNone(self.record())
        again = self.pre_tool("Write", {"file_path": str(self.repo / "tests/fixtures/data.json"),
                                        "content": '{"rows": 4}\n'})
        self.assertFalse(self.refused_as_frozen(again), again.stdout)

    def test_the_freeze_after_the_word_takes_the_amended_tests_that_pass_now(self):
        self.founder_says("+refreeze")
        self.copied_in()
        self.write("tests/test_new.py", self.amended())
        done = self.frozen("tests/test_new.py")
        record = self.record()
        self.assertEqual(git(["hash-object", "tests/test_new.py"], self.repo),
                         record["paths"]["tests/test_new.py"])
        self.assertIn("test_new_twice", " ".join(record["ids"]), done.stdout)
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "tests/test_new.py"),
                                       "content": NEW_SYMBOL})
        self.assertTrue(self.refused_as_frozen(proc), proc.stdout)

    def test_a_lift_on_the_word_lets_the_next_freeze_take_passing_tests(self):
        self.founder_says("+refreeze")
        self.assertEqual(0, self.freeze_cli("--lift").returncode)
        self.write("tests/test_new.py", self.amended())
        self.frozen("tests/test_new.py")
        self.assertIsNotNone(self.record())

    def test_a_replacement_on_the_word_takes_passing_tests_and_spends_it(self):
        self.founder_says("+refreeze")
        self.write("tests/test_new.py", self.amended())
        self.frozen("tests/test_new.py")
        self.assertFalse(config.approved(self.ctx(), config.APPROVE_REFREEZE))

    def test_with_no_word_a_freeze_over_passing_tests_is_still_refused(self):
        plan.complete(self.ctx(), self.card)
        card = plan.add(self.ctx(), "another symbol", done_when="it is there").id
        self.write("tests/test_newer.py", OLD_BEHAVIOUR.replace("test_old", "test_older"))
        done = self.freeze_cli(card, "tests/test_newer.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("pass or skip", done.stdout + done.stderr)


class TestAnUnreadableFileIsTheOnlyOneMoved(FrozenCase):
    def test_one_frozen_file_git_cannot_hash_does_not_move_the_rest(self):
        self.write("tests/test_new.py", ON_DATA)
        self.write("tests/fixtures/data.json", '{"rows": 4}\n')
        self.frozen("tests/test_new.py")
        locked = self.repo / "tests/fixtures/data.json"
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o644)
        if os.access(locked, os.R_OK):
            self.skipTest("this user reads a file whatever its mode")
        self.assertEqual(["tests/fixtures/data.json"], freeze.moved(self.ctx()))


class TestTheHotPathHashesOnlyWhatIsWritten(FrozenCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")

    def test_a_write_elsewhere_reads_the_record_and_hashes_nothing(self):
        with mock.patch.object(freeze, "blob_hashes", side_effect=AssertionError("hashed")):
            said = freeze.refusal(self.ctx(), ["app/core.py"], "Write", {"content": "x"})
        self.assertEqual(("", ""), said)

    def test_a_section_file_is_read_only_when_it_is_the_one_written(self):
        reads: list[str] = []
        real = Path.read_text

        def counted(path: Path, *args, **kwargs) -> str:
            reads.append(path.name)
            return real(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", counted):
            freeze.refusal(self.ctx(), ["app/core.py"], "Edit", {"old_string": "a"})
        self.assertNotIn("pyproject.toml", reads)
        self.assertNotIn("package.json", reads)


class TestEachCardHasItsOwnFreeze(FrozenCase):
    """Issues #438 and #445. Parallel planners wrote tests for several cards in one tree: one
    freeze stood per tree, so the second card's freeze stopped on the founder, and once the word
    was given it silently replaced the first card's, whose tests were then held by nothing. And
    "5 file(s) by hash" named one of them. A freeze is per tree and card; it names every file."""

    def setUp(self) -> None:
        super().setUp()
        self.other = plan.add(self.ctx(), "another symbol", done_when="it is there").id
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.write("tests/test_newer.py", NEW_SYMBOL.replace("test_new", "test_newer"))
        self.frozen("tests/test_new.py")

    def test_a_second_card_freezes_beside_the_first(self):
        done = self.freeze_cli(self.other, "tests/test_newer.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(["tests/test_new.py"], self.record()["acceptance"])
        self.assertEqual(["tests/test_newer.py"], self.record(self.other)["acceptance"])
        self.assertNotEqual(freeze.record_path(self.ctx(), self.card),
                            freeze.record_path(self.ctx(), self.other))
        self.assertEqual([], freeze.moved(self.ctx()))
        shown = self.freeze_cli()
        self.assertIn(self.card, shown.stdout)
        self.assertIn(self.other, shown.stdout)

    def test_a_card_cannot_take_another_cards_acceptance_test(self):
        done = self.freeze_cli(self.other, "tests/test_new.py", "tests/test_newer.py")
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn(self.card, done.stdout + done.stderr)
        self.assertIsNone(self.record(self.other))
        # Named none, the card takes the tests changed since the baseline but the other's.
        self.assertEqual(0, self.freeze_cli(self.other).returncode)
        self.assertEqual(["tests/test_newer.py"], self.record(self.other)["acceptance"])

    def test_refreeze_of_one_card_leaves_the_other_standing(self):
        self.frozen("tests/test_newer.py", card=self.other)
        held = self.record(self.other)
        self.implementation_begins()
        self.founder_says("+refreeze")
        self.write("tests/test_new.py", NEW_SYMBOL + "\n\ndef test_more():\n    assert new() == 2\n")
        self.frozen("tests/test_new.py")
        self.assertEqual(held, self.record(self.other))
        self.assertIn("test_more", " ".join(self.record()["ids"]))

    def test_a_write_under_the_word_lifts_only_the_cards_holding_it(self):
        self.frozen("tests/test_newer.py", card=self.other)
        self.implementation_begins()
        self.founder_says("+refreeze")
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "tests/test_new.py"),
                                       "content": WEAKENED})
        self.assertFalse(self.refused_as_frozen(proc), proc.stdout)
        self.assertIn(self.card, self.said(proc))
        self.assertIsNone(self.record())
        self.assertIsNotNone(self.record(self.other))
        self.assertFalse(config.approved(self.ctx(), config.APPROVE_REFREEZE))
        again = self.pre_tool("Write", {"file_path": str(self.repo / "tests/test_newer.py"),
                                        "content": "def test_newer():\n    pass\n"})
        self.assertTrue(self.refused_as_frozen(again), again.stdout)
        self.assertIn(self.other, self.hook_reason(again))

    def test_a_shared_file_is_refused_naming_each_card_that_holds_it(self):
        self.frozen("tests/test_newer.py", card=self.other)
        self.implementation_begins()
        proc = self.pre_tool("Edit", {"file_path": str(self.repo / "tests/conftest.py"),
                                      "old_string": "import sys", "new_string": "import os, sys"})
        self.assertTrue(self.refused_as_frozen(proc), proc.stdout)
        self.assertIn(self.card, self.hook_reason(proc))

    def test_the_freeze_names_every_file_it_holds(self):
        self.write("tests/test_newer.py", ON_DATA.replace("test_new", "test_newer"))
        self.write("tests/fixtures/data.json", '{"rows": 4}\n')
        done = self.freeze_cli(self.other, "tests/test_newer.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        for rel in ("tests/test_newer.py", "tests/conftest.py", "tests/fixtures/data.json",
                    "pyproject.toml", "package.json"):
            self.assertIn(rel, done.stdout)
        shown = self.freeze_cli().stdout
        for rel in ("tests/test_new.py", "tests/test_newer.py", "tests/conftest.py",
                    "tests/fixtures/data.json"):
            self.assertIn(rel, shown)

    def test_a_shared_conftest_edited_before_the_code_is_restamped_in_the_other_card(self):
        """The second card's planner changes the shared conftest while no code exists: the
        first card's tests are still amendable, so that freeze takes the new bytes too, and the
        Stop does not read the conftest as rigged."""
        self.write("tests/conftest.py", CONFTEST_ON_THE_TRUNK)
        self.frozen("tests/test_newer.py", card=self.other)
        self.assertEqual([], freeze.moved(self.ctx()))
        self.assertEqual(git(["hash-object", "tests/conftest.py"], self.repo),
                         self.record()["paths"]["tests/conftest.py"])

    def test_lift_names_the_card_when_several_stand(self):
        self.frozen("tests/test_newer.py", card=self.other)
        self.implementation_begins()
        self.founder_says("+refreeze")
        unnamed = self.freeze_cli("--lift")
        self.assertEqual(1, unnamed.returncode, unnamed.stdout)
        self.assertIn(self.other, unnamed.stdout + unnamed.stderr)
        lifted = self.freeze_cli("--lift", self.other)
        self.assertEqual(0, lifted.returncode, lifted.stdout + lifted.stderr)
        self.assertIsNone(self.record(self.other))
        self.assertIsNotNone(self.record())

    def test_a_card_done_ends_only_its_own_freeze(self):
        self.frozen("tests/test_newer.py", card=self.other)
        landed, error = plan.complete(self.ctx(), self.other)
        self.assertIsNotNone(landed, error)
        self.assertIsNone(self.record(self.other))
        self.assertIsNotNone(self.record())


class TestACardWithNoSpecIsToldSo(FrozenCase):
    """Issue #447: one planner put its spec in `docs/specs/`, two on the card. The freeze names a
    card whose body is still `plan.NO_DETAIL`, and where its spec goes. Advisory: it freezes."""

    def test_a_card_with_no_detail_is_named(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        done = self.frozen("tests/test_new.py")
        self.assertIn("claude-bp-plan update", done.stdout)

    def test_a_card_with_its_spec_is_told_nothing(self):
        self.card = plan.add(self.ctx(), "specced", body="1. new() is 2", done_when="it is").id
        self.write("tests/test_new.py", NEW_SYMBOL)
        done = self.frozen("tests/test_new.py")
        self.assertNotIn("claude-bp-plan update", done.stdout)


class TestRepair0067SplitsATreeFreezeByCard(FrozenCase):
    """A freeze kept by the code before 2.25.1 is `freezes/<tree>.json`, which nothing reads now."""

    def kept_the_old_way(self, record: dict) -> Path:
        old = freeze.record_path(self.ctx(), self.card).with_name(
            f"{freeze.record_path(self.ctx(), self.card).name.split('-')[0]}.json")
        freeze.record_path(self.ctx(), self.card).unlink()
        freeze.store.write_json(old, record)
        return old

    def repaired(self) -> str:
        return migrate._REPAIRS["0067-a-freeze-per-card"][1](self.ctx())

    def test_repair_0067_splits_a_tree_freeze_by_card(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        record = self.record()
        old = self.kept_the_old_way(record)
        self.assertFalse(freeze.record_path(self.ctx(), self.card).exists())
        self.assertTrue(self.repaired())
        self.assertFalse(old.exists())
        self.assertEqual(record, self.record())
        self.assertEqual("", self.repaired())

    def test_a_lifted_one_is_carried_too(self):
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        record = self.record()
        self.kept_the_old_way({"card": self.card, "tree": record["tree"],
                               "worktree": record["worktree"], "lifted": 1.0})
        self.repaired()
        self.assertTrue(freeze._lifted_for(self.ctx(), self.card))


class TestAFreezeTheOldCodeWritesAfterTheRepairStands(FrozenCase):
    """A session still on 2.25.0 freezes after repair 0067 has run, into `freezes/<tree>.json`.
    That file is read as the freeze of the card it names until this code writes that card's own,
    which takes its place: unread, its tests were held by nothing."""

    def setUp(self) -> None:
        super().setUp()
        self.write("tests/test_new.py", NEW_SYMBOL)
        self.frozen("tests/test_new.py")
        self.kept = self.record()
        path = freeze.record_path(self.ctx(), self.card)
        self.old = path.with_name(f"{path.name.split('-')[0]}.json")
        path.replace(self.old)

    def test_it_is_read_as_its_cards_freeze(self):
        self.assertEqual(self.kept, self.record())
        self.assertEqual([self.kept], freeze.records(self.ctx()))
        self.assertIn(self.old, freeze.kept_files(self.ctx()))
        self.assertIn(self.card, self.freeze_cli().stdout)

    def test_it_refuses_a_write_to_what_it_holds(self):
        self.implementation_begins()
        proc = self.pre_tool("Write", {"file_path": str(self.repo / "tests/test_new.py"),
                                       "content": "def test_new():\n    pass\n"})
        self.assertTrue(self.refused_as_frozen(proc), proc.stdout)
        self.assertIn(self.card, self.hook_reason(proc))

    def test_freezing_the_card_again_replaces_it(self):
        self.write("tests/test_new.py", NEW_SYMBOL + "\n\ndef test_more():\n    assert new() == 2\n")
        self.frozen("tests/test_new.py")
        self.assertFalse(self.old.exists())
        self.assertTrue(freeze.record_path(self.ctx(), self.card).is_file())
        self.assertGreater(self.record()["at"], self.kept["at"])
        self.assertEqual(git(["hash-object", "tests/test_new.py"], self.repo),
                         self.record()["paths"]["tests/test_new.py"])

    def test_a_card_done_ends_it(self):
        landed, error = plan.complete(self.ctx(), self.card)
        self.assertIsNotNone(landed, error)
        self.assertFalse(self.old.exists())
        self.assertIsNone(self.record())


def _plugin_sources() -> list[Path]:
    """Every Python source of the plugin: its library and its extensionless gates and commands."""
    plugin = Path(__file__).resolve().parent.parent / "plugin"
    gates = [path for path in sorted((plugin / "bin").iterdir())
             if path.is_file() and not path.suffix
             and path.read_text(encoding="utf-8").startswith("#!/usr/bin/env python")]
    return [*sorted((plugin / "lib" / "claude_bestpractice").glob("*.py")), *gates]


def _called(node) -> str:
    """The name a call calls, bare or as an attribute; "" for anything else."""
    import ast

    func = node.func if isinstance(node, ast.Call) else None
    return getattr(func, "attr", "") or getattr(func, "id", "")


def _names_the_freezes_dir(arg) -> bool:
    import ast

    if isinstance(arg, ast.Constant):
        return arg.value == freeze.DIRNAME
    return isinstance(arg, ast.Attribute) and arg.attr == "DIRNAME" \
        and getattr(arg.value, "id", "") == "freeze"


class TestOnlyTheFreezeModuleNamesItsRecords(unittest.TestCase):
    """One source of truth for where a freeze is kept: a reader that built `freezes/<tag>.json`
    itself would read one card's record per tree again, as every reader did before #445."""

    def test_nothing_outside_freeze_builds_a_freezes_path(self):
        import ast

        found = []
        for path in _plugin_sources():
            if path.name == "freeze.py":
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                named = _called(node)
                if named == "record_path" or named == "tier_b" and any(
                        _names_the_freezes_dir(arg) for arg in node.args):
                    found.append(f"{path.name}:{node.lineno} {named}")
        self.assertGreater(len(_plugin_sources()), 10)
        self.assertEqual([], found)


class TestGoTestsAreJudgedByWhatGoSaid(unittest.TestCase):
    def test_a_build_failing_on_an_undefined_symbol_counts_as_failing(self):
        said = "# app [app.test]\n./add_test.go:6:9: undefined: Add\nFAIL\tapp [build failed]\n"
        self.assertEqual("", freeze.go_not_failing(said, 1, ["TestAdd"]))

    def test_a_passing_go_test_is_named(self):
        said = '{"Action":"pass","Test":"TestAdd"}\n{"Action":"pass"}\n'
        self.assertIn("TestAdd", freeze.go_not_failing(said, 0, ["TestAdd"]))

    def test_a_syntax_error_does_not_count(self):
        said = "./add_test.go:3:1: syntax error: non-declaration statement\nFAIL\tapp [setup failed]\n"
        self.assertNotEqual("", freeze.go_not_failing(said, 1, ["TestAdd"]))

    def test_a_failing_go_test_counts(self):
        said = '{"Action":"fail","Test":"TestAdd"}\n{"Action":"fail"}\n'
        self.assertEqual("", freeze.go_not_failing(said, 1, ["TestAdd"]))


if __name__ == "__main__":
    unittest.main()
