"""Card 0146: a subagent's own compaction is handed nothing of the chat that started it.

Read off one chat (you_kassa_mcp 21c35c1e, Claude Code 2.1.336, 04.12.2026): 7 of 13 web-researchers
compacted on their own, and each was handed the 8 KB SessionStart block written for the chat that
started them — the board, "mode: vibecode", the advice to enter a worktree and that chat's restore,
"Treat it as the record ... keep working from it". Claude Code runs SessionStart on a subagent's
compaction with the subagent's `agent_id` in the payload (absent on the main thread, even in an
`--agent` session), beside the session id of the chat it works for.
"""

from __future__ import annotations

import json

from test_a_restore_is_of_the_chat_as_it_is_now import RestoreCase

ASKED = "собери статьи про AI-агентов ЮKassa"


class TestASubagentsCompaction(RestoreCase):
    def a_chat_with_a_checkpoint(self) -> None:
        self.start()
        self.tell(ASKED, "2026-12-04T14:13:50.000Z")
        self.precompact()

    def subagent_compacted(self):
        return self.gate("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                           "source": "compact", "agent_id": "a43e4b8e1ee5f6728",
                                           "agent_type": "vibecode-bestway:web-researcher",
                                           "transcript_path": str(self.transcript)})

    def test_the_subagent_is_handed_nothing_of_the_chat(self):
        self.a_chat_with_a_checkpoint()
        proc = self.subagent_compacted()
        self.assertEqual(0, proc.returncode, proc.stderr)
        said = json.loads(proc.stdout or "{}")
        self.assertNotIn("hookSpecificOutput", said)
        self.assertNotIn(ASKED, proc.stdout)
        self.assertNotIn("RESTORED AFTER COMPACTION", proc.stdout)

    def test_the_chat_itself_is_still_restored_after_it(self):
        self.a_chat_with_a_checkpoint()
        self.subagent_compacted()
        self.assertIn(ASKED, self.restored())
