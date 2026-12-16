"""The always-on budget counts every skill, agent and command the model is shown.

A command was not counted at all, so three of them cost ~90 tokens on every turn while the
budget said the plugin was under its cap. One kept off the list by `disable-model-invocation`
costs nothing until the founder types it.
"""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_budget  # noqa: E402


class TestWhatIsCounted(unittest.TestCase):
    def counted(self, flag: str) -> str:
        with tempfile.TemporaryDirectory() as raw:
            plugin = Path(raw)
            (plugin / "commands").mkdir()
            (plugin / "commands" / "go.md").write_text(
                f"---\ndescription: one two three four five\n{flag}---\n\nbody\n")
            printed = io.StringIO()
            with mock.patch.object(check_budget, "PLUGIN", plugin), \
                    mock.patch.object(check_budget, "ROOT", plugin), \
                    contextlib.redirect_stdout(printed):
                check_budget.main()
        return printed.getvalue()

    def test_a_command_the_model_is_shown_is_counted(self):
        self.assertIn("across 1 component(s)", self.counted(""))

    def test_one_kept_off_the_list_costs_nothing(self):
        self.assertIn("~0/400 always-on tokens across 0 component(s)",
                      self.counted("disable-model-invocation: true\n"))


class TestTheOutputStyleIsMeasured(unittest.TestCase):
    """The style forced on every main session is in its system prompt each turn (11.12 budget)."""

    def budget(self, chars: int) -> tuple[int, str]:
        printed = io.StringIO()
        with tempfile.TemporaryDirectory() as raw:
            plugin = Path(raw)
            (plugin / "output-styles").mkdir()
            (plugin / "output-styles" / "orchestrator.md").write_text("x" * chars)
            with mock.patch.object(check_budget, "PLUGIN", plugin), \
                    mock.patch.object(check_budget, "ROOT", plugin), \
                    contextlib.redirect_stdout(printed):
                code = check_budget.main()
        return code, printed.getvalue()

    def test_the_estimate_is_visible_even_above_the_old_limit(self):
        for size, estimate in ((3_550, 1_000), (3_905, 1_100)):
            with self.subTest(size=size):
                code, printed = self.budget(size)
                self.assertEqual(0, code, printed)
                self.assertIn(f"~{estimate} output-style tokens", printed)


class TestTheKnowledgeLayerIsCapped(unittest.TestCase):
    """What the rules load on every turn is counted against the layer's cap."""

    def knowledge(self, head: str) -> tuple[int, str]:
        printed = io.StringIO()
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "plugin").mkdir()
            rules = root / ".claude" / "rules"
            rules.mkdir(parents=True)
            (rules / "notes.md").write_text(head + "x" * (check_budget.KNOWLEDGE_BYTE_CAP + 1))
            with mock.patch.object(check_budget, "PLUGIN", root / "plugin"), \
                    mock.patch.object(check_budget, "ROOT", root), \
                    contextlib.redirect_stdout(printed):
                code = check_budget.main()
        return code, printed.getvalue()

    def test_a_rule_loaded_every_turn_counts_against_the_layer(self):
        code, printed = self.knowledge("# notes\n")
        self.assertEqual(1, code)
        self.assertIn("knowledge layer is", printed)

    def test_a_rule_that_names_its_paths_loads_beside_them_and_is_not_counted(self):
        code, printed = self.knowledge("---\npaths: plugin/hooks/hooks.json\n---\n")
        self.assertEqual(0, code, printed)
