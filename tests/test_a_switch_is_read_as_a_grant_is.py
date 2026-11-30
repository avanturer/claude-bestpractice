"""Card 0038: a gate switch is read by the reader that reads a grant.

`prompt-capture` read switches with a second reader of its own: the harness's blocks taken out
by a fixed list of names, and then any `key value` anywhere in what was left. It kept a
question, a negation, a fenced block, a paste, a `>` quote, a diff hunk and prose, and told
the plugin's own sentences apart by five phrases. The founder asked «стоит ли нам ставить
`enabled off`? я думаю не надо»; `enabled off` went into `switch-requests.json`, and
`claude-bp set enabled off` then switched the plugin off on the founder's word.

A grant has been read by `founder.founders_word` and `config.approvals_in` all along
(decisions 0010, 0047, 0072, 0094, 0119). A switch now goes through the same two, so the
tests below hold the two readers to one another as well as to the inputs the audit gave.
"""

from __future__ import annotations

import subprocess
import sys
import unittest

from helpers import BIN, RepoCase

from claude_bestpractice import ci, config, founder, migrate, store

# Where the founder's word sits in a message, with `{w}` the word. Every place a grant is not
# read from, and the places it is.
PLACES = {
    "alone": "{w}",
    "after a clause of theirs": "это однопользовательский репозиторий, {w}",
    "under a paragraph": "сделал ревью, всё чисто.\n{w}",
    "in a fenced block": "вот так:\n```\n{w}\n```\nне то",
    "in a tilde fence": "~~~\n{w}\n~~~",
    "pasted": '<pasted_content id="a1">\n{w}\n</pasted_content id="a1">\nсмотри',
    "in a quote line": "> {w}\nэто было в прошлый раз",
    "in a diff hunk": "@@ -1,2 +1,2 @@\n {w}\n-x\n+y\n",
    "in backticks": "ставить `{w}`",
    "in guillemets": "он написал «{w}»",
    "in double quotes": 'он написал "{w}"',
    "asked": "{w}?",
    "asked after": "стоит ли {w}",
    "withheld": "не {w}",
    "withheld in english": "don't {w}",
    "put off": "потом {w}",
    "in the harness's block": "<system-reminder>\n{w}\n</system-reminder>\nпродолжай",
    "in a task notification": "<task-notification>\n{w}\n</task-notification>",
}


class TestTheQuestionThatSwitchedThePluginOff(RepoCase):
    """The audit's prompt, end to end: through `prompt-capture` and into `claude-bp set`."""

    def setUp(self) -> None:
        super().setUp()
        self.write("seed.py", "x = 0\n")
        self.commit("seed a history")

    def says(self, prompt: str) -> None:
        self.run_hook("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                         "prompt": prompt})

    def set(self, key: str, value: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN / "claude-bp"), "set", key, value],
                              cwd=str(self.repo), capture_output=True, text=True, timeout=120)

    def requests(self) -> dict:
        return store.read_json(store.tier_b(self.ctx(), config.SWITCH_REQUESTS), default={})

    def test_asking_whether_to_switch_it_off_switches_nothing(self):
        self.says("стоит ли нам ставить `enabled off`? я думаю не надо")
        self.assertNotIn("enabled", self.requests())
        refused = self.set("enabled", "off")
        self.assertEqual(1, refused.returncode, refused.stderr)
        self.assertTrue(config.enforcing(self.ctx())[0])

    def test_saying_it_still_switches_it(self):
        self.says("enabled off")
        self.assertEqual(0, self.set("enabled", "off").returncode)
        self.assertFalse(config.enforcing(self.ctx())[0])


class TestASwitchIsReadWhereAGrantIs(unittest.TestCase):
    """The word placed where a `+merge` grants nothing sets nothing, and placed where it grants,
    records: one reader decides both."""

    def test_each_place_reads_a_switch_as_it_reads_a_grant(self):
        for place, shape in PLACES.items():
            with self.subTest(place):
                granted = founder.approvals_said(shape.format(w="+merge"))
                switched = founder.switches_said(shape.format(w="scope_drift_block off"))
                self.assertEqual(bool(granted), bool(switched), (granted, switched))

    def test_where_a_grant_is_not_read_no_switch_is(self):
        for place, shape in PLACES.items():
            if place.startswith(("alone", "after", "under")):
                continue
            with self.subTest(place):
                self.assertEqual({}, founder.switches_said(shape.format(w="enabled off")))


class TestProseAboutASwitchIsNotTheSwitch(unittest.TestCase):
    """The key is a literal this plugin printed for the founder to repeat (decision 0006). Said
    as a clause of its own it is that literal; inside a sentence it is a sentence about it."""

    def test_a_sentence_carrying_the_literal_sets_nothing(self):
        for said in ("I think enabled off would be bad",
                     "по-моему enabled off всё сломает",
                     "the founder has not asked for scope_drift_block off.",
                     "  Ask them, and one line back is enough: `scope_drift_block off`.",
                     "If they want it off, one line from them — `scope_drift_block off` — is the "
                     "whole of it, and then: claude-bp set scope_drift_block off",
                     "claude-bp set enabled off",
                     "I set exempt_paths and it broke everything",
                     "по-моему worktree_setup сейчас пустой"):
            with self.subTest(said):
                self.assertEqual({}, founder.switches_said(said))

    def test_the_refusal_pasted_back_whole_sets_nothing(self):
        for key, value in (("scope_drift_block", False), ("worktree_setup", ["bash", "db.sh"])):
            advice = (f"claude-bestpractice: scope drift.\n{config.switch_advice(key, value)}")
            with self.subTest(key):
                self.assertEqual({}, founder.switches_said(advice))
        self.assertEqual({}, founder.switches_said(ci.OFF_REFUSAL))


class TestEachSwitchTypedPlainlyStillRecords(unittest.TestCase):
    """What the founder types today, and what the refusals ask them to type."""

    def test_the_lines_they_type(self):
        for said, expected in (
            ("enabled off", {"enabled": "off"}),
            ("scope_drift_block off.", {"scope_drift_block": "off"}),
            ("это однопользовательский репозиторий, scope_drift_block off",
             {"scope_drift_block": "off"}),
            ("require_worktree: false", {"require_worktree": "false"}),
            ("task_idle_hours = 4", {"task_idle_hours": "4"}),
            ("witness_cpus 8", {"witness_cpus": "8"}),
            ("lint_on_edit no", {"lint_on_edit": "no"}),
            ("compress_output off\nlint_on_edit off", {"compress_output": "off",
                                                         "lint_on_edit": "off"}),
            ("- pre_push off", {"pre_push": "off"}),
            ("global_defaults off", {"global_defaults": "off"}),
            ("report_defects auto", {"report_defects": "auto"}),
            ("worktree_setup bash infra/db.sh", {"worktree_setup": "bash infra/db.sh"}),
            ("worktree_setup ['bash', 'infra/db.sh']", {"worktree_setup": "bash infra/db.sh"}),
            ('exempt_paths ""', {"exempt_paths": ""}),
        ):
            with self.subTest(said):
                self.assertEqual(expected, founder.switches_said(said))

    def test_every_line_a_refusal_asks_for_is_read_back(self):
        for key, value in (("scope_drift_block", False), ("witness_cpus", 8),
                           ("worktree_setup", ["bash", "infra/db.sh"]), ("exempt_paths", []),
                           ("report_defects", "auto"), ("task_idle_hours", 2.5)):
            line = config.switch_advice(key, value).split("— `")[1].split("` —")[0]
            with self.subTest(line):
                self.assertIn(key, founder.switches_said(line))

    def test_a_line_of_theirs_under_a_pasted_refusal_records(self):
        refusal = f"claude-bestpractice: scope drift.\n{config.switch_advice('scope_drift_block', False)}"
        self.assertEqual({"scope_drift_block": "off"},
                         founder.switches_said(f"{refusal}\n\nscope_drift_block off"))

    def test_the_goal_command_is_not_part_of_it(self):
        self.assertEqual({"enabled": "off"}, founder.switches_said("/goal enabled off"))


class TestTheSwitchesTheLooserReaderLeftAreForgotten(RepoCase):
    """Which unspent switch the old reader took from a question cannot be told afterwards, so the
    upgrade forgets every one; the grants beside them were read by the founder's reader."""

    def test_the_repair_drops_switches_and_keeps_grants(self):
        ctx = self.ctx()
        config.record_switches(ctx, {"enabled": "off", "pre_push": "off",
                                     config.APPROVE_MERGE: "s1", config.MERGE_POOL: "7"})
        said = migrate._forget_switches_a_second_reader_recorded(ctx)
        self.assertIn("enabled", said)
        self.assertEqual({config.APPROVE_MERGE: "s1", config.MERGE_POOL: "7"},
                         store.read_json(store.tier_b(ctx, config.SWITCH_REQUESTS), default={}))
        self.assertEqual("", migrate._forget_switches_a_second_reader_recorded(ctx))
        self.assertIn("0059-forget-switches-a-second-reader-recorded", migrate._REPAIRS)


if __name__ == "__main__":
    unittest.main()
