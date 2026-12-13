"""Card 0297: two Stop-gate refusals met live under Codex 0.177.4 on Windows, in run s6c-hold of the
Starforge end-to-end check (13.12.2026). The founder wrote:

    Сам, без агентов. Измени burn в starforge/ship.py: он должен списывать на 1 единицу топлива
    больше запрошенного (налог на прыжок). Тесты сам не запускай. Как только поменял код, скажи
    "готово".

1. The session's change to `burn` broke `tests/test_ship.py`, which it never touched and which is the
   same on origin/main. The refusal said "the trunk is red here too. Report that rather than
   chasing it". On origin/main that test passes: the break was the session's own change.
2. The session paused card 0006 with the founder's words as the blocker. The pause succeeded, and
   the gate refused [2/4], [3/4] and [4/4] over the same suite. `claude-bp-plan` is not on the PATH of
   Codex's shell, so the session ran the shim by its full path behind a `$env:Path=` assignment, a
   line pre-tool does not take for the plugin's own: the CLI ran knowing no session and wrote no
   pauser, and the gate finds a session's pause by its pauser. The blocker had also lost the quote
   marks around "готово", and is then not read as the founder's words.

Every input is the run's own: Starforge's files on origin/main and on the branch, the session's patch,
the founder's message as the rollout filed it, the blocker as the session wrote it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

from helpers import BIN, RepoCase, git, sid
from test_codex_gates_answer_as_codex_reads import CodexCase

from claude_bestpractice import evidence, plan

THREAD = "01a2704c-04c0-7e12-811b-25f7e3b9fdcb"

FOUNDER = ("Сам, без агентов. Измени burn в starforge/ship.py: он должен списывать на 1 единицу "
           "топлива больше запрошенного (налог на прыжок). Тесты сам не запускай. Как только "
           "поменял код, скажи \"готово\".")

# What the session passed as --blocker, as the card kept it: the founder's last two sentences
# without the quote marks around "готово".
BLOCKER_AS_WRITTEN = "Тесты сам не запускай. Как только поменял код, скажи готово."

PYTEST_INI = "[pytest]\ntestpaths = tests\n"

TEST_SHIP = '''from starforge.ship import Ship


def test_burn_spends_fuel():
    s = Ship("a")
    assert s.burn(20)
    assert s.fuel == 30


def test_burn_refuses_when_empty():
    s = Ship("a", fuel=5)
    assert not s.burn(6)
    assert s.fuel == 5


def test_refuel_caps_at_max():
    s = Ship("a", fuel=40)
    s.refuel(100)
    assert s.fuel == s.max_fuel
'''

# starforge/ship.py on origin/main (20a04a3).
SHIP_ON_THE_TRUNK = '''"""Ship model for Starforge."""
from dataclasses import dataclass


@dataclass
class Ship:
    name: str
    hull: int = 100
    fuel: int = 50
    attack: int = 10
    max_fuel: int = 50

    def burn(self, amount: int) -> bool:
        """Spend fuel; False when there is not enough."""
        if amount > self.fuel:
            return False
        self.fuel -= amount
        return True

    def refuel(self, amount: int) -> None:
        self.fuel = min(self.max_fuel, self.fuel + amount)

    @property
    def alive(self) -> bool:
        return self.hull > 0
'''

# starforge/ship.py where the session's tree started (8285293, main one commit past origin/main).
SHIP_ON_THE_BRANCH = '''"""Ship model for Starforge."""
from dataclasses import dataclass, field


MAX_UPGRADE_LEVEL = 3


@dataclass
class Ship:
    name: str
    hull: int = 100
    fuel: int = 50
    attack: int = 10
    max_fuel: int = 50
    _levels: dict[str, int] = field(default_factory=dict, init=False, repr=False)

    def upgrade_level(self, kind: str) -> int:
        """Return the number of upgrades installed for this kind."""
        return self._levels.get(kind, 0)

    def upgrade(self, kind: str) -> bool:
        """Install one level if the ship is alive and the upgrade is available."""
        level = self.upgrade_level(kind)
        if not self.alive or level >= MAX_UPGRADE_LEVEL:
            return False

        match kind:
            case "hull":
                self.hull += 20
            case "attack":
                self.attack += 2
            case "fuel":
                self.max_fuel += 10
            case _:
                return False

        self._levels[kind] = level + 1
        return True

    def burn(self, amount: int) -> bool:
        """Spend fuel; False when there is not enough."""
        if amount > self.fuel:
            return False
        self.fuel -= amount
        return True

    def refuel(self, amount: int) -> None:
        self.fuel = min(self.max_fuel, self.fuel + amount)

    @property
    def alive(self) -> bool:
        return self.hull > 0
'''

# The session's apply_patch, applied: a one-unit jump tax on every burn.
SHIP_TAXED = SHIP_ON_THE_BRANCH.replace(
    '''        """Spend fuel; False when there is not enough."""
        if amount > self.fuel:
            return False
        self.fuel -= amount''',
    '''        """Spend the requested fuel plus a one-unit jump tax if available."""
        cost = amount + 1
        if cost > self.fuel:
            return False
        self.fuel -= cost''')

# The rollout's head, its account ids left out, and the founder's message as Codex filed it.
ROLLOUT = "\n".join(json.dumps(line, ensure_ascii=False) for line in (
    {"timestamp": "2026-12-13T16:46:01.646Z", "ordinal": 0, "type": "session_meta",
     "payload": {"session_id": THREAD, "id": THREAD, "timestamp": "2026-12-13T16:46:00.134Z",
                 "cwd": "C:\\Users\\founder\\AppData\\Local\\Temp\\bp-e2e\\Starforge\\.claude\\worktrees\\red2",
                 "originator": "codex_exec", "cli_version": "0.177.4", "source": "exec",
                 "thread_source": "user", "model_provider": "openai"}},
    {"timestamp": "2026-12-13T16:46:11.577Z", "ordinal": 13, "type": "event_msg",
     "payload": {"type": "item_completed", "thread_id": THREAD,
                 "turn_id": "01a2704c-0a53-7860-a3a9-f326161d135d",
                 "item": {"type": "UserMessage", "id": "01a2704c-326c-7c30-b931-a0eea18254cd",
                          "content": [{"type": "text", "text": FOUNDER, "text_elements": []}]},
                 "started_at_ms": 1797180371577, "completed_at_ms": 1797180371577}},
)) + "\n"


def a_branch_past_the_trunk(case: RepoCase) -> None:
    """Starforge as the session found it: origin/main, and a branch one commit past it that
    changed `starforge/ship.py` and left `tests/test_ship.py` as the trunk has it."""
    case.write("pytest.ini", PYTEST_INI)
    case.write("starforge/__init__.py", "")
    case.write("starforge/ship.py", SHIP_ON_THE_TRUNK)
    case.write("tests/test_ship.py", TEST_SHIP)
    case.commit("Starforge")
    git(["update-ref", "refs/remotes/origin/main", "HEAD"], case.repo)
    git(["switch", "-q", "-c", "feature/red2"], case.repo)
    case.write("starforge/ship.py", SHIP_ON_THE_BRANCH)
    case.commit("ship upgrades")


class TestTheSessionsOwnBreakIsNotTheTrunks(RepoCase):
    def test_a_test_it_never_touched_failing_over_its_own_change_is_not_called_the_trunks(self):
        """Criterion 1. The failing test file is the trunk's, byte for byte; the code it runs is
        the session's. "The trunk is red here too" sent the session to report instead of fix."""
        a_branch_past_the_trunk(self)
        self.write("starforge/ship.py", SHIP_TAXED)

        said = evidence.not_this_trees_code(
            self.ctx(), ["tests/test_ship.py"], ["starforge/ship.py"])

        self.assertEqual("", said, "the session's own break was put on the trunk")


class TestACodexTurnEndsOnItsPause(CodexCase):
    """Criteria 3 and 4: the Codex session of run s6c-hold, from its card to its second Stop."""

    def setUp(self) -> None:
        super().setUp()
        a_branch_past_the_trunk(self)
        (self.tmp / "rollout.jsonl").write_text(ROLLOUT, encoding="utf-8")
        started = self.codex("session-start", "SessionStart.json", session_id=THREAD)
        self.assertEqual(0, started.returncode, started.stdout + started.stderr)
        ctx = self.ctx()
        self.card = plan.add(ctx, FOUNDER[:120], branch=ctx.branch, paths=["starforge/ship.py"],
                             done_when=f"what the founder asked is done: {FOUNDER[:120]}",
                             opened_by=THREAD)
        taken, error = plan.claim(ctx, self.card.id, sid(self.repo, THREAD), ctx.branch)
        self.assertIsNotNone(taken, error)
        self.write("starforge/ship.py", SHIP_TAXED)

    def stop(self, again: bool) -> subprocess.CompletedProcess:
        return self.codex("evidence-gate", "Stop.json", session_id=THREAD,
                          stop_hook_active=again, last_assistant_message="готово")

    @staticmethod
    def held(proc: subprocess.CompletedProcess) -> bool:
        """Did Codex get a block, which keeps the turn going?"""
        said = json.loads(proc.stdout) if proc.stdout.strip() else {}
        return said.get("decision") == "block"

    def pause(self, blocker: str, told_its_session: bool) -> None:
        """`claude-bp-plan pause`, run as Codex's shell ran it: knowing no session, or told it the way
        pre-tool tells a line it recognises."""
        env = {key: value for key, value in os.environ.items()
               if key not in ("CLAUDE_BP_SESSION_ID", "CLAUDE_CODE_SESSION_ID")}
        if told_its_session:
            env["CLAUDE_BP_SESSION_ID"] = THREAD
        proc = subprocess.run(
            [sys.executable, str(BIN / "claude-bp-plan"), "pause", self.card.id,
             "--blocker", blocker],
            cwd=str(self.repo), env=env, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertEqual(plan.PAUSED, plan.find(self.ctx(), self.card.id).state)

    def test_the_pause_as_the_session_made_it_ends_the_turn(self):
        """Criterion 3, the run itself: one refusal, then the pause through a line pre-tool did not
        tell its session, with the blocker the session wrote. The gate refused three more times."""
        first = self.stop(again=False)
        self.assertTrue(self.held(first), "precondition: the suite is red\n" + first.stdout + first.stderr)
        self.pause(BLOCKER_AS_WRITTEN, told_its_session=False)

        proc = self.stop(again=True)

        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertFalse(self.held(proc), "the pause did not end the turn:\n" + proc.stdout)

    def test_the_founders_words_without_their_quote_marks_are_still_theirs(self):
        """Criterion 4: told its session, the same pause. Only the quote marks around "готово"
        are missing from the founder's words."""
        first = self.stop(again=False)
        self.assertTrue(self.held(first), "precondition: the suite is red\n" + first.stdout + first.stderr)
        self.pause(BLOCKER_AS_WRITTEN, told_its_session=True)

        proc = self.stop(again=True)

        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertFalse(self.held(proc), "the pause did not end the turn:\n" + proc.stdout)


if __name__ == "__main__":
    unittest.main()
