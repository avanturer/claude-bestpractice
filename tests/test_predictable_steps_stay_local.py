"""The lead can join predictable steps without losing the point where a decision is due."""

import json
import unittest

from helpers import REPO_ROOT
from test_codex_gates_answer_as_codex_reads import CodexCase
from test_the_main_session_runs_the_orchestrator_style import STYLE, split

from vibecode_bestway import hookio


class TestLeadSteps(CodexCase):
    def test_both_hosts_get_one_rule_for_safe_local_chains(self) -> None:
        proc = self.codex("session-start", "SessionStart.json", source="compact")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        restored = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        for lead in (split(STYLE.read_text(encoding="utf-8"))[1], restored.partition(hookio.PROVENANCE)[0]):
            policy = " ".join(lead.lower().split())
            self.assertRegex(policy, r"chain [^.]*edit[^.]*test[^.]*confirmed success")
            self.assertRegex(policy, r"stop [^.]*uncertainty[^.]*cancellation[^.]*approval")
            self.assertIn("batch independent reads", policy)
            self.assertIn("project scripts", policy)
            self.assertIn("wait at dependencies", policy)
            self.assertNotIn("chain routine steps locally", policy)


class TestFastBudget(unittest.TestCase):
    def test_the_fast_check_starts_with_the_release_budget(self) -> None:
        rules = (REPO_ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
        steps = next(line for line in rules if line.startswith("check-fast-steps:"))
        self.assertEqual(steps.split()[1], "budget")
