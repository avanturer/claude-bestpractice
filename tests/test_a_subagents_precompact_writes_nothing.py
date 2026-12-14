"""Card 0147: a subagent's own compaction writes no checkpoint and tells its summary nothing.

Card 0146 stopped session-start answering a subagent's compaction as the chat's; its PreCompact
still ran `checkpoint` as the chat's. Claude Code sends that PreCompact with the subagent's
`agent_id` beside the session id of the chat it works for, so the hook rewrote the chat's
checkpoint and printed the chat's KEEP text and its "In play: card ..." lines as the subagent's
summary instructions: the 12 researcher summaries of chat 21c35c1e carried that wording.
"""

from __future__ import annotations

from test_gates import GateCase

from vibecode_bestway import store


class TestASubagentsPreCompact(GateCase):
    def checkpoints(self) -> list:
        return sorted(store.checkpoint_dir(self.ctx()).glob("*.md"))

    def precompact(self, **extra):
        return self.gate("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                        "trigger": "auto", **extra})

    def test_a_subagents_precompact_writes_no_checkpoint_and_says_nothing(self):
        self.start()
        card = self.claim_a_task("s1", "src/invoice.py")
        proc = self.precompact(agent_id="a43e4b8e1ee5f6728",
                               agent_type="vibecode-bestway:web-researcher")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual([], self.checkpoints())
        self.assertNotIn("Keep, word for word", proc.stdout)
        self.assertNotIn("In play", proc.stdout)
        self.assertNotIn(card.id, proc.stdout)

    def test_the_chats_checkpoint_is_left_as_it_was(self):
        self.start()
        self.claim_a_task("s1", "src/invoice.py")
        self.precompact()
        # A marker in place of what the chat wrote: a rewrite in the same second keeps the name.
        for path in self.checkpoints():
            path.write_text("the chat's checkpoint, as its own PreCompact left it\n")
        before = {path.name: path.read_text() for path in self.checkpoints()}
        self.precompact(agent_id="a43e4b8e1ee5f6728")
        self.assertEqual(before, {path.name: path.read_text() for path in self.checkpoints()})

    def test_the_chats_own_precompact_still_writes_and_instructs(self):
        self.start()
        proc = self.precompact()
        self.assertEqual(1, len(self.checkpoints()))
        self.assertTrue(proc.stdout.startswith("Keep, word for word"), proc.stdout)
