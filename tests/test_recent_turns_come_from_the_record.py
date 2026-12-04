"""Card 0145: a restore's recent turns are the founder's words as the record holds them.

Read off one chat (04.12.2026, 21:28 MSK): at its second compaction the restore's Recent turns
said the transcript was unavailable. The checkpoint read only the transcript's last 8 MiB, and
the transcript was 68 MB, mostly request blobs, its last typed message 50 minutes back; the
record of the founder's words (`verbatim`) held all 29. At the first compaction the last three
messages, sent minutes before it, were missing too.
"""

from __future__ import annotations

import json

from test_a_restore_is_of_the_chat_as_it_is_now import FIRST, LATER, RestoreCase

THEN = "и проверь ещё раз работу субагентов в том чате"


def recent(restored: str) -> str:
    return restored.split("## Recent turns", 1)[1].split("##", 1)[0]


class TestRecentTurnsComeFromTheRecord(RestoreCase):
    def test_a_transcript_whose_tail_holds_no_message_still_restores_them(self):
        self.start()
        self.tell(FIRST, "2026-12-04T17:40:00.000Z")
        self.tell(LATER, "2026-12-04T17:50:00.000Z")
        self.tell(THEN, "2026-12-04T17:55:00.000Z")
        filler = {"type": "assistant", "timestamp": "2026-12-04T18:20:00.000Z",
                  "message": {"role": "assistant", "content": "x" * 100_000}}
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write((json.dumps(filler) + "\n") * 90)
        self.precompact()
        turns = recent(self.restored())
        self.assertIn(LATER, turns)
        self.assertIn(THEN, turns)
        self.assertNotIn("unavailable", turns)

    def test_messages_the_transcript_has_not_filed_yet_are_restored(self):
        """The three missed at the first compaction were heard by the hook before the
        transcript the checkpoint read held them."""
        self.start()
        for text in (FIRST, LATER, THEN):
            self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                         "prompt": text, "transcript_path": str(self.transcript)})
        self.precompact()
        turns = recent(self.restored())
        self.assertIn(LATER, turns)
        self.assertIn(THEN, turns)
