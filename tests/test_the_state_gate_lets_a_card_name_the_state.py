"""The state gate lets the ledger's own command name the plugin's state (card 0176).

`claude-bp-plan add "<title>" --paths ".claude/claude-bestpractice,…"`, chained after reads, was
refused on a live session as a write into the state: a card about the plugin's records could not
name their paths. The command's words are a card's text, its title, its done-when and the paths the
work touches, and none is a file it writes. A redirection into the state on that line, and any other
command on it that writes there, are refused as before.
"""

from __future__ import annotations

from test_the_state_gate_lets_plain_reads_through import STATE, StateGateCase as CardCase

FOLDER = ".claude/claude-bestpractice"
CONFIG = f"{FOLDER}/config.json"


class TestACardMayNameTheState(CardCase):
    def test_the_live_line_is_let_through(self):
        self.assertEqual("", self.named(
            "pwd; git status --short | head; claude-bp status 2>&1 | head -30; "
            'claude-bp-plan add "the records under .claude/" --paths ".claude/" '
            '--done-when "x"'))

    def test_every_card_verb_may_name_the_state_in_its_words(self):
        for command in (f"claude-bp-plan add t --paths {FOLDER}",
                        f"claude-bp-plan add {CONFIG} --done-when {CONFIG}",
                        f"claude-bp-plan add t --paths={CONFIG}",
                        f"claude-bp-plan update 0176 --paths {CONFIG},{STATE}/sessions",
                        f"claude-bp-plan update 0176 --title {FOLDER}",
                        f"claude-bp-plan park t --paths .claude/ --note {STATE}",
                        f"claude-bp-plan pause 0176 --blocker {CONFIG}",
                        f"cd .claude && claude-bp-plan add t --paths claude-bestpractice",
                        f"python3 plugin/bin/claude-bp-plan add t --paths {CONFIG}",
                        f"/opt/plugin/bin/claude-bp-plan update 1 --paths {CONFIG}",
                        f"env A=1 claude-bp-plan add t --paths {FOLDER}"):
            with self.subTest(command=command):
                self.assertEqual("", self.named(command))


class TestTheGateLetsItThrough(CardCase):
    def test_the_hook_does_not_refuse_the_card_as_a_write_into_the_state(self):
        line = (f'git status --short | head; claude-bp-plan add "the records under .claude/" '
                f'--paths ".claude/" --done-when {CONFIG}')
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": line}})
        self.assertNotIn("enforcement state", self.hook_reason(proc))
        refused = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"{line} > {CONFIG}"}})
        self.assertEqual("deny", self.hook_decision(refused))
        self.assertIn("enforcement state", self.hook_reason(refused))


class TestAWriteIntoTheStateStays(CardCase):
    def test_a_redirection_or_a_writer_on_the_line_is_refused(self):
        for command in (f"claude-bp-plan add t > {CONFIG}",
                        f"claude-bp-plan list >> {FOLDER}/slop-budget.json",
                        f"claude-bp-plan add t --paths {FOLDER} && rm -rf {FOLDER}",
                        f"claude-bp-plan add t; cp /tmp/x {CONFIG}",
                        f"claude-bp-plan add t && sed -i 's/a/b/' {CONFIG}",
                        f"claude-bp-plan add t | tee {CONFIG}",
                        f"python3 plugin/bin/claude-bp-plan add t 2> {CONFIG}"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))

    def test_another_program_with_the_name_in_its_words_is_still_judged(self):
        """Only the ledger's command, by its program: a word naming it elsewhere vouches for nothing."""
        for command in (f"rm -rf {FOLDER} claude-bp-plan",
                        f"cp claude-bp-plan {CONFIG}",
                        f"python3 -c 'pass' claude-bp-plan {CONFIG}",
                        f"claude-bp-plan-x add t --paths {CONFIG}"):
            with self.subTest(command=command):
                self.assertNotEqual("", self.named(command))
