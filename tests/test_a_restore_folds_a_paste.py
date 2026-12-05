"""Card 0211: the restore shows a paste as one marked line, and the founder's words after it.

Read off two chats (05.12.2026): their restore blocks carried the raw `<pasted_content>` element
with the paste's body in it, and the words typed after a paste of 20,000 characters or more were
gone from the record before any view ran, since the record cut a message from its head.
"""

from __future__ import annotations

from test_a_restore_is_of_the_chat_as_it_is_now import LATER, RestoreCase, said

from claude_bestpractice import verbatim

LOG_LINE = "Traceback (most recent call last): File app.py line 12 in main"
TYPED = "почини это падение и проверь на стейдже"


def paste(body: str, ident: int = 1) -> str:
    return f'<pasted_content id="{ident}">\n{body}\n</pasted_content id="{ident}">'


def section(restored: str, name: str) -> str:
    return restored.split(f"## {name}", 1)[1].split("##", 1)[0]


class TestThePasteIsOneMarkedLine(RestoreCase):
    def test_recent_turns_fold_the_paste_and_keep_the_words_after_it(self):
        body = LOG_LINE + "\n" + "  at frame\n" * 400
        self.start()
        self.tell(LATER, "2026-12-05T10:00:00.000Z")
        self.tell(paste(body) + "\n" + TYPED, "2026-12-05T10:05:00.000Z")
        self.precompact()
        turns = section(self.restored(), "Recent turns")
        self.assertIn(f'[paste, {len(body.strip())} chars: "{LOG_LINE[:60]}…"]', turns)
        self.assertIn(TYPED, turns)
        self.assertNotIn("pasted_content", turns)
        self.assertNotIn("at frame", turns)

    def test_the_opening_request_folds_the_paste_too(self):
        body = LOG_LINE + "\n" + "x" * 2_000
        self.start()
        self.tell(paste(body) + "\n" + TYPED, "2026-12-05T10:00:00.000Z")
        self.precompact()
        opening = section(self.restored(), "Opening request")
        self.assertIn('[paste, ', opening)
        self.assertIn(TYPED, opening)
        self.assertNotIn("pasted_content", opening)


class TestTheRecordKeepsTheWordsAfterABigPaste(RestoreCase):
    def test_words_typed_after_a_paste_past_the_cap_are_kept(self):
        body = LOG_LINE + "\n" + "E" * (verbatim.MESSAGE_CHARS * 2)
        self.start()
        self.tell(paste(body) + "\n" + TYPED, "2026-12-05T10:00:00.000Z")
        kept = verbatim.said(self.ctx(), "s1")
        self.assertEqual(1, len(kept))
        self.assertTrue(kept[0].rstrip().endswith(TYPED), kept[0][-120:])
        self.assertLessEqual(len(kept[0]), verbatim.MESSAGE_CHARS)
        self.assertIn(LOG_LINE, kept[0], "the paste's head stays")
        self.precompact()
        self.assertIn(TYPED, section(self.restored(), "Recent turns"))

    def test_a_paste_under_the_cap_is_kept_whole(self):
        """Agents are handed a pasted spec whole (card 0150, decision 0119)."""
        message = paste(LOG_LINE + "\n" + "spec line\n" * 1_000) + "\n" + TYPED
        self.start()
        self.tell(message, "2026-12-05T10:00:00.000Z")
        self.assertEqual([message], verbatim.said(self.ctx(), "s1"))

    def test_typed_words_alone_past_the_cap_are_still_cut_from_the_tail(self):
        typed = "слово " * verbatim.MESSAGE_CHARS
        self.start()
        self.tell(paste("E" * 5_000) + "\n" + typed, "2026-12-05T10:00:00.000Z")
        kept = verbatim.said(self.ctx(), "s1")[0]
        self.assertTrue(kept.endswith(verbatim.CUT))
        self.assertLessEqual(len(kept), verbatim.MESSAGE_CHARS + len(verbatim.CUT))


__all__ = ["said"]
